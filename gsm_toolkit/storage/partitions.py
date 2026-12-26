"""Partycje przez ADB (root, dd) i Fastboot: lista, odczyt, zapis, backup/restore z metadanymi, odczyt GPT z urządzenia.

Zapis wymaga roota/odblokowanego bootloadera; każdy zapis: potwierdzenie + dry-run + automatyczna kopia.
"""
from __future__ import annotations

import json
import shlex
import time
from pathlib import Path

from gsm_toolkit.android.device_info import parse_partitions_byname, parse_proc_partitions
from gsm_toolkit.core.paths import backup_dir
from gsm_toolkit.core.safety import (OpContext, backup_path, check_partition_write, read_backup_meta,
                                     write_backup_meta)
from gsm_toolkit.firmware import checksums

BYNAME_DIRS = ["/dev/block/by-name", "/dev/block/bootdevice/by-name", "/dev/block/platform/*/by-name",
               "/dev/block/platform/*/*/by-name"]


def list_partitions_adb(adb) -> list[dict]:
    """Nazwy, urządzenia blokowe i rozmiary partycji (rozmiary z /proc/partitions)."""
    out = adb.shell("ls -l " + " ".join(BYNAME_DIRS) + " 2>/dev/null")
    parts = parse_partitions_byname(out)
    sizes = parse_proc_partitions(adb.shell("cat /proc/partitions"))
    for p in parts:
        blk = p.get("urządzenie", "").rsplit("/", 1)[-1]
        if blk in sizes:
            p["rozmiar"] = sizes[blk]
    return parts


def _resolve(adb, name: str) -> str:
    for p in list_partitions_adb(adb):
        if p.get("nazwa") == name:
            return p["urządzenie"]
    raise FileNotFoundError(f"Nie znaleziono partycji '{name}' na urządzeniu")


def read_partition_adb(adb, name: str, out: Path, ctx: OpContext) -> Path:
    """Odczyt partycji: dd przez su do /sdcard, potem adb pull, weryfikacja sha256."""
    dev = _resolve(adb, name)
    r = adb.is_root()
    if not (r.get("adb_root") or r.get("su_works")):
        raise PermissionError("Odczyt partycji przez ADB wymaga roota (su). Alternatywa: EDL/mtkclient/spd_dump.")
    tmp = f"/sdcard/gsmtk_{name}.img"
    ctx.step(f"Odczyt {name} ({dev}) → {out}")
    adb.root_shell(f"dd if={shlex.quote(dev)} of={tmp} bs=4M", timeout=1800)
    remote_sum = adb.root_shell(f"sha256sum {tmp} 2>/dev/null || toybox sha256sum {tmp}").split()[:1]
    adb.pull(tmp, out)
    adb.shell(f"rm -f {tmp}")
    local = checksums.file_hash(out)
    if remote_sum and remote_sum[0] != local:
        raise IOError(f"Niezgodna suma po pobraniu {name}: {remote_sum[0]} != {local}")
    write_backup_meta(out, ctx.device_serial, "partition", {"partition": name, "block_device": dev})
    return out


def write_partition_adb(adb, name: str, image: Path, ctx: OpContext) -> str:
    check_partition_write(name)
    dev = _resolve(adb, name)
    size = next((p.get("rozmiar") for p in list_partitions_adb(adb) if p.get("nazwa") == name), None)
    if size and image.stat().st_size > size:
        raise ValueError(f"Obraz ({image.stat().st_size} B) większy niż partycja {name} ({size} B)")
    if ctx.auto_backup:
        b = backup_path(ctx.device_serial, f"{name}_before_write")
        ctx.step(f"Automatyczna kopia {name} → {b}")
        if not ctx.dry_run:
            read_partition_adb(adb, name, b, ctx)
    if not ctx.guard(f"Zapis partycji {name} ({dev}) obrazem {image.name}"):
        return "dry-run"
    tmp = f"/sdcard/gsmtk_w_{name}.img"
    adb.push(image, tmp)
    out = adb.root_shell(f"dd if={tmp} of={shlex.quote(dev)} bs=4M && sync", timeout=1800)
    adb.shell(f"rm -f {tmp}")
    return out


def backup_partitions(adb_or_tool, names: list[str], ctx: OpContext, method: str = "adb") -> dict:
    """Kopia wielu partycji do katalogu kopii + manifest (sha256, serial). method: adb|edl|mtk|unisoc."""
    d = backup_dir() / (ctx.device_serial or "unknown") / time.strftime("%Y%m%d-%H%M%S")
    d.mkdir(parents=True, exist_ok=True)
    manifest = {"device_serial": ctx.device_serial, "method": method, "created": time.time(), "files": []}
    for i, n in enumerate(names):
        ctx.progress(i, len(names))
        out = d / f"{n}.img"
        if method == "adb":
            read_partition_adb(adb_or_tool, n, out, ctx)
        else:
            adb_or_tool.read_partition(n, out, ctx)
            write_backup_meta(out, ctx.device_serial, "partition", {"partition": n, "method": method})
        manifest["files"].append({"partition": n, "file": out.name, "sha256": checksums.file_hash(out),
                                  "size": out.stat().st_size})
    ctx.progress(len(names), len(names))
    (d / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"katalog": str(d), **manifest}


