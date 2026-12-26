"""Qualcomm: EDL (natywny Sahara/Firehose przez pyusb, fallback bkerler/edl), DIAG/QCN/NV (pyserial + HDLC)."""
from __future__ import annotations

import time
from pathlib import Path

from gsm_toolkit.actions.base import DEVICE, FULL, HARDWARE, NATIVE, Action, Param, RunCtx, names_param, out_dir

S = "qualcomm"
QC_VID = 0x05C6
LOADER = Param("loader", "Programmer (firehose *.elf/*.mbn)", "file", filter="Programmer (*.elf *.mbn *.bin)")
MEMORY = Param("memory", "Pamięć", "choice", "", ["", "emmc", "ufs", "nand", "spinor"])
PORT = Param("port", "Port DIAG (puste = auto)", placeholder="/dev/ttyUSB0")
ENGINE = Param("engine", "Silnik EDL", "choice", "native", ["native", "edl"])


def edl_tool(c: RunCtx):
    """Natywny klient Sahara/Firehose (pyusb); przy braku pyusb/libusb/urządzenia fallback do zewnętrznego edl."""
    from gsm_toolkit.protocols.edl import EdlTool
    if c.p("engine", "native") == "edl":
        return EdlTool(c.p("loader"), c.p("memory", ""))
    from gsm_toolkit.protocols.native import qualcomm_edl
    from gsm_toolkit.protocols.native.transport import TransportError
    try:
        t = qualcomm_edl.open_edl_transport()
    except TransportError as e:
        from gsm_toolkit.core.tools import TOOLS
        if TOOLS["edl"].available():
            c.log(f"Natywny EDL niedostępny ({e}); używam zewnętrznego narzędzia edl.")
            return EdlTool(c.p("loader"), c.p("memory", ""))
        raise RuntimeError(f"Natywny EDL: {e}") from e
    return qualcomm_edl.NativeEdl(c.p("loader"), c.p("memory", ""), transport=t, log=c.log)


def _with_edl(c: RunCtx, fn):
    tool = edl_tool(c)
    try:
        return fn(tool)
    finally:
        if hasattr(tool, "close"):
            tool.close()


def _port(c: RunCtx) -> str:
    from gsm_toolkit.protocols.serial_ports import find_port
    p = c.p("port") or find_port(QC_VID)
    if not p:
        raise RuntimeError("Nie znaleziono portu DIAG Qualcomm (VID 05C6). Włącz tryb DIAG (np. setprop sys.usb.config diag,adb).")
    return p


def _chipset(c: RunCtx):
    from gsm_toolkit.platforms.qualcomm import chipset_from_hwid, match_props
    if c.p("hwid"):
        return chipset_from_hwid(c.p("hwid"))
    if c.device.get("transport") == "adb":
        props = c.adb.getprop()
        hw = " ".join(props.get(k, "") for k in ("ro.board.platform", "ro.hardware", "ro.soc.model", "ro.product.board"))
        return {"chipset": match_props(hw) or "nie rozpoznano", "właściwości": hw}
    return _with_edl(c, lambda t: t.info(c.op))


def _edl_diag(c: RunCtx):
    from gsm_toolkit.protocols.modes import detect_all
    from gsm_toolkit.protocols.usb_detect import usb_diagnostics
    devs, errors = detect_all()
    edl = [d.to_dict() for d in devs if d.mode == "edl"]
    res = {"urządzenia_EDL": edl or "brak urządzenia 05c6:9008", "błędy_wykrywania": errors, "usb": usb_diagnostics()}
    from gsm_toolkit.core.tools import TOOLS
    res["narzędzie_edl"] = "dostępne" if TOOLS["edl"].available() else TOOLS["edl"].install_hint()
    return res


def _sahara(c: RunCtx):
    from gsm_toolkit.protocols.edl import parse_sahara_hello
    if c.p("hello"):
        return parse_sahara_hello(c.path("hello").read_bytes())
    return _with_edl(c, lambda t: t.info(c.op))


def _firehose(c: RunCtx):
    return _with_edl(c, lambda t: {"storage": t.storage_info(c.op)})


def _programmer(c: RunCtx):
    from gsm_toolkit.protocols.edl import validate_programmer
    return validate_programmer(c.path("loader"), c.p("hwid", ""), c.p("pk_hash", ""))


def _read(c: RunCtx):
    from gsm_toolkit.storage.partitions import backup_partitions
    names = names_param(c)
    if not names:
        raise ValueError("Podaj partycje")
    return _with_edl(c, lambda t: backup_partitions(t, names, c.op, "edl"))


def _write(c: RunCtx):
    from gsm_toolkit.core.safety import check_partition_write
    name = c.p("partition")
    check_partition_write(name or "")
    return _with_edl(c, lambda t: t.write_partition(name, c.path("image"), c.op))


def _native_only(t):
    if not hasattr(t, "peek"):
        raise RuntimeError("Ta operacja jest dostępna tylko w natywnym silniku EDL (wymaga pyusb i libusb).")
    return t


