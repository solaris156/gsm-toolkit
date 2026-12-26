"""MediaTek: BROM/Preloader/DA przez mtkclient, Meta Mode przez pyserial, parsery w Pythonie."""
from __future__ import annotations

from pathlib import Path

from gsm_toolkit.actions.base import DEVICE, EXTERNAL, FULL, HARDWARE, NATIVE, Action, Param, RunCtx, names_param, out_dir

S = "mediatek"
DA = Param("loader", "DA loader (opcjonalnie)", "file")


def _mtk(c: RunCtx):
    from gsm_toolkit.protocols.mtk import MtkClient
    return MtkClient(c.p("loader"))


PORT = Param("port", "Port BROM/Preloader (puste = auto)", placeholder="/dev/ttyACM0")
ENGINE = Param("engine", "Silnik", "choice", "native", ["native", "mtkclient"])


def brom_info(c: RunCtx) -> dict:
    """Natywny odczyt BROM/Preloader (pyserial); identyfikacja bez Download Agenta."""
    from gsm_toolkit.protocols.native import mtk_brom
    t = mtk_brom.open_mtk_transport(c.p("port") or None)
    try:
        return mtk_brom.MtkBrom(t, c.log).info()
    finally:
        t.close()


def _chipset(c: RunCtx):
    from gsm_toolkit.platforms.mediatek import chipset_from_hwcode, match_props
    if c.p("hwcode"):
        code = int(str(c.p("hwcode")), 16)
        return {"hw_code": hex(code), "chipset": chipset_from_hwcode(code)}
    if c.device.get("transport") == "adb":
        props = c.adb.getprop()
        hw = " ".join(props.get(k, "") for k in ("ro.board.platform", "ro.hardware", "ro.soc.model", "ro.mediatek.platform"))
        return {"chipset": match_props(hw) or "nie rozpoznano", "właściwości": hw}
    info = brom_info(c)
    return {"hw_code": info["hw_code"], "chipset": info["chipset"], "tryb": info["tryb"]}


def _brom(c: RunCtx):
    from gsm_toolkit.protocols.modes import detect_all
    devs, _ = detect_all()
    res = {"urządzenia": [d.to_dict() for d in devs if d.mode in ("mtk_brom", "mtk_preloader", "brom", "preloader")]}
    if c.p("query"):
        if c.p("engine", "native") == "mtkclient":
            res["target_config"] = _mtk(c).target_config(c.op)
        else:
            res["brom"] = brom_info(c)
    return res


def _meta(c: RunCtx):
    from gsm_toolkit.protocols.mtk import enter_meta_mode
    from gsm_toolkit.protocols.serial_ports import find_port
    port = c.p("port") or find_port(0x0E8D)
    if not port:
        raise RuntimeError("Nie znaleziono portu Preloader MediaTek (VID 0E8D). Podłącz wyłączony telefon.")
    mode = b"FACTFACT" if c.p("mode") == "FACTORY" else b"METAMETA"
    if not c.op.guard(f"Wejście w tryb {mode.decode()} przez {port}"):
        return "dry-run"
    return {"port": port, "sukces": enter_meta_mode(port, mode)}


def _scatter(c: RunCtx):
    from gsm_toolkit.firmware.scatter import scatter_info, validate_scatter
    p = c.path("path")
    return {"info": scatter_info(p), "walidacja": validate_scatter(p, c.p("platform", ""))}


def _mem(c: RunCtx):
    from gsm_toolkit.protocols.mtk import parse_mtk_output
    cfg = _mtk(c).target_config(c.op)
    return cfg if isinstance(cfg, dict) else parse_mtk_output(str(cfg))


def _parts(c: RunCtx):
    if c.p("scatter"):
        from gsm_toolkit.firmware.scatter import parse_scatter
        return [p.to_dict() for p in parse_scatter(c.path("scatter"))]
    return _mtk(c).printgpt(c.op)


