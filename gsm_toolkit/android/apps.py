"""Zarządzanie aplikacjami: lista, filtrowanie, APK/wiele APK/XAPK, uprawnienia, kopie danych."""
from __future__ import annotations

import json
import re
import shlex
import tempfile
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path

from gsm_toolkit.core.safety import OpContext
from gsm_toolkit.protocols.adb import Adb


@dataclass
class Package:
    name: str
    path: str = ""
    system: bool = False
    enabled: bool = True
    uid: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def parse_pm_list(text: str, system: bool | None = None, enabled: bool = True) -> list[Package]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("package:"):
            continue
        body = line[len("package:"):]
        uid = ""
        m = re.search(r"\s+uid:(\d+)$", body)
        if m:
            uid, body = m.group(1), body[:m.start()]
        path, name = ("", body)
        if "=" in body:
            path, name = body.rsplit("=", 1)
        out.append(Package(name=name, path=path, uid=uid, enabled=enabled,
                           system=system if system is not None else path.startswith(("/system", "/product", "/vendor", "/apex", "/system_ext"))))
    return out


def parse_dumpsys_package(text: str) -> dict:
    info: dict = {"uprawnienia_przyznane": [], "uprawnienia_odmówione": []}
    for key, pat in {"wersja": r"versionName=(\S+)", "kod_wersji": r"versionCode=(\d+)", "targetSdk": r"targetSdk=(\d+)",
                     "minSdk": r"minSdk=(\d+)", "instalacja": r"firstInstallTime=([^\n]+)",
                     "aktualizacja": r"lastUpdateTime=([^\n]+)", "instalator": r"installerPackageName=(\S+)",
                     "ścieżka": r"codePath=(\S+)", "dane": r"dataDir=(\S+)"}.items():
        m = re.search(pat, text)
        if m:
            info[key] = m.group(1).strip()
    for m in re.finditer(r"^\s+([\w.]+): granted=(true|false)", text, re.M):
        (info["uprawnienia_przyznane"] if m.group(2) == "true" else info["uprawnienia_odmówione"]).append(m.group(1))
    info["uprawnienia_przyznane"] = sorted(set(info["uprawnienia_przyznane"]))
    info["uprawnienia_odmówione"] = sorted(set(info["uprawnienia_odmówione"]) - set(info["uprawnienia_przyznane"]))
    return info


def filter_packages(pkgs: list[Package], query: str = "", kind: str = "all", state: str = "all") -> list[Package]:
    q = query.lower().strip()
    res = []
    for p in pkgs:
        if q and q not in p.name.lower() and q not in p.path.lower():
            continue
        if kind == "system" and not p.system or kind == "user" and p.system:
            continue
        if state == "enabled" and not p.enabled or state == "disabled" and p.enabled:
            continue
        res.append(p)
    return res