def _peek(c: RunCtx):
    addr = int(str(c.p("address", "0")), 0)
    size = int(c.p("size", 256))
    data = _with_edl(c, lambda t: _native_only(t).peek(addr, size, c.op))
    res = {"adres": hex(addr), "rozmiar": len(data),
           "hex": "\n".join(f"{addr + i:08x}  {data[i:i + 16].hex(' ')}" for i in range(0, min(len(data), 4096), 16))}
    if c.p("out"):
        Path(c.p("out")).write_bytes(data)
        res["plik"] = c.p("out")
    return res


def _erase(c: RunCtx):
    from gsm_toolkit.core.safety import check_partition_write
    name = c.p("partition") or ""
    check_partition_write(name)
    return _with_edl(c, lambda t: _native_only(t).erase_partition(name, c.op))


def _qcn_backup(c: RunCtx):
    from gsm_toolkit.protocols.diag import qcn_backup
    serial = c.serial or c.p("serial", "")
    out = Path(c.p("out") or out_dir(c, "outdir", "qcn") / f"qcn_{serial or 'dev'}_{time.strftime('%Y%m%d-%H%M%S')}.json")
    return str(qcn_backup(_port(c), out, serial, ctx=c.op))


def _qcn_restore(c: RunCtx):
    from gsm_toolkit.protocols.diag import qcn_restore
    serial = c.serial or c.p("serial", "")
    return qcn_restore(_port(c), c.path("backup"), serial, c.op)


def _nv(c: RunCtx):
    from gsm_toolkit.protocols.diag import analyze_nv_backup, compare_nv_backups, export_nv_csv
    res = analyze_nv_backup(c.path("backup"))
    if c.p("compare"):
        res["porównanie"] = compare_nv_backups(c.path("backup"), c.path("compare"))
    if c.p("csv"):
        res["csv"] = str(export_nv_csv(c.path("backup"), Path(c.p("csv"))))
    return res


def _diag_info(c: RunCtx):
    from gsm_toolkit.protocols.diag import DiagPort
    port = _port(c)
    dp = DiagPort(port)
    try:
        return {"port": port, **dp.info()}
    finally:
        dp.close()


def _modem(c: RunCtx):
    from gsm_toolkit.service.diagnostics import diagnose_modem
    a = c.adb
    props = a.getprop()
    keys = [k for k in props if any(s in k for s in ("baseband", "radio", "modem", "ril", "telephony", "gsm."))]
    return {"właściwości_modemu": {k: props[k] for k in sorted(keys)},
            "diagnoza": diagnose_modem(props, a.shell("dumpsys telephony.registry | head -200", timeout=20)).to_dict()}


def _loader_compat(c: RunCtx):
    from gsm_toolkit.protocols.edl import validate_programmer
    hwid, pk = c.p("hwid", ""), c.p("pk_hash", "")
    if not hwid and c.p("query"):
        info = _with_edl(c, lambda t: t.identify() if hasattr(t, "identify") else t.info(c.op))
        hwid, pk = info.get("hwid", ""), info.get("pk_hash", "")
    return validate_programmer(c.path("loader"), hwid, pk)


def _edl_errors(c: RunCtx):
    from gsm_toolkit.protocols.edl import diagnose_edl_errors, parse_edl_output
    text = c.p("text") or (c.path("log").read_text(errors="replace") if c.p("log") else "")
    return {"rozpoznane": parse_edl_output(text), "diagnoza": diagnose_edl_errors(text) or ["Brak znanych błędów."]}