def _flash(c: RunCtx):
    from gsm_toolkit.firmware.flasher import FlashItem, FlashPlan, Flasher
    p = c.path("path")
    plan = FlashPlan("mtk", package=p if "scatter" in p.name.lower() else None,
                     options={"loader": c.p("loader")} if c.p("loader") else {})
    if plan.package:
        plan.items = [FlashItem(n, p) for n in names_param(c)]
    else:
        if not c.p("partition"):
            raise ValueError("Dla pojedynczego obrazu podaj partycję")
        plan.items = [FlashItem(c.p("partition"), p)]
    return Flasher(c.op, c.serial).execute(plan)


def _nv_backup(kind: str):
    def f(c: RunCtx):
        from gsm_toolkit.core.safety import write_backup_meta
        od = out_dir(c, "outdir", f"mtk_{kind}") / (c.serial or c.p("serial", "dev"))
        od.mkdir(parents=True, exist_ok=True)
        files = _mtk(c).backup_nv(kind, od, c.op)
        for fp in files:
            if Path(fp).exists() and not Path(str(fp) + ".json").exists():
                write_backup_meta(Path(fp), c.serial or c.p("serial", ""), f"mtk-{kind}")
        return [str(x) for x in files]
    return f


def _nv_restore(kind: str):
    def f(c: RunCtx):
        files = [Path(x) for x in str(c.p("files", "")).split(";") if x.strip()]
        if not files:
            raise ValueError("Wskaż pliki kopii")
        if c.p("serial") and not c.op.device_serial:
            c.op.device_serial = c.p("serial")
        _mtk(c).restore_nv(kind, files, c.op)
        return f"Przywrócono {kind}: {', '.join(x.name for x in files)}"
    return f


def _rpmb(c: RunCtx):
    from gsm_toolkit.protocols.mtk import analyze_rpmb
    if c.p("path"):
        return analyze_rpmb(c.path("path"))
    out = out_dir(c, "outdir", "mtk_rpmb") / "rpmb.bin"
    _mtk(c).read_rpmb(out, c.op)
    return analyze_rpmb(out) if out.exists() else "dry-run / brak pliku"


def _diag(c: RunCtx):
    from gsm_toolkit.core.tools import TOOLS
    from gsm_toolkit.protocols.mtk import parse_mtk_output
    from gsm_toolkit.protocols.usb_detect import usb_diagnostics
    res = {"usb": usb_diagnostics(), "mtkclient": "dostępny" if TOOLS["mtkclient"].available()
           else TOOLS["mtkclient"].install_hint()}
    text = c.p("text") or (c.path("log").read_text(errors="replace") if c.p("log") else "")
    if text:
        res["analiza_logu"] = parse_mtk_output(text)
    return res


def _fw_compat(c: RunCtx):
    from gsm_toolkit.firmware.scatter import validate_scatter
    platform = c.p("platform", "")
    if not platform and c.device.get("transport") == "adb":
        platform = c.adb.getprop().get("ro.board.platform", "")
    return validate_scatter(c.path("path"), platform)


SCAT = Param("path", "Plik scatter", "file", filter="Scatter (*.txt *.xml)", required=True)
FILES = Param("files", "Pliki kopii (rozdzielone ;)", required=True)
SERIAL = Param("serial", "Numer seryjny urządzenia (gdy brak ADB)")