def verify_backup(folder: Path) -> dict:
    """Weryfikacja kopii: sumy z manifestu i metadanych plików."""
    folder = Path(folder)
    mf = folder / "manifest.json"
    results = []
    if mf.exists():
        m = json.loads(mf.read_text(encoding="utf-8"))
        for f in m.get("files", []):
            p = folder / f["file"]
            ok = p.exists() and checksums.file_hash(p) == f["sha256"]
            results.append({"plik": f["file"], "ok": ok, "istnieje": p.exists()})
    else:
        for p in sorted(folder.iterdir()):
            if p.suffix == ".json":
                continue
            meta = read_backup_meta(p)
            if meta:
                results.append({"plik": p.name, "ok": checksums.file_hash(p) == meta.get("sha256"), "istnieje": True})
            else:
                results.append({"plik": p.name, "ok": None, "istnieje": True, "uwaga": "brak metadanych"})
    return {"katalog": str(folder), "pliki": results, "ok": all(r["ok"] is not False for r in results) and bool(results)}


def compare_backups(a: Path, b: Path) -> dict:
    """Porównanie dwóch kopii (katalogi): które pliki się różnią (wg sha256)."""
    def sums(folder: Path) -> dict:
        return {p.name: checksums.file_hash(p) for p in Path(folder).iterdir() if p.is_file() and p.suffix != ".json"}
    sa, sb = sums(a), sums(b)
    return {"tylko_w_A": sorted(set(sa) - set(sb)), "tylko_w_B": sorted(set(sb) - set(sa)),
            "różne": sorted(k for k in set(sa) & set(sb) if sa[k] != sb[k]),
            "identyczne": sorted(k for k in set(sa) & set(sb) if sa[k] == sb[k])}


def import_backup(src: Path) -> Path:
    """Importuje kopię z zewnątrz (katalog lub archiwum) do katalogu kopii programu."""
    import shutil
    src = Path(src)
    dest_root = backup_dir() / "imported"
    dest_root.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        dest = dest_root / src.name
        shutil.copytree(src, dest, dirs_exist_ok=True)
    else:
        dest = dest_root / src.stem.replace(".tar", "")
        shutil.unpack_archive(str(src), str(dest))
    return dest


def archive_service_data(folder: Path, out: Path | None = None) -> Path:
    """Archiwizacja danych serwisowych (kopie, logi, raporty) do .tar.gz."""
    import shutil
    folder = Path(folder)
    out = out or folder.parent / f"{folder.name}_{time.strftime('%Y%m%d-%H%M%S')}"
    return Path(shutil.make_archive(str(out), "gztar", root_dir=folder))


def restore_partitions(adb_or_fb, folder: Path, ctx: OpContext, method: str = "fastboot",
                       only: list[str] | None = None) -> list[str]:
    """Przywracanie partycji z kopii (weryfikacja sum + zgodność numeru seryjnego)."""
    folder = Path(folder)
    v = verify_backup(folder)
    if not v["ok"]:
        raise IOError("Kopia nie przeszła weryfikacji sum kontrolnych — przywracanie przerwane.")
    mf = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    if mf.get("device_serial") and ctx.device_serial and mf["device_serial"] != ctx.device_serial:
        raise PermissionError(f"Kopia pochodzi z innego urządzenia ({mf['device_serial']}) — przywracanie zablokowane.")
    done = []
    for f in mf["files"]:
        n = f["partition"]
        if only and n not in only:
            continue
        check_partition_write(n)
        img = folder / f["file"]
        if method == "fastboot":
            adb_or_fb.flash(n, img, ctx)
        elif method == "adb":
            write_partition_adb(adb_or_fb, n, img, ctx)
        else:
            adb_or_fb.write_partition(n, img, ctx)
        done.append(n)
    return done


def read_gpt_adb(adb, ctx: OpContext, out: Path | None = None) -> dict:
    """Odczyt GPT z urządzenia (root): pierwsze 34 sektory (512) lub 6 (4096) każdego LUN-u."""
    from gsm_toolkit.storage.gpt import parse_gpt_file
    tables = {}
    for blk in ("mmcblk0", "sda", "sdb", "sdc", "sdd", "sde", "sdf"):
        exists = adb.shell(f"[ -b /dev/block/{blk} ] && echo yes").strip()
        if exists != "yes":
            continue
        tmp = f"/sdcard/gsmtk_gpt_{blk}.bin"
        adb.root_shell(f"dd if=/dev/block/{blk} of={tmp} bs=4096 count=6")
        local = (out or backup_path(ctx.device_serial, "gpt", "")).parent / f"gpt_{blk}.bin"
        adb.pull(tmp, local)
        adb.shell(f"rm -f {tmp}")
        try:
            tables[blk] = parse_gpt_file(local).to_dict()
        except Exception as e:  # noqa: BLE001
            tables[blk] = {"błąd": str(e)}
    return tables
