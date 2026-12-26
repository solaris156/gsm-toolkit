"""Samsung (CSC, PIT, Odin, Exynos/QC/MTK) i pozostali producenci."""
from __future__ import annotations

from gsm_toolkit.actions.base import DEVICE, EXTERNAL, FULL, NATIVE, Action, Param, RunCtx, out_dir

S = "samsung"


def _props(c: RunCtx) -> dict:
    if c.p("platform_text"):
        return {"ro.hardware": c.p("platform_text"), "ro.board.platform": c.p("platform_text")}
    return c.adb.getprop()


def _csc(c: RunCtx):
    from gsm_toolkit.platforms.samsung import CSC_CHANGE_GUIDE, read_csc
    return {"csc": read_csc(c.adb), "jak_zmienić": CSC_CHANGE_GUIDE}


def _csc_change(c: RunCtx):
    from gsm_toolkit.platforms.samsung import change_csc
    return change_csc(c.path("csc"), c.op, True)


def odin_info(c: RunCtx, with_pit: bool = True) -> dict:
    """Natywnie (pyusb): handshake ODIN/LOKE, sesja, typ urządzenia, PIT; tylko odczyt."""
    from gsm_toolkit.protocols.native import odin
    t = odin.open_odin_transport()
    try:
        return odin.OdinClient(t, c.log).read_info(with_pit, bool(c.p("dvif", False)), c.op.progress)
    finally:
        t.close()


def _pit(c: RunCtx):
    from gsm_toolkit.platforms.samsung import parse_pit_file
    if c.p("path"):
        return parse_pit_file(c.path("path")).to_dict()
    out = out_dir(c, "outdir", "pit") / "device.pit"
    if c.p("engine", "native") == "heimdall":
        from gsm_toolkit.protocols.heimdall import download_pit
        download_pit(out, c.op)
    else:
        out.write_bytes(odin_info(c)["_pit_raw"])
    return {"plik": str(out), **parse_pit_file(out).to_dict()}


def _pit_analyze(c: RunCtx):
    from gsm_toolkit.platforms.samsung import analyze_pit, parse_pit_file
    return analyze_pit(parse_pit_file(c.path("path")))


def _odin(c: RunCtx):
    from gsm_toolkit.firmware import tar_md5
    from gsm_toolkit.protocols.heimdall import detect
    p = c.path("path")
    res = {"składnik": tar_md5.classify(p.name) or "nieznany", "wersja": tar_md5.parse_samsung_version(p.name),
           "zawartość": tar_md5.list_contents(p), "narzędzia": detect()}
    if c.p("verify"):
        res["weryfikacja_md5"] = tar_md5.verify(p, progress=c.op.progress)
    if c.p("extract"):
        res["wypakowano"] = [str(x) for x in tar_md5.extract(p, out_dir(c, "outdir", "odin"), log=c.log)]
    return res


def _soc(expected: str):
    def f(c: RunCtx):
        from gsm_toolkit.platforms.samsung import soc_family
        r = soc_family(_props(c))
        r["oczekiwana_rodzina"] = expected
        r["zgodna"] = expected.lower() in str(r).lower()
        return r
    return f


def _dl_diag(c: RunCtx):
    from gsm_toolkit.platforms.samsung import diagnose_download_mode, parse_download_mode_screen
    res = diagnose_download_mode()
    if c.p("screen"):
        res["ekran"] = parse_download_mode_screen(c.p("screen"))
    if c.p("query"):
        info = odin_info(c, with_pit=bool(c.p("pit", True)))
        info.pop("_pit_raw", None)
        res["odin"] = info
    return res


def _vendor(key: str):
    def f(c: RunCtx):
        from gsm_toolkit.platforms.vendors import VENDORS, analyze_package
        v = VENDORS[key]
        info = {"producent": v.name, "formaty": v.formats, "metody": v.methods, "moduł": v.parser, "uwagi": v.notes}
        if c.p("path"):
            info["analiza_pakietu"] = analyze_package(c.path("path"), key)
            p = c.path("path")
            if key == "huawei" and p.name.upper().endswith(".APP"):
                from gsm_toolkit.firmware.vendor_formats import huawei_app_entries
                info["UPDATE.APP"] = huawei_app_entries(p)
            elif key == "nokia" and p.suffix.lower() == ".nb0":
                from gsm_toolkit.firmware.vendor_formats import nb0_entries
                info["NB0"] = nb0_entries(p)
            elif key == "motorola" and p.suffix.lower() == ".xml":
                from gsm_toolkit.firmware.vendor_formats import motorola_steps
                info["flashfile"] = motorola_steps(p)
            elif key == "xiaomi" and p.suffix == ".sh":
                from gsm_toolkit.firmware.vendor_formats import xiaomi_flash_script
                info["flash_script"] = xiaomi_flash_script(p)
            elif key == "lg":
                from gsm_toolkit.firmware import kdz
                info["kdz"] = {"typ": kdz.detect(p)}
            if c.p("extract"):
                from gsm_toolkit.firmware.detect import extract_archive
                info["wypakowano"] = len(extract_archive(p, out_dir(c, "outdir", f"fw_{key}"), log=c.log))
        return info
    return f


