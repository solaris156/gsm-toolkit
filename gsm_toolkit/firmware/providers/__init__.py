"""Architektura dostawców firmware: wyszukiwanie (model/region/wersja) i pobieranie z bezpiecznym fallbackiem.

Każdy dostawca implementuje search(); download() jest opcjonalne. Gdy dostawca nie
potrafi pobrać pliku, zwraca oficjalny URL strony producenta (fallback) — nigdy nie
korzystamy z nieoficjalnych mirrorów bez wiedzy użytkownika.
"""
from __future__ import annotations

import hashlib
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from gsm_toolkit.core.database import get_db
from gsm_toolkit.core.tools import TOOLS, run


@dataclass
class FirmwareResult:
    provider: str
    model: str
    region: str
    version: str
    android: str = ""
    url: str = ""
    sha256: str = ""
    note: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class Provider:
    name = "base"
    brands: tuple[str, ...] = ()

    def search(self, model: str, region: str = "", version: str = "") -> list[FirmwareResult]:
        raise NotImplementedError

    def download(self, result: FirmwareResult, outdir: Path, progress: Callable[[int, int], None] | None = None) -> Path:
        if not result.url or not result.url.startswith("https://"):
            raise RuntimeError(f"Dostawca {self.name} nie udostępnia bezpośredniego pobierania. {result.note}")
        return http_download(result.url, outdir, result.sha256, progress)