class AppManager:
    def __init__(self, adb: Adb):
        self.adb = adb

    def list(self) -> list[Package]:
        sysp = {p.name for p in parse_pm_list(self.adb.shell("pm list packages -s"))}
        disabled = {p.name for p in parse_pm_list(self.adb.shell("pm list packages -d"))}
        pkgs = parse_pm_list(self.adb.shell("pm list packages -f -U", timeout=120))
        for p in pkgs:
            p.system = p.name in sysp
            p.enabled = p.name not in disabled
        return sorted(pkgs, key=lambda p: p.name)

    def info(self, package: str) -> dict:
        return {"pakiet": package, **parse_dumpsys_package(self.adb.shell(f"dumpsys package {shlex.quote(package)}", timeout=60))}

    def install(self, apks: list[str | Path], ctx: OpContext, grant: bool = False) -> str:
        apks = [Path(a) for a in apks]
        outputs = []
        for i, apk in enumerate(apks):
            if apk.suffix.lower() in (".xapk", ".apks", ".apkm"):
                outputs.append(self.install_xapk(apk, ctx, grant))
            else:
                if not ctx.guard(f"Instalacja {apk.name}"):
                    outputs.append(f"dry-run: {apk.name}")
                    continue
                outputs.append(self.adb.install(apk, grant=grant, on_line=ctx.log))
            ctx.progress(i + 1, len(apks))
        return "\n".join(outputs)

    def install_xapk(self, path: Path, ctx: OpContext, grant: bool = False) -> str:
        """XAPK/APKS: rozpakowanie, instalacja split-APK (install-multiple) i kopiowanie OBB."""
        with zipfile.ZipFile(path) as z, tempfile.TemporaryDirectory() as td:
            names = z.namelist()
            manifest = json.loads(z.read("manifest.json")) if "manifest.json" in names else {}
            apks = [n for n in names if n.lower().endswith(".apk")]
            obbs = [n for n in names if n.lower().endswith(".obb")]
            if not apks:
                raise ValueError("Archiwum nie zawiera plików APK")
            ctx.step(f"XAPK {manifest.get('package_name', path.stem)}: {len(apks)} APK, {len(obbs)} OBB")
            if not ctx.guard(f"Instalacja XAPK {path.name}"):
                return "dry-run"
            for n in apks + obbs:
                z.extract(n, td)
            out = self.adb.install_multiple([Path(td) / n for n in apks], grant=grant, on_line=ctx.log) if len(apks) > 1 \
                else self.adb.install(Path(td) / apks[0], grant=grant, on_line=ctx.log)
            for n in obbs:
                remote = "/sdcard/" + n if n.startswith("Android/") else f"/sdcard/Android/obb/{manifest.get('package_name', '')}/{Path(n).name}"
                self.adb.shell(f"mkdir -p {shlex.quote(str(Path(remote).parent))}")
                self.adb.push(Path(td) / n, remote)
            return out

    def _pm(self, ctx: OpContext, desc: str, cmd: str) -> str:
        if not ctx.guard(desc):
            return "dry-run"
        out = self.adb.shell(cmd, timeout=120)
        ctx.step(out)
        return out

    def uninstall(self, package: str, ctx: OpContext, keep_data: bool = False, system_user0: bool = False) -> str:
        if system_user0:  # aplikacje systemowe: odinstalowanie dla użytkownika 0 (odwracalne)
            return self._pm(ctx, f"Usunięcie {package} dla użytkownika 0", f"pm uninstall {'-k ' if keep_data else ''}--user 0 {shlex.quote(package)}")
        return self._pm(ctx, f"Odinstalowanie {package}", f"pm uninstall {'-k ' if keep_data else ''}{shlex.quote(package)}")

    def restore_system_app(self, package: str, ctx: OpContext) -> str:
        return self._pm(ctx, f"Przywrócenie {package}", f"cmd package install-existing {shlex.quote(package)}")

    def enable(self, package: str, ctx: OpContext) -> str:
        return self._pm(ctx, f"Włączenie {package}", f"pm enable {shlex.quote(package)}")

    def disable(self, package: str, ctx: OpContext) -> str:
        return self._pm(ctx, f"Wyłączenie {package}", f"pm disable-user --user 0 {shlex.quote(package)}")

    def clear_data(self, package: str, ctx: OpContext) -> str:
        return self._pm(ctx, f"Czyszczenie danych {package}", f"pm clear {shlex.quote(package)}")

    def clear_cache(self, package: str, ctx: OpContext) -> str:
        sdk = int((self.adb.getprop("ro.build.version.sdk") or "0").strip() or 0)
        if sdk >= 30:
            return self._pm(ctx, f"Czyszczenie cache {package}", f"pm clear --cache-only {shlex.quote(package)}")
        return self._pm(ctx, f"Czyszczenie cache {package} (run-as)", f"run-as {shlex.quote(package)} rm -rf cache code_cache")

    def grant(self, package: str, permission: str, ctx: OpContext) -> str:
        return self._pm(ctx, f"Nadanie {permission} dla {package}", f"pm grant {shlex.quote(package)} {shlex.quote(permission)}")

    def revoke(self, package: str, permission: str, ctx: OpContext) -> str:
        return self._pm(ctx, f"Odebranie {permission} dla {package}", f"pm revoke {shlex.quote(package)} {shlex.quote(permission)}")

    def pull_apk(self, package: str, outdir: Path) -> list[Path]:
        outdir.mkdir(parents=True, exist_ok=True)
        files = []
        for line in self.adb.shell(f"pm path {shlex.quote(package)}").splitlines():
            if line.startswith("package:"):
                remote = line[8:].strip()
                local = outdir / f"{package}_{Path(remote).name}"
                self.adb.pull(remote, local)
                files.append(local)
        return files

    def backup_app_data(self, package: str, outdir: Path, ctx: OpContext) -> dict:
        """Kopia obsługiwanych danych: APK + dane zewnętrzne (/sdcard/Android/data) + `adb backup` gdy dozwolony."""
        outdir.mkdir(parents=True, exist_ok=True)
        res = {"apk": [str(p) for p in self.pull_apk(package, outdir / "apk")]}
        ext = f"/sdcard/Android/data/{package}"
        if self.adb.shell(f"[ -d {shlex.quote(ext)} ] && echo yes") == "yes":
            try:
                self.adb.pull(ext, outdir / "external")
                res["dane_zewnętrzne"] = str(outdir / "external")
            except Exception as e:
                res["dane_zewnętrzne"] = f"brak dostępu ({e}) — Android 11+ ogranicza dostęp do Android/data"
        ab = outdir / f"{package}.ab"
        out = self.adb.raw("backup", "-f", str(ab), "-apk", "-obb", package, timeout=300, check=False)
        res["adb_backup"] = str(ab) if ab.exists() and ab.stat().st_size > 41 else \
            f"niedostępny (aplikacja może blokować allowBackup lub wymagane potwierdzenie na ekranie) {out[:200]}"
        ctx.step(f"Kopia danych {package}: {res}")
        return res