ACTIONS = [
    Action("mtk.chipset", S, "Rozpoznawanie chipsetu MediaTek", _chipset,
           [Param("hwcode", "HW code (np. 0x766)"), PORT], status=FULL,
           description="Baza HW code; bez parametru: z ADB albo natywnie z BROM/Preloader.",
           covers=["Rozpoznawanie chipsetów MediaTek."], module="platforms.mediatek"),
    Action("mtk.brom", S, "BROM / Preloader — wykrywanie i target config", _brom,
           [Param("query", "Odczytaj z urządzenia (HW code, target config, ME ID, SoC ID)", "bool", False), PORT,
            ENGINE, DA], status=NATIVE,
           description="Natywny handshake i komendy BROM/Preloader (pyserial); operacje DA przez mtkclient.",
           covers=["Obsługa BROM.", "Obsługa Preloader."], module="protocols.native.mtk_brom"),
    Action("mtk.meta", S, "Meta Mode / Factory Mode", _meta,
           [Param("port", "Port (puste = auto)"), Param("mode", "Tryb", "choice", "META", ["META", "FACTORY"])],
           dangerous=True, status=HARDWARE, covers=["Obsługa Meta Mode."], module="protocols.mtk.enter_meta_mode"),
    Action("mtk.scatter", S, "Analiza pliku Scatter", _scatter, [SCAT, Param("platform", "Platforma (np. MT6765)")],
           status=FULL, covers=["Analiza plików Scatter."], module="firmware.scatter"),
    Action("mtk.mem", S, "Informacje o pamięci (mtkclient)", _mem, [DA], status=EXTERNAL,
           covers=["Odczyt informacji o pamięci."], module="protocols.mtk.target_config"),
    Action("mtk.parts", S, "Informacje o partycjach", _parts,
           [Param("scatter", "Scatter (zamiast odczytu z urządzenia)", "file"), DA], status=EXTERNAL,
           covers=["Odczyt informacji o partycjach."], module="protocols.mtk.printgpt, firmware.scatter"),
    Action("mtk.flash", S, "Flashowanie firmware (scatter/obraz)", _flash,
           [Param("path", "Scatter lub obraz", "file", required=True), Param("partitions", "Tylko partycje (opcjonalnie)"),
            Param("partition", "Partycja (dla obrazu)"), DA],
           dangerous=True, status=EXTERNAL, covers=["Flashowanie firmware."], module="firmware.flasher → protocols.mtk"),
    Action("mtk.nvram_backup", S, "Kopia NVRAM", _nv_backup("nvram"), [SERIAL, Param("outdir", "Katalog", "dir"), DA],
           status=EXTERNAL, covers=["Tworzenie kopii NVRAM."], module="protocols.mtk.backup_nv"),
    Action("mtk.nvram_restore", S, "Przywracanie NVRAM (to samo urządzenie)", _nv_restore("nvram"), [FILES, SERIAL, DA],
           dangerous=True, status=EXTERNAL, description="Zablokowane, jeśli kopia pochodzi z innego urządzenia.",
           covers=["Przywracanie kopii NVRAM."], module="protocols.mtk.restore_nv"),
    Action("mtk.nvdata_backup", S, "Kopia NVDATA", _nv_backup("nvdata"), [SERIAL, Param("outdir", "Katalog", "dir"), DA],
           status=EXTERNAL, covers=["Tworzenie kopii NVDATA."], module="protocols.mtk.backup_nv"),
    Action("mtk.nvdata_restore", S, "Przywracanie NVDATA (to samo urządzenie)", _nv_restore("nvdata"), [FILES, SERIAL, DA],
           dangerous=True, status=EXTERNAL, covers=["Przywracanie kopii NVDATA."], module="protocols.mtk.restore_nv"),
    Action("mtk.rpmb", S, "Analiza danych RPMB", _rpmb,
           [Param("path", "Zrzut RPMB (puste = odczyt mtkclient)", "file"), Param("outdir", "Katalog", "dir"), DA],
           status=FULL, description="Analiza zrzutu w Pythonie; odczyt z urządzenia przez mtkclient.",
           covers=["Analiza danych RPMB."], module="protocols.mtk.analyze_rpmb"),
    Action("mtk.diag", S, "Diagnostyka komunikacji MTK", _diag,
           [Param("log", "Log mtkclient (opcjonalnie)", "file"), Param("text", "lub wklej log", "multiline")], status=FULL,
           covers=["Diagnostyka komunikacji MTK."], module="protocols.mtk.parse_mtk_output, protocols.usb_detect"),
    Action("mtk.compat", S, "Zgodność plików firmware", _fw_compat, [SCAT, Param("platform", "Platforma urządzenia")],
           status=FULL, covers=["Weryfikacja zgodności plików firmware."], module="firmware.scatter.validate_scatter"),
]