ACTIONS = [
    Action("qc.chipset", S, "Rozpoznawanie chipsetu Qualcomm", _chipset,
           [Param("hwid", "HWID/MSM ID (opcjonalnie, np. 0x000c30e1)")], status=FULL,
           description="Z HWID (Sahara) lub z właściwości ADB; baza MSM ID w platforms.qualcomm.",
           covers=["Rozpoznawanie chipsetów Qualcomm."], module="platforms.qualcomm"),
    Action("qc.edl_diag", S, "Diagnostyka połączenia EDL", _edl_diag, status=FULL,
           covers=["Diagnostyka połączenia EDL."], module="protocols.modes, protocols.usb_detect"),
    Action("qc.sahara", S, "Protokół Sahara (HELLO / info)", _sahara,
           [Param("hello", "Zrzut pakietu HELLO (opcjonalnie)", "file"), LOADER, MEMORY, ENGINE], status=NATIVE,
           description="Natywny Sahara (pyusb): HELLO, tryb poleceń (serial, HWID, PK hash, wersja SBL), wysyłanie "
                       "programmera; fallback do bkerler/edl.",
           covers=["Obsługa protokołu Sahara."], module="protocols.native.sahara"),
    Action("qc.firehose", S, "Firehose — informacje o pamięci", _firehose, [LOADER, MEMORY, ENGINE], status=NATIVE,
           description="Natywny Firehose: configure (renegocjacja payloadu), getstorageinfo, GPT.",
           covers=["Obsługa Firehose.", "Odczyt informacji o pamięci."], module="protocols.native.firehose"),
    Action("qc.programmer", S, "Plik programmer — analiza", _programmer,
           [Param("loader", "Programmer", "file", required=True), Param("hwid", "HWID"), Param("pk_hash", "PK hash")],
           status=FULL, covers=["Obsługa plików programmer."], module="protocols.edl.validate_programmer"),
    Action("qc.read", S, "Odczyt partycji (EDL)", _read,
           [Param("partitions", "Partycje", required=True), LOADER, MEMORY, ENGINE], status=NATIVE,
           description="Partycje z GPT odczytane przez Firehose <read>; kopia z manifestem sha256.",
           covers=["Odczyt partycji."], module="protocols.native.firehose.read_partition"),
    Action("qc.write", S, "Zapis partycji (EDL)", _write,
           [Param("partition", "Partycja", required=True), Param("image", "Obraz", "file", required=True), LOADER, MEMORY,
            ENGINE], dangerous=True, status=NATIVE, description="Automatyczna kopia przed zapisem; FRP/persist zablokowane.",
           covers=["Zapis partycji."], module="protocols.native.firehose.write_partition"),
    Action("qc.peek", S, "Podgląd pamięci (Firehose peek, tylko odczyt)", _peek,
           [Param("address", "Adres (np. 0x100000)", required=True), Param("size", "Rozmiar (1–65536)", "int", 256),
            Param("out", "Zapisz do pliku (opcjonalnie)", "save"), LOADER, MEMORY, ENGINE], status=NATIVE,
           description="Tylko odczyt; komenda poke celowo nie jest zaimplementowana.",
           covers=["Obsługa Firehose."], module="protocols.native.firehose.peek"),
    Action("qc.erase", S, "Kasowanie partycji (Firehose erase)", _erase,
           [Param("partition", "Partycja", required=True), LOADER, MEMORY, ENGINE], dangerous=True, status=NATIVE,
           description="Automatyczna kopia przed kasowaniem; FRP/persist zablokowane.",
           covers=["Obsługa Firehose."], module="protocols.native.firehose.erase_partition"),
    Action("qc.qcn_backup", S, "Kopia QCN (NV przez DIAG)", _qcn_backup,
           [PORT, Param("serial", "Numer seryjny (gdy brak urządzenia ADB)"), Param("out", "Plik", "save")],
           status=NATIVE, description="Odczyt NV przez DIAG (tylko odczyt, elementy IMEI/MEID pomijane); "
                                      "kopia wiąże się z numerem seryjnym urządzenia.",
           covers=["Tworzenie kopii QCN."], module="protocols.diag.qcn_backup"),
    Action("qc.qcn_restore", S, "Przywracanie QCN (to samo urządzenie)", _qcn_restore,
           [Param("backup", "Kopia QCN (JSON)", "file", required=True), PORT, Param("serial", "Numer seryjny")],
           dangerous=True, status=HARDWARE,
           description="Tylko na urządzenie źródłowe; elementy IMEI/MEID/ESN są zawsze pomijane.",
           covers=["Przywracanie kopii QCN."], module="protocols.diag.qcn_restore"),
    Action("qc.nv", S, "Analiza / porównanie / eksport danych NV", _nv,
           [Param("backup", "Kopia QCN/NV (JSON)", "file", required=True),
            Param("compare", "Porównaj z kopią (opcjonalnie)", "file"), Param("csv", "Eksport CSV (opcjonalnie)", "save")],
           status=FULL, covers=["Analiza danych NV."], module="protocols.diag.analyze_nv_backup"),
    Action("qc.diag", S, "Odczyt informacji DIAG", _diag_info, [PORT], status=NATIVE,
           description="Wersja, build ID, ESN, status (tryb RF, SID/NID) przez HDLC/CRC-16 na ttyUSB.",
           covers=["Odczyt informacji DIAG."], module="protocols.diag.DiagPort"),
    Action("qc.modem", S, "Analiza danych modemu", _modem, status=DEVICE,
           covers=["Analiza danych modemu."], module="service.diagnostics.diagnose_modem"),
    Action("qc.loader_compat", S, "Zgodność loadera z urządzeniem", _loader_compat,
           [Param("loader", "Programmer", "file", required=True), Param("hwid", "HWID (opcjonalnie)"),
            Param("pk_hash", "PK hash (opcjonalnie)"), Param("query", "Odczytaj HWID z urządzenia (EDL)", "bool", False), ENGINE],
           status=FULL, covers=["Weryfikacja zgodności loadera."], module="protocols.edl.validate_programmer"),
    Action("qc.edl_errors", S, "Diagnostyka błędów EDL", _edl_errors,
           [Param("log", "Log edl", "file"), Param("text", "lub wklej log", "multiline")], status=FULL,
           covers=["Diagnostyka błędów EDL."], module="protocols.edl.diagnose_edl_errors"),
]
