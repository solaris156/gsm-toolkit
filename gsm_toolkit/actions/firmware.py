"""Firmware i flashowanie."""
from __future__ import annotations

from pathlib import Path

from gsm_toolkit.actions.base import DEVICE, EXTERNAL, FULL, NATIVE, Action, Param, RunCtx, names_param, out_dir

S = "firmware"
FW = Param("path", "Plik lub katalog firmware", "file", required=True)


def _info(c: RunCtx):
    from gsm_toolkit.firmware.detect import detect_version, identify
    p = c.path("path")
    return {"identyfikacja": identify(p), "wersja": detect_version(p)}


def _search(c: RunCtx):
    from gsm_toolkit.firmware.providers import search_all
    model = c.p("model")
    if not model:
        raise ValueError("Podaj model (np. SM-A525F)")
    return search_all(model, c.p("region", ""), c.p("version", ""), c.p("brand", ""))


def _samsung_fus(c: RunCtx, outdir: Path):
    from gsm_toolkit.firmware.providers import SamsungFotaProvider
    from gsm_toolkit.firmware.providers.samsung_fus import fus_download_decrypt
    model, region = c.p("model", "").upper(), c.p("region", "").upper()
    model = model if model.startswith("SM-") else "SM-" + model
    if not region:
        raise ValueError("Samsung FUS wymaga regionu CSC (np. XEO)")
    version = c.p("version", "")
    if not version or version.count("/") < 2:
        hits = SamsungFotaProvider().search(model, region, version)
        if not hits:
            raise ValueError("Serwer FOTA nie zwrócił wersji dla tego modelu/regionu")
        version = hits[0].version
    if not c.op.guard(f"Pobranie oficjalnego firmware {model}/{region} {version} z serwera Samsung FUS"):
        return {"dry_run": True, "model": model, "region": region, "wersja": version}
    return fus_download_decrypt(model, region, version, outdir, c.p("imei", ""), c.op.progress,
                                decrypt=bool(c.p("decrypt", True)))


def _download(c: RunCtx):
    from gsm_toolkit.firmware.providers import http_download, search_all
    outdir = out_dir(c, "outdir", "firmware")
    url = c.p("url")
    if url:
        from gsm_toolkit.firmware.providers.vendor_links import recognize_link
        info = recognize_link(url)
        c.log(f"Link: {info['źródło']}")
        if not info["oficjalny"] and not c.op.guard(f"Pobranie z nieoficjalnego hosta {info['host']}"):
            return {"dry_run": True, "link": info}
        return {"link": info, "plik": str(http_download(url, outdir, c.p("sha256", ""), progress=c.op.progress))}
    if c.p("model", "").upper().startswith("SM-") or c.p("brand", "").lower() == "samsung":
        return _samsung_fus(c, outdir)
    res = search_all(c.p("model", ""), c.p("region", ""), c.p("version", ""), c.p("brand", ""))
    hit = next((r for r in res["wyniki"] if r.get("url")), None)
    if not hit:
        return {"komunikat": "Brak bezpośredniego linku do pobrania — użyj adresu z wyników wyszukiwania "
                             "lub strony producenta.", **res}
    return str(http_download(hit["url"], outdir, hit.get("sha256", ""), progress=c.op.progress))


def _link(c: RunCtx):
    from gsm_toolkit.firmware.providers.vendor_links import recognize_link
    return [recognize_link(u) for u in str(c.p("url")).replace(";", "\n").splitlines() if u.strip()]


def _decrypt(c: RunCtx):
    from gsm_toolkit.firmware.providers.samsung_fus import decrypt_file, enc2_key, enc4_key, normalize_version
    p = c.path("path")
    ver = normalize_version(c.p("version"))
    key = enc4_key(ver, c.p("factory")) if p.suffix == ".enc4" else enc2_key(ver, c.p("model").upper(), c.p("region").upper())
    return str(decrypt_file(p, key, Path(c.p("out") or p.with_suffix("")), c.op.progress))