def http_download(url: str, outdir: Path, sha256: str = "", progress=None, timeout: float = 60) -> Path:
    outdir.mkdir(parents=True, exist_ok=True)
    name = url.split("?")[0].rstrip("/").split("/")[-1] or "firmware.bin"
    out = outdir / name
    part = out.with_suffix(out.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "gsm-toolkit"})
    start = part.stat().st_size if part.exists() else 0
    if start:
        req.add_header("Range", f"bytes={start}-")
    h = hashlib.sha256()
    if start:
        with open(part, "rb") as f:
            for c in iter(lambda: f.read(1 << 20), b""):
                h.update(c)
    with urllib.request.urlopen(req, timeout=timeout) as r, open(part, "ab" if start else "wb") as f:  # noqa: S310
        total = int(r.headers.get("Content-Length", 0)) + start
        done = start
        for chunk in iter(lambda: r.read(1 << 20), b""):
            f.write(chunk)
            h.update(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if sha256 and h.hexdigest() != sha256.lower():
        raise ValueError("Suma SHA-256 pobranego pliku nie zgadza się — plik usunięto")
    part.replace(out)
    return out


class SamsungFotaProvider(Provider):
    """Publiczny serwer FOTA Samsung (version.xml) — najnowsza wersja i historia; pobieranie natywnym klientem FUS."""
    name = "Samsung FOTA"
    brands = ("samsung",)
    URL = "https://fota-cloud-dn.ospserver.net/firmware/{region}/{model}/version.xml"

    def search(self, model: str, region: str = "", version: str = "") -> list[FirmwareResult]:
        if not region:
            raise ValueError("Samsung wymaga kodu regionu CSC (np. XEO, DBT, EUX)")
        model = model.upper() if model.upper().startswith("SM-") else "SM-" + model.upper()
        req = urllib.request.Request(self.URL.format(region=region.upper(), model=model), headers={"User-Agent": "gsm-toolkit"})
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310
            return self.parse_version_xml(r.read(), model, region.upper(), version)

    @staticmethod
    def parse_version_xml(data: bytes, model: str, region: str, version: str = "") -> list[FirmwareResult]:
        root = ET.fromstring(data)
        out = []
        latest = root.find(".//latest")
        if latest is not None and latest.text:
            out.append(FirmwareResult("Samsung FOTA", model, region, latest.text.strip(), latest.attrib.get("o", ""),
                                      note="najnowsza; pobieranie: Samsung FUS"))
        for v in root.findall(".//upgrade/value"):
            if v.text:
                out.append(FirmwareResult("Samsung FOTA", model, region, v.text.strip(), note="historia"))
        if version:
            out = [r for r in out if version.upper() in r.version.upper()]
        return out

    def download(self, result: FirmwareResult, outdir: Path, progress=None) -> Path:
        import importlib.util
        if importlib.util.find_spec("cryptography"):
            from gsm_toolkit.firmware.providers.samsung_fus import fus_download_decrypt
            res = fus_download_decrypt(result.model, result.region, result.version, outdir, progress=progress)
            return Path(res.get("odszyfrowano") or res["pobrano"])
        tool = TOOLS["samloader"]
        cmd = tool.find()
        if not cmd:
            raise RuntimeError(f"Pobieranie Samsung wymaga samloader: {tool.install_hint()}")
        outdir.mkdir(parents=True, exist_ok=True)
        run(cmd + ["-m", result.model, "-r", result.region, "download", "-v", result.version, "-O", str(outdir)], timeout=None)
        enc = sorted(outdir.glob("*.enc*"), key=lambda p: p.stat().st_mtime)
        if not enc:
            raise RuntimeError("samloader nie zwrócił pliku")
        dec = enc[-1].with_suffix("")
        run(cmd + ["-m", result.model, "-r", result.region, "decrypt", "-v", result.version, "-i", str(enc[-1]), "-o", str(dec)], timeout=None)
        return dec


class OfficialPageProvider(Provider):
    """Fallback: oficjalne strony pobierania producentów (bez automatycznego pobierania)."""
    name = "Oficjalne strony"
    PAGES = {
        "xiaomi": "https://mifirm.net/ (społeczność) / https://c.mi.com/global/miuidownload/index",
        "google": "https://developers.google.com/android/images",
        "motorola": "https://en-us.support.motorola.com/app/software-upgrade (Rescue and Smart Assistant)",
        "huawei": "https://consumer.huawei.com/en/support/ (HiSuite)",
        "oppo": "https://support.oppo.com/en/software-update/",
        "realme": "https://www.realme.com/global/support/software-update",
        "vivo": "https://www.vivo.com/en/support/upgradePackageList",
        "nokia": "https://www.nokia.com/phones/en_int/support",
        "lg": "LG Bridge / LG UP (serwis zakończony)",
        "tecno": "https://www.tecno-mobile.com/ (centra serwisowe Carlcare)",
        "infinix": "https://www.infinixmobility.com/ (Carlcare)",
        "oneplus": "https://www.oneplus.com/global/support/softwareupgrade",
    }

    def search(self, model: str, region: str = "", version: str = "", brand: str = "") -> list[FirmwareResult]:
        page = self.PAGES.get(brand.lower(), "Brak znanej oficjalnej strony dla tej marki")
        return [FirmwareResult(self.name, model, region, version or "-", note=page)]


class LocalDbProvider(Provider):
    """Lokalna baza firmware (aktualizowana z JSON — patrz core.updater.update_firmware_db)."""
    name = "Baza lokalna"

    def search(self, model: str, region: str = "", version: str = "") -> list[FirmwareResult]:
        sql = "SELECT * FROM firmware_db WHERE model LIKE ?"
        args: list = [f"%{model}%"]
        if region:
            sql += " AND region LIKE ?"
            args.append(f"%{region}%")
        if version:
            sql += " AND version LIKE ?"
            args.append(f"%{version}%")
        return [FirmwareResult(self.name, r["model"], r["region"], r["version"], r["android"], r["url"], r["sha256"], r["source"])
                for r in get_db().query(sql, tuple(args))]


PROVIDERS: list[Provider] = [LocalDbProvider(), SamsungFotaProvider(), OfficialPageProvider()]


def search_all(model: str, region: str = "", version: str = "", brand: str = "") -> dict:
    results, errors = [], []
    for p in PROVIDERS:
        if p.brands and brand and brand.lower() not in p.brands:
            continue
        if p.brands and not brand and not model.upper().startswith("SM-"):
            continue
        try:
            if isinstance(p, OfficialPageProvider):
                if not results:
                    results += p.search(model, region, version, brand)
            else:
                results += p.search(model, region, version)
        except Exception as e:  # dostawca zewnętrzny nie może przerwać wyszukiwania
            errors.append(f"{p.name}: {e}")
    return {"wyniki": [r.to_dict() for r in results], "błędy": errors}