VPARAMS = [Param("path", "Pakiet firmware (opcjonalnie)", "file"), Param("extract", "Rozpakuj", "bool", False),
           Param("outdir", "Katalog", "dir")]
SOC = [Param("platform_text", "Platforma (puste = odczyt ADB)", placeholder="exynos2100 / kona / mt6765")]

VENDOR_ITEMS = [("huawei", "Huawei", "firmware.vendor_formats (UPDATE.APP)"),
                ("motorola", "Motorola", "firmware.vendor_formats (flashfile.xml)"),
                ("xiaomi", "Xiaomi", "firmware.vendor_formats, firmware.flasher.plan_from_xiaomi"),
                ("oppo", "Oppo", "firmware.ofp (oppo_decrypt), firmware.payload"),
                ("vivo", "Vivo", "firmware.payload, firmware.rawprogram, firmware.scatter"),
                ("realme", "Realme", "firmware.ofp (oppo_decrypt), firmware.payload"),
                ("tecno", "Tecno", "firmware.scatter, firmware.pac"),
                ("infinix", "Infinix", "firmware.scatter, firmware.pac"),
                ("nokia", "Nokia", "firmware.vendor_formats (NB0), firmware.payload"),
                ("lg", "LG", "firmware.kdz")]

ACTIONS = [
    Action("sam.csc", S, "Odczyt informacji CSC", _csc, status=DEVICE, covers=["Odczyt informacji CSC."],
           module="platforms.samsung.read_csc"),
    Action("sam.csc_change", S, "Zmiana CSC (oficjalny HOME_CSC/CSC)", _csc_change,
           [Param("csc", "Plik CSC/HOME_CSC (.tar.md5)", "file", required=True)], dangerous=True, status=EXTERNAL,
           description="Wyłącznie przez oficjalne pliki firmware dla tego modelu (odin4). Bez modyfikacji EFS.",
           covers=["Zmiana CSC w obsługiwanych urządzeniach."], module="platforms.samsung.change_csc (odin4)"),
    Action("sam.pit", S, "Plik PIT (odczyt / z urządzenia)", _pit,
           [Param("path", "Plik PIT (puste = pobierz z urządzenia)", "file"), Param("outdir", "Katalog", "dir"),
            Param("engine", "Pobieranie PIT", "choice", "native", ["native", "heimdall"])],
           status=FULL, covers=["Obsługa plików PIT."],
           module="platforms.samsung.parse_pit, protocols.native.odin (dump PIT), protocols.heimdall"),
    Action("sam.pit_analyze", S, "Analiza tablicy partycji Samsung", _pit_analyze,
           [Param("path", "Plik PIT", "file", required=True)], status=FULL,
           covers=["Analiza tablicy partycji Samsung."], module="platforms.samsung.analyze_pit"),
    Action("sam.odin", S, "Firmware Odin (TAR.MD5)", _odin,
           [Param("path", "Plik BL/AP/CP/CSC", "file", required=True), Param("verify", "Weryfikuj MD5", "bool", True),
            Param("extract", "Rozpakuj (z dekompresją LZ4)", "bool", False), Param("outdir", "Katalog", "dir")],
           status=FULL, description="Flashowanie: sekcja Firmware → Download Mode.",
           covers=["Obsługa firmware Odin."], module="firmware.tar_md5, protocols.heimdall"),
    Action("sam.exynos", S, "Exynos", _soc("Exynos"), SOC, status=FULL, covers=["Obsługa Exynos."],
           module="platforms.samsung.soc_family"),
    Action("sam.qc", S, "Qualcomm w Samsungach", _soc("Qualcomm"), SOC, status=FULL,
           covers=["Obsługa Qualcomm w urządzeniach Samsung."], module="platforms.samsung.soc_family"),
    Action("sam.mtk", S, "MediaTek w Samsungach", _soc("MediaTek"), SOC, status=FULL,
           covers=["Obsługa MediaTek w urządzeniach Samsung."], module="platforms.samsung.soc_family"),
    Action("sam.dl_diag", S, "Diagnostyka Download Mode", _dl_diag,
           [Param("screen", "Tekst z ekranu Download Mode (opcjonalnie)", "multiline"),
            Param("query", "Połącz z urządzeniem (ODIN/LOKE, tylko odczyt)", "bool", False),
            Param("pit", "Pobierz i przeanalizuj PIT", "bool", True),
            Param("dvif", "Zapytanie DVIF (model, wersja, region)", "bool", False)], status=NATIVE,
           description="Natywny handshake ODIN/LOKE, sesja, typ urządzenia, PIT (pyusb). Flash przez heimdall/odin4.",
           covers=["Diagnostyka Download Mode."], module="protocols.native.odin, platforms.samsung"),
] + [
    Action(f"vendor.{k}", S, f"Firmware {name}", _vendor(k), VPARAMS, status=FULL if k not in ("oppo", "realme") else EXTERNAL,
           covers=[f"Obsługa firmware {name}."], module=f"platforms.vendors, {mod}")
    for k, name, mod in VENDOR_ITEMS
]