def _identify(c: RunCtx):
    from gsm_toolkit.firmware.detect import identify
    p = c.path("path")
    if p.is_dir():
        return [identify(x) for x in sorted(p.iterdir()) if x.is_file()]
    return identify(p)


def _extract(c: RunCtx):
    from gsm_toolkit.firmware.detect import extract_archive
    files = extract_archive(c.path("path"), out_dir(c, "outdir", "extracted"), log=c.log)
    return {"wypakowano": len(files), "pliki": [str(f) for f in files[:500]]}


def _hash(algo: str):
    def f(c: RunCtx):
        from gsm_toolkit.firmware import checksums
        p = c.path("path")
        exp = c.p("expected", "")
        if exp:
            return checksums.verify(p, exp, progress=c.op.progress)
        side = checksums.verify_with_sidecar(p)
        return side or {algo: checksums.file_hash(p, algo, progress=c.op.progress)}
    return f


def _tar_md5(c: RunCtx):
    from gsm_toolkit.firmware import tar_md5
    p = c.path("path")
    return {"weryfikacja": tar_md5.verify(p, progress=c.op.progress), "zawartość": tar_md5.list_contents(p),
            "wersja": tar_md5.parse_samsung_version(p.name)}


def build_plan(c: RunCtx, method: str):
    """Buduje plan flashowania z pliku/katalogu i wybranej metody."""
    from gsm_toolkit.firmware.detect import extract_archive, identify
    from gsm_toolkit.firmware.flasher import FlashItem, FlashPlan, plan_from_directory, plan_from_motorola, plan_from_xiaomi
    from gsm_toolkit.firmware.tar_md5 import classify
    p = c.path("path")
    opts = {"loader": c.p("loader"), "memory": c.p("memory", ""), "patch": c.p("patch")}
    if p.is_dir():
        sh = next(iter(p.glob("flash_all*.sh")), None)
        mx = next(iter(p.glob("flashfile.xml")), None)
        plan = plan_from_xiaomi(sh) if sh else plan_from_motorola(mx) if mx else plan_from_directory(p, method)
        plan.method = method
    else:
        typ = identify(p).get("typ", "")
        if method == "sideload":
            plan = FlashPlan("sideload", package=p)
        elif method in ("odin4", "heimdall"):
            files = [Path(x) for x in ([str(p)] + c.p("extra", "").split(";")) if x.strip()]
            items = []
            for f in files:
                key = classify(f.name)
                items.append(FlashItem(key or f.stem, f))
            plan = FlashPlan(method, items)
        elif method in ("edl", "mtk", "unisoc") and p.suffix.lower() in (".xml", ".txt", ".pac"):
            plan = FlashPlan(method, package=p)
            for n in names_param(c):
                plan.items.append(FlashItem(n, p))
        elif p.suffix.lower() in (".img", ".bin", ".mbn", ".elf") and "payload" not in p.name:
            part = c.p("partition")
            if not part:
                raise ValueError("Dla pojedynczego obrazu podaj nazwę partycji")
            plan = FlashPlan(method, [FlashItem(part, p)])
        else:
            work = out_dir(c, "workdir", "flash_work") / p.stem
            c.log(f"Rozpakowywanie pakietu ({typ}) do {work} …")
            extract_archive(p, work, log=c.log)
            plan = plan_from_directory(work, method)
    plan.options.update({k: v for k, v in opts.items() if v})
    plan.wipe_data = bool(c.p("wipe", False))
    plan.slot = c.p("slot", "")
    sel = names_param(c)
    if sel and plan.items and method not in ("edl", "mtk", "unisoc"):
        for it in plan.items:
            it.selected = it.partition in sel
    return plan


def _flash(method: str | None = None):
    def f(c: RunCtx):
        from gsm_toolkit.firmware.flasher import Flasher
        m = method or c.p("method", "fastboot")
        plan = build_plan(c, m)
        c.log(f"Plan: metoda={plan.method}, komponentów={len(plan.selected())}/{len(plan.items)}")
        return Flasher(c.op, c.serial).execute(plan)
    return f


FLASH_PARAMS = [
    Param("partitions", "Wybrane komponenty (puste = cały pakiet)", placeholder="boot, vendor_boot, dtbo"),
    Param("partition", "Partycja (dla pojedynczego obrazu)"),
    Param("wipe", "Kasuj dane użytkownika (-w)", "bool", False),
    Param("slot", "Slot A/B", "choice", "", ["", "a", "b", "all"]),
    Param("loader", "Loader / programmer / DA", "file"),
    Param("memory", "Pamięć (EDL)", "choice", "", ["", "emmc", "ufs", "nand"]),
    Param("patch", "patch*.xml (EDL)", "file", filter="XML (*.xml)"),
    Param("extra", "Dodatkowe pliki Odin (BL;CP;CSC – rozdzielone ;)"),
    Param("workdir", "Katalog roboczy", "dir"),
]


def _scatter(c: RunCtx):
    from gsm_toolkit.firmware.scatter import scatter_info, validate_scatter
    p = c.path("path")
    return {"info": scatter_info(p), "walidacja": validate_scatter(p, c.p("platform", ""))}


def _xml(c: RunCtx):
    from gsm_toolkit.firmware import rawprogram, vendor_formats
    p = c.path("path")
    txt = p.read_text(errors="replace")[:4000]
    if "<program" in txt:
        return {"rawprogram": [e.to_dict() for e in rawprogram.parse_rawprogram(p)],
                "walidacja": rawprogram.validate(p, p.parent)}
    if "<patch" in txt:
        return {"patch": rawprogram.parse_patch(p)}
    if "<step" in txt:
        return vendor_formats.motorola_steps(p)
    return {"komunikat": "Nierozpoznany format XML", "początek": txt[:500]}


def _pac(c: RunCtx):
    from gsm_toolkit.firmware.pac import PacFile
    pac = PacFile(c.path("path"))
    if c.p("extract"):
        return [str(x) for x in pac.extract_all(out_dir(c, "outdir", "pac"), log=c.log)]
    return pac.info()


def _kdz(c: RunCtx):
    from gsm_toolkit.firmware import kdz
    p = c.path("path")
    kind = kdz.detect(p)
    if c.p("extract"):
        return [str(x) for x in kdz.extract_records(p, out_dir(c, "outdir", "kdz"))]
    if kind == "dz":
        return {"typ": kind, "dz": kdz.dz_info(p)}
    return {"typ": kind, "rekordy": [r.__dict__ for r in kdz.read_records(p)]}


def _lz4(c: RunCtx):
    from gsm_toolkit.firmware import lz4util
    p = c.path("path")
    out = Path(c.p("out")) if c.p("out") else (p.with_suffix("") if p.suffix == ".lz4" else Path(str(p) + ".lz4"))
    if p.suffix == ".lz4":
        return str(lz4util.decompress_file(p, out))
    if c.p("compress"):
        return str(lz4util.compress_file(p, out))
    return {"format": lz4util.detect(p)}


def _img(c: RunCtx):
    from gsm_toolkit.firmware import sparse
    from gsm_toolkit.storage.images import fs_type
    p = c.path("path")
    res = {"system_plików": fs_type(p), "sparse": sparse.is_sparse(p)}
    if res["sparse"]:
        res["sparse_info"] = sparse.info(p)
        if c.p("unsparse"):
            res["raw"] = str(sparse.unsparse(p, Path(c.p("out") or str(p) + ".raw"), progress=c.op.progress))
    return res


def _zip(c: RunCtx):
    from gsm_toolkit.firmware.detect import inspect_zip
    return inspect_zip(c.path("path"))


def _ofp(c: RunCtx):
    from gsm_toolkit.firmware import ofp
    p = c.path("path")
    if c.p("extract"):
        return ofp.decrypt(p, out_dir(c, "outdir", "ofp"), c.p("platform", "qc"), log=c.log)
    return ofp.detect(p)


def _payload(c: RunCtx):
    from gsm_toolkit.firmware.payload import Payload
    p = c.path("path")
    pl = Payload.from_zip(p) if p.suffix.lower() == ".zip" else Payload(p)
    if c.p("extract"):
        names = names_param(c) or None
        files = pl.extract(out_dir(c, "outdir", "payload"), names, progress=c.op.progress, log=c.log)
        return [str(f) for f in files]
    return pl.summary()


def _version(c: RunCtx):
    from gsm_toolkit.firmware.detect import detect_version
    return detect_version(c.path("path"))


def _compat(c: RunCtx):
    from gsm_toolkit.firmware.detect import check_compatibility
    dev = dict(c.device)
    if c.p("model"):
        dev["model"] = c.p("model")
    if dev.get("transport") == "adb" and not c.p("model"):
        try:
            from gsm_toolkit.android.device_info import collect_props
            named, raw = collect_props(c.adb)
            dev.update(raw)
            dev.update({"model": named.get("model", ""), "platform": named.get("platforma", "")})
        except Exception as e:  # noqa: BLE001
            c.log(f"Nie odczytano właściwości urządzenia: {e}")
    return check_compatibility(c.path("path"), dev)


def _errors(c: RunCtx):
    from gsm_toolkit.firmware.flasher import detect_errors
    text = c.p("text") or (c.path("log").read_text(errors="replace") if c.p("log") else "")
    return detect_errors(text) or ["Nie wykryto znanych błędów."]


def _repair(c: RunCtx):
    from gsm_toolkit.firmware.flasher import repair_interrupted_update
    return repair_interrupted_update(c.serial, c.op)


OUT = Param("outdir", "Katalog docelowy", "dir")
EXTRACT = Param("extract", "Rozpakuj", "bool", False)

ACTIONS = [
    Action("fw.info", S, "Informacje o firmware", _info, [FW], status=FULL,
           covers=["Odczyt informacji o firmware."], module="firmware.detect"),
    Action("fw.search", S, "Wyszukiwanie firmware", _search,
           [Param("model", "Model", required=True, placeholder="SM-A525F"), Param("region", "Region / CSC", placeholder="XEO"),
            Param("version", "Wersja (opcjonalnie)"), Param("brand", "Producent (opcjonalnie)")],
           status=NATIVE, description="Dostawcy: lokalna baza, Samsung FOTA (version.xml), strony producentów (fallback).",
           covers=["Wyszukiwanie firmware według modelu.", "Wyszukiwanie firmware według regionu.",
                   "Wyszukiwanie firmware według wersji."], module="firmware.providers"),
    Action("fw.download", S, "Pobieranie firmware", _download,
           [Param("url", "Bezpośredni URL (opcjonalnie)"), Param("sha256", "Oczekiwany SHA-256"),
            Param("model", "Model"), Param("region", "Region"), Param("version", "Wersja (puste = najnowsza)"),
            Param("imei", "IMEI/nr seryjny własnego urządzenia (jeśli serwer FUS wymaga)"),
            Param("decrypt", "Odszyfruj .enc2/.enc4", "bool", True), OUT],
           status=NATIVE, description="Samsung: natywny klient FUS (pobieranie + deszyfrowanie .enc4); "
                                      "inne marki: oficjalny URL z rozpoznaniem hosta.",
           covers=["Pobieranie firmware."], module="firmware.providers.samsung_fus, firmware.providers.http_download"),
    Action("fw.link", S, "Rozpoznawanie oficjalnych linków (Xiaomi, Motorola)", _link,
           [Param("url", "Link(i) lub nazwy plików (rozdzielone ; lub nową linią)", "multiline", required=True)],
           status=FULL, covers=["Pobieranie firmware."], module="firmware.providers.vendor_links"),
    Action("fw.decrypt", S, "Deszyfrowanie Samsung .enc2/.enc4", _decrypt,
           [Param("path", "Plik .enc2/.enc4", "file", required=True), Param("version", "Wersja PDA/CSC/MODEM", required=True),
            Param("factory", "LOGIC_VALUE_FACTORY (dla .enc4)"), Param("model", "Model (dla .enc2)"),
            Param("region", "Region (dla .enc2)"), Param("out", "Plik wyjściowy", "save")],
           status=FULL, covers=["Pobieranie firmware."], module="firmware.providers.samsung_fus.decrypt_file"),
    Action("fw.identify", S, "Rozpoznawanie plików firmware", _identify,
           [Param("path", "Plik lub katalog", "file", required=True)], status=FULL,
           covers=["Rozpoznawanie plików firmware."], module="firmware.detect.identify"),
    Action("fw.extract", S, "Rozpakowywanie archiwów", _extract, [FW, OUT], status=FULL,
           covers=["Rozpakowywanie archiwów firmware."], module="firmware.detect.extract_archive"),
    Action("fw.md5", S, "Weryfikacja MD5", _hash("md5"), [FW, Param("expected", "Oczekiwana suma (opcjonalnie)")],
           status=FULL, covers=["Weryfikacja sum kontrolnych MD5."], module="firmware.checksums"),
    Action("fw.sha256", S, "Weryfikacja SHA-256", _hash("sha256"), [FW, Param("expected", "Oczekiwana suma (opcjonalnie)")],
           status=FULL, covers=["Weryfikacja sum kontrolnych SHA-256."], module="firmware.checksums"),
    Action("fw.flash", S, "Flashowanie firmware (kreator)", _flash(),
           [FW, Param("method", "Metoda", "choice", "fastboot",
                      ["fastboot", "odin4", "heimdall", "edl", "mtk", "unisoc", "sideload"])] + FLASH_PARAMS,
           dangerous=True, status=EXTERNAL,
           description="Cały pakiet lub wybrane komponenty. Partycje FRP/persist są zablokowane.",
           covers=["Flashowanie firmware.", "Flashowanie całego pakietu firmware.", "Flashowanie wybranych komponentów."],
           module="firmware.flasher"),
    Action("fw.flash_fastboot", S, "Flashowanie przez Fastboot", _flash("fastboot"), [FW] + FLASH_PARAMS,
           dangerous=True, status=DEVICE, covers=["Flashowanie przez Fastboot."], module="firmware.flasher (fastboot)"),
    Action("fw.flash_download", S, "Flashowanie przez Download Mode (Odin)", _flash("odin4"),
           [Param("path", "Plik AP/BL/CP/CSC (.tar.md5)", "file", required=True)] + FLASH_PARAMS,
           dangerous=True, status=EXTERNAL, covers=["Flashowanie przez Download Mode."],
           module="firmware.flasher → protocols.heimdall (odin4/heimdall)"),
    Action("fw.flash_edl", S, "Flashowanie przez EDL", _flash("edl"),
           [Param("path", "rawprogram*.xml lub obraz", "file", required=True)] + FLASH_PARAMS,
           dangerous=True, status=EXTERNAL, covers=["Flashowanie przez EDL."], module="firmware.flasher → protocols.edl"),
    Action("fw.flash_brom", S, "Flashowanie przez BROM (MTK)", _flash("mtk"),
           [Param("path", "Scatter lub obraz", "file", required=True)] + FLASH_PARAMS,
           dangerous=True, status=EXTERNAL, covers=["Flashowanie przez BROM."], module="firmware.flasher → protocols.mtk"),
    Action("fw.flash_preloader", S, "Flashowanie przez Preloader (MTK)", _flash("mtk"),
           [Param("path", "Scatter lub obraz", "file", required=True)] + FLASH_PARAMS,
           dangerous=True, status=EXTERNAL, description="mtkclient obsługuje również połączenie w trybie Preloader.",
           covers=["Flashowanie przez Preloader."], module="firmware.flasher → protocols.mtk"),
    Action("fw.flash_sideload", S, "Flashowanie przez Sideload", _flash("sideload"),
           [Param("path", "Pakiet OTA (ZIP)", "file", filter="ZIP (*.zip)", required=True)],
           dangerous=True, status=DEVICE, covers=["Flashowanie przez Sideload."], module="firmware.flasher (adb sideload)"),
    Action("fw.scatter", S, "Plik Scatter", _scatter, [FW, Param("platform", "Platforma urządzenia (np. MT6765)")],
           status=FULL, covers=["Obsługa plików Scatter."], module="firmware.scatter"),
    Action("fw.xml", S, "Plik XML (rawprogram/patch/flashfile)", _xml, [FW], status=FULL,
           covers=["Obsługa plików XML."], module="firmware.rawprogram, firmware.vendor_formats"),
    Action("fw.pac", S, "Plik PAC", _pac, [FW, EXTRACT, OUT], status=FULL, covers=["Obsługa plików PAC."],
           module="firmware.pac"),
    Action("fw.kdz", S, "Plik KDZ/DZ", _kdz, [FW, EXTRACT, OUT], status=FULL,
           description="Rekordy KDZ i nagłówek DZ; niektóre nowsze warianty KDZ mogą nie być obsługiwane.",
           covers=["Obsługa plików KDZ."], module="firmware.kdz"),
    Action("fw.tarmd5", S, "Plik TAR.MD5", _tar_md5, [FW], status=FULL, covers=["Obsługa plików TAR.MD5."],
           module="firmware.tar_md5"),
    Action("fw.lz4", S, "Plik LZ4", _lz4, [FW, Param("compress", "Kompresuj (zamiast dekompresji)", "bool", False),
                                          Param("out", "Plik wynikowy", "save")],
           status=FULL, covers=["Obsługa plików LZ4."], module="firmware.lz4util"),
    Action("fw.img", S, "Plik IMG (sparse/raw)", _img, [FW, Param("unsparse", "Konwertuj sparse→raw", "bool", False),
                                                       Param("out", "Plik wynikowy", "save")],
           status=FULL, covers=["Obsługa plików IMG."], module="firmware.sparse, storage.images"),
    Action("fw.zip", S, "Plik ZIP", _zip, [FW], status=FULL, covers=["Obsługa plików ZIP."], module="firmware.detect.inspect_zip"),
    Action("fw.ofp", S, "Plik OFP (Oppo/Realme)", _ofp,
           [FW, EXTRACT, Param("platform", "Platforma", "choice", "qc", ["qc", "mtk"]), OUT],
           status=EXTERNAL, description="Rozpoznawanie w Pythonie; deszyfrowanie przez oppo_decrypt (open-source).",
           covers=["Obsługa plików OFP."], module="firmware.ofp"),
    Action("fw.payload", S, "Plik payload.bin", _payload,
           [FW, EXTRACT, Param("partitions", "Tylko partycje (opcjonalnie)"), OUT], status=FULL,
           covers=["Obsługa plików payload.bin."], module="firmware.payload"),
    Action("fw.version", S, "Rozpoznanie wersji firmware", _version, [FW], status=FULL,
           covers=["Automatyczne rozpoznawanie wersji firmware."], module="firmware.detect.detect_version"),
    Action("fw.compat", S, "Zgodność firmware z modelem", _compat, [FW, Param("model", "Model (puste = z urządzenia)")],
           status=FULL, covers=["Weryfikacja zgodności firmware z modelem."], module="firmware.detect.check_compatibility"),
    Action("fw.report", S, "Raport z flashowania (symulacja dry-run)", _flash(),
           [FW, Param("method", "Metoda", "choice", "fastboot", ["fastboot", "odin4", "edl", "mtk", "unisoc", "sideload"])]
           + FLASH_PARAMS, status=FULL,
           description="Każde flashowanie tworzy raport (HTML/JSON/PDF). W trybie dry-run raport powstaje bez zapisu.",
           covers=["Tworzenie raportu z flashowania."], module="firmware.flasher.Flasher.report, core.reports"),
    Action("fw.errors", S, "Wykrywanie błędów flashowania", _errors,
           [Param("log", "Plik logu", "file"), Param("text", "lub wklej log", "multiline")], status=FULL,
           covers=["Wykrywanie błędów podczas flashowania."], module="firmware.flasher.detect_errors"),
    Action("fw.repair", S, "Naprawa przerwanej aktualizacji (A/B)", _repair, dangerous=True, status=DEVICE,
           covers=["Naprawa przerwanego procesu aktualizacji."], module="firmware.flasher.repair_interrupted_update"),
]
