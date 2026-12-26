"""Diagnostyka serwisowa: bootloop, soft brick, uruchamianie, OTA, USB, ładowanie, bateria, pamięć, modem, sieć,
system, analiza logów awarii, naprawa plików systemowych (reflash z oficjalnego firmware), raporty.

Logika analizy (parsery logów, reguły) działa na tekście — testowana syntetycznie.
Zbieranie danych wymaga podłączonego urządzenia (ADB) — NIETESTOWANE na telefonie.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from gsm_toolkit.core.reports import Report


@dataclass
class Finding:
    area: str
    severity: str          # info | ostrzeżenie | błąd
    message: str
    advice: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class DiagResult:
    area: str
    findings: list[Finding] = field(default_factory=list)
    data: dict = field(default_factory=dict)

    def add(self, severity: str, message: str, advice: str = "") -> None:
        self.findings.append(Finding(self.area, severity, message, advice))

    @property
    def status(self) -> str:
        sev = {f.severity for f in self.findings}
        return "błąd" if "błąd" in sev else "ostrzeżenie" if "ostrzeżenie" in sev else "OK"

    def to_dict(self) -> dict:
        return {"obszar": self.area, "status": self.status, "ustalenia": [f.to_dict() for f in self.findings],
                "dane": self.data}


# --- analiza logów awarii ------------------------------------------------------------------------
CRASH_PATTERNS = [
    ("FATAL EXCEPTION", r"FATAL EXCEPTION(?: IN SYSTEM PROCESS)?:\s*(\S+)", "Awaria aplikacji (Java)"),
    ("ANR", r"ANR in (\S+)", "Aplikacja nie odpowiada (ANR)"),
    ("Native crash", r"Fatal signal (\d+) \((\w+)\)", "Awaria natywna (sygnał)"),
    ("Tombstone", r"\*\*\* \*\*\* \*\*\*.*?\n.*?Build fingerprint: '([^']+)'", "Tombstone (zrzut awarii natywnej)"),
    ("Kernel panic", r"Kernel panic - not syncing:\s*([^\n]+)", "Panika jądra"),
    ("Watchdog", r"(?:WATCHDOG KILLING SYSTEM PROCESS|Watchdog: \*\*\* WATCHDOG)[^\n]*", "Watchdog zabił system_server"),
    ("system_server", r"(system_server.*?(?:died|crash))", "Restart system_server"),
    ("Boot failure", r"(init: .*?(?:failed|Failed)[^\n]*)", "Błąd usługi init"),
    ("dm-verity", r"(dm-verity[^\n]*(?:corrupt|error|fail)[^\n]*|verity[^\n]*corruption[^\n]*)", "Naruszenie dm-verity"),
    ("AVB", r"(avb[^\n]*(?:ERROR|fail)[^\n]*)", "Błąd Android Verified Boot"),
    ("FS error", r"(EXT4-fs error[^\n]*|F2FS-fs[^\n]*error[^\n]*)", "Błąd systemu plików"),
    ("OOM", r"(Out of memory: Killed process[^\n]*|lowmemorykiller[^\n]*Kill[^\n]*)", "Brak pamięci (OOM)"),
    ("Thermal", r"(thermal[^\n]*shutdown[^\n]*)", "Wyłączenie termiczne"),
    ("Modem crash", r"(modem[^\n]*(?:crash|SSR|subsystem restart)[^\n]*|subsys-restart[^\n]*modem[^\n]*)", "Restart modemu (SSR)"),
]


def analyze_crash_log(text: str, limit: int = 50) -> dict:
    """Analiza logów awarii (logcat, dmesg, tombstone, last_kmsg)."""
    events = []
    counts: dict[str, int] = {}
    for key, pattern, label in CRASH_PATTERNS:
        for m in re.finditer(pattern, text, re.S if key == "Tombstone" else 0):
            counts[label] = counts.get(label, 0) + 1
            if len(events) < limit:
                events.append({"typ": label, "szczegóły": m.group(1) if m.groups() else m.group(0)})
    apps: dict[str, int] = {}
    for m in re.finditer(r"Process: ([\w.:]+), PID", text):
        apps[m.group(1)] = apps.get(m.group(1), 0) + 1
    return {"zdarzenia": events, "liczniki": counts,
            "najczęściej_awaryjne": sorted(apps.items(), key=lambda x: -x[1])[:10]}


# --- reguły diagnostyczne (czyste funkcje na danych) ---------------------------------------------
def diagnose_bootloop(boot_info: dict, log_text: str = "") -> DiagResult:
    """boot_info: sys.boot_completed, boot_count/uptime, ro.boot.bootreason, sys.boot.reason, last_reboot itp."""
    r = DiagResult("Bootloop")
    reason = (boot_info.get("sys.boot.reason") or boot_info.get("ro.boot.bootreason") or "").lower()
    uptime = float(boot_info.get("uptime", 0) or 0)
    completed = str(boot_info.get("sys.boot_completed", "")) == "1"
    r.data = {"powód_restartu": reason, "uptime_s": uptime, "boot_completed": completed}
    if not completed and uptime > 300:
        r.add("błąd", "System nie zakończył uruchamiania po >5 min.", "Sprawdź logi init/zygote; rozważ wipe cache lub reflash.")
    if any(k in reason for k in ("kernel_panic", "watchdog", "wdog", "panic")):
        r.add("błąd", f"Ostatni restart z powodu: {reason}", "Analizuj last_kmsg/pstore; możliwy problem jądra/sprzętu.")
    if "bootloop" in reason or "rescueparty" in reason:
        r.add("błąd", f"Wykryto pętlę restartów ({reason}).", "Rescue Party — wejdź do recovery, wipe cache, ewentualnie reflash.")
    crash = analyze_crash_log(log_text)
    if crash["liczniki"].get("Restart system_server") or crash["liczniki"].get("Watchdog zabił system_server"):
        r.add("błąd", "Wielokrotny restart system_server.", "Najczęściej uszkodzona aplikacja systemowa lub niezgodny moduł Magisk.")
    if crash["liczniki"].get("Naruszenie dm-verity"):
        r.add("błąd", "dm-verity wykryło modyfikację partycji systemowej.", "Wgraj oficjalne obrazy system/vendor/vbmeta.")
    r.data["awarie"] = crash["liczniki"]
    if not r.findings:
        r.add("info", "Brak oznak bootloopa.")
    return r


def diagnose_soft_brick(mode: str, fastboot_vars: dict | None = None) -> DiagResult:
    """Soft brick: urządzenie widoczne tylko w fastboot/recovery/EDL/BROM — ocena i ścieżka naprawy."""
    r = DiagResult("Soft brick")
    v = fastboot_vars or {}
    r.data = {"tryb": mode}
    paths = {
        "fastboot": "Wgraj oficjalny pakiet przez Fastboot (Firmware i flashowanie).",
        "fastbootd": "Wgraj partycje dynamiczne (system/vendor/product) w fastbootd.",
        "recovery": "Spróbuj wipe cache, następnie adb sideload oficjalnego OTA.",
        "sideload": "Wgraj oficjalny pakiet OTA przez sideload.",
        "edl": "Urządzenie w EDL 9008 — flashowanie przez Firehose z oficjalnym programmerem.",
        "brom": "MediaTek BROM — flashowanie scatter przez mtkclient.",
        "preloader": "MediaTek Preloader — flashowanie scatter przez mtkclient.",
        "download": "Samsung Download Mode — wgraj oficjalny firmware (Odin4/Heimdall).",
        "unisoc_download": "Unisoc Download — flashowanie PAC przez spd_dump.",
    }
    if mode in ("adb", "system"):
        r.add("info", "Urządzenie uruchamia system — to nie jest soft brick.")
    elif mode in paths:
        r.add("ostrzeżenie", f"Urządzenie dostępne tylko w trybie: {mode}.", paths[mode])
    else:
        r.add("błąd", "Urządzenie niewykrywane w żadnym trybie.", "Sprawdź kabel/port, sterowniki (udev), spróbuj wymusić EDL/BROM/Download kombinacją klawiszy.")
    if v:
        if v.get("unlocked", "").lower() == "no":
            r.add("info", "Bootloader zablokowany — możliwe tylko wgrywanie podpisanego, oficjalnego firmware.")
        if v.get("slot-unbootable:a") == "yes" or v.get("slot-unbootable:b") == "yes":
            r.add("ostrzeżenie", "Jeden ze slotów oznaczony jako nieuruchamialny.", "Ustaw aktywny drugi slot lub wgraj obrazy do obu slotów.")
        cur = v.get("current-slot")
        if cur and v.get(f"slot-retry-count:{cur}") == "0":
            r.add("ostrzeżenie", f"Slot {cur} wyczerpał liczbę prób uruchomienia.", "Przełącz slot (fastboot set_active).")
    return r


def diagnose_boot_errors(log_text: str) -> DiagResult:
    r = DiagResult("Błędy uruchamiania")
    c = analyze_crash_log(log_text)
    r.data = c
    for label in ("Błąd usługi init", "Naruszenie dm-verity", "Błąd Android Verified Boot", "Błąd systemu plików", "Panika jądra"):
        if c["liczniki"].get(label):
            r.add("błąd", f"{label}: {c['liczniki'][label]}×")
    if not r.findings:
        r.add("info", "Nie znaleziono typowych błędów uruchamiania w logu.")
    return r


def diagnose_update(ota: dict, log_text: str = "") -> DiagResult:
    r = DiagResult("Aktualizacje")
    r.data = ota
    if "ERROR" in log_text.upper() and "update_engine" in log_text:
        m = re.search(r"update_engine[^\n]*(ErrorCode::\w+|error code \d+)[^\n]*", log_text)
        r.add("błąd", f"update_engine zgłasza błąd: {m.group(1) if m else 'nieznany'}",
              "Sprawdź wolne miejsce, zgodność pakietu i stan slotów; ewentualnie 'Naprawa przerwanej aktualizacji'.")
    for code, msg in {"kPayloadHashMismatchError": "Uszkodzony pakiet (hash)", "kDownloadStateInitializationError": "Błąd pobierania",
                      "kNotEnoughSpace": "Za mało miejsca", "kPostinstallRunnerError": "Błąd postinstall",
                      "kFilesystemVerifierError": "Błąd weryfikacji systemu plików"}.items():
        if code in log_text:
            r.add("błąd", msg, "Pobierz pakiet ponownie / zwolnij miejsce / wgraj pełny firmware.")
    if str(ota.get("ota_disable_automatic_update", "")) == "1":
        r.add("info", "Automatyczne aktualizacje są wyłączone.")
    if not r.findings:
        r.add("info", "Brak oznak problemów z aktualizacją.")
    return r


def diagnose_usb(usb: dict, com: dict | None = None) -> DiagResult:
    r = DiagResult("USB")
    r.data = {"usb": usb, "com": com or {}}
    ok_msgs = ("Nie wykryto problemów", "Brak problemów z dostępem")
    for p in list(usb.get("problemy", [])) + list((com or {}).get("problemy", [])):
        if p not in ok_msgs:
            r.add("ostrzeżenie", p)
    mobile = [d for d in usb.get("urządzenia", []) if isinstance(d, dict) and d.get("mode", "unknown") != "unknown"]
    if not mobile:
        r.add("ostrzeżenie", "Nie wykryto telefonu na magistrali USB.",
              "Inny kabel (z liniami danych), inny port (USB 2.0), tryb MTP/transfer plików.")
    if not r.findings:
        r.add("info", "USB bez zastrzeżeń.")
    return r


def diagnose_charging(bat: dict) -> DiagResult:
    """bat: wynik android.device_info.parse_battery (+ opcjonalnie prąd_mA)."""
    r = DiagResult("Ładowanie")
    r.data = bat
    status = str(bat.get("stan_ładowania", "")).lower()
    plugged = bat.get("zasilanie", "brak") not in ("brak", "")
    current = bat.get("prąd_mA")
    if plugged and status in ("rozładowywanie", "nie ładuje"):
        r.add("błąd", "Zasilacz podłączony, ale bateria się nie ładuje.",
              "Sprawdź gniazdo/kabel/ładowarkę, temperaturę baterii, układ ładowania.")
    if current is not None and plugged and abs(float(current)) < 100:
        r.add("ostrzeżenie", f"Bardzo niski prąd ładowania ({current} mA).", "Wymień kabel/ładowarkę; wyczyść gniazdo.")
    if not plugged:
        r.add("info", "Ładowarka niepodłączona — test ładowania wymaga podłączenia zasilacza.")
    if not [f for f in r.findings if f.severity != "info"] and plugged:
        r.add("info", "Ładowanie bez wykrytych problemów.")
    return r


def diagnose_battery(bat: dict) -> DiagResult:
    r = DiagResult("Bateria")
    r.data = bat
    t = bat.get("temperatura_C")
    if t is not None:
        if t >= 45:
            r.add("błąd", f"Wysoka temperatura baterii: {t} °C.", "Przerwij ładowanie, sprawdź obciążenie i stan baterii.")
        elif t <= 0:
            r.add("ostrzeżenie", f"Niska temperatura baterii: {t} °C.")
    health = str(bat.get("kondycja", "")).lower()
    if health and health not in ("dobry", "nieznany"):
        r.add("błąd", f"Kondycja baterii: {health}.", "Rozważ wymianę baterii.")
    v = bat.get("napięcie_mV")
    if v and (v < 3300 or v > 4500):
        r.add("ostrzeżenie", f"Nietypowe napięcie: {v} mV.")
    cyc = str(bat.get("liczba_cykli", ""))
    if cyc.isdigit() and int(cyc) > 800:
        r.add("ostrzeżenie", f"Duża liczba cykli: {cyc}.", "Pojemność mogła znacząco spaść.")
    if bat.get("obecna") == "false":
        r.add("błąd", "System zgłasza brak baterii.", "Sprawdź złącze baterii.")
    if not r.findings:
        r.add("info", "Bateria w normie.")
    return r


def diagnose_memory(meminfo: dict, df: list[dict], mem_hw: dict | None = None) -> DiagResult:
    r = DiagResult("Pamięć")
    r.data = {"ram": meminfo, "storage": df, "układ": mem_hw or {}}
    total, avail = meminfo.get("MemTotal", 0), meminfo.get("MemAvailable", 0)
    if total and avail / total < 0.1:
        r.add("ostrzeżenie", f"Mało wolnej RAM: {avail // 1024} MiB z {total // 1024} MiB.", "Zamknij aplikacje / sprawdź procesy w tle.")
    for d in df:
        pct = int(str(d.get("użycie", "0")).rstrip("%") or 0) if str(d.get("użycie", "0")).rstrip("%").isdigit() else 0
        if d.get("punkt") in ("/data", "/storage/emulated", "/sdcard") and pct >= 90:
            r.add("błąd" if pct >= 97 else "ostrzeżenie", f"Partycja {d['punkt']} zapełniona w {pct}%.",
                  "Zwolnij miejsce — pełna pamięć powoduje błędy aktualizacji i spowolnienia.")
    if mem_hw:
        if "krytyczny" in str(mem_hw.get("pre_EOL", "")) or "przekroczony" in str(mem_hw.get("zużycie_typ_B", "")):
            r.add("błąd", "Pamięć flash bliska końca żywotności.", "Rozważ wymianę układu pamięci / płyty.")
    if not r.findings:
        r.add("info", "Pamięć bez zastrzeżeń.")
    return r


def diagnose_modem(props: dict, telephony: str = "") -> DiagResult:
    r = DiagResult("Modem")
    base = props.get("gsm.version.baseband", "")
    r.data = {"baseband": base, "ril": props.get("gsm.version.ril-impl", "")}
    if not base or base.lower() in ("unknown", ""):
        r.add("błąd", "Brak wersji baseband (modem nie zgłasza się).",
              "Możliwe uszkodzenie partycji modem/EFS/NV lub niezgodny firmware modemu — wgraj oficjalny firmware.")
    if "IMEI" in telephony and re.search(r"IMEI[^\n]*(null|0{14,})", telephony):
        r.add("błąd", "IMEI niedostępny/zerowy.", "Przywróć kopię EFS/NVRAM/QCN z TEGO SAMEGO urządzenia lub skontaktuj się z serwisem autoryzowanym.")
    if "SSR" in telephony or "subsystem restart" in telephony:
        r.add("ostrzeżenie", "Wykryto restarty podsystemu modemu.")
    if not r.findings:
        r.add("info", "Modem odpowiada.")
    return r


def diagnose_network(props: dict, telephony: str = "", connectivity: str = "") -> DiagResult:
    r = DiagResult("Sieć")
    sim = props.get("gsm.sim.state", "")
    op = props.get("gsm.operator.alpha", "")
    r.data = {"sim": sim, "operator": op, "typ_sieci": props.get("gsm.network.type", "")}
    if sim and all(s.strip().upper() in ("ABSENT", "NOT_READY", "UNKNOWN", "") for s in sim.split(",")):
        r.add("ostrzeżenie", f"Brak gotowej karty SIM ({sim}).", "Sprawdź kartę/tackę/czytnik SIM.")
    if "PIN_REQUIRED" in sim or "PUK_REQUIRED" in sim:
        r.add("info", "Karta SIM wymaga PIN/PUK.")
    if "mServiceState=1" in telephony or "OUT_OF_SERVICE" in telephony:
        r.add("ostrzeżenie", "Brak zasięgu sieci (OUT_OF_SERVICE).", "Sprawdź antenę, pasma, ustawienia APN i tryb sieci.")
    if connectivity and "NOT_CONNECTED" in connectivity and "WIFI" not in connectivity:
        r.add("info", "Brak aktywnego połączenia danych.")
    if not r.findings:
        r.add("info", "Sieć bez zastrzeżeń.")
    return r


def diagnose_system(props: dict, log_text: str = "", root: dict | None = None) -> DiagResult:
    r = DiagResult("System")
    r.data = {"android": props.get("ro.build.version.release"), "patch": props.get("ro.build.version.security_patch"),
              "verified_boot": props.get("ro.boot.verifiedbootstate"), "root": root or {}}
    vbs = props.get("ro.boot.verifiedbootstate", "")
    if vbs and vbs != "green":
        r.add("ostrzeżenie", f"Stan Verified Boot: {vbs}.", "orange = odblokowany bootloader; red = naruszona integralność.")
    patch = props.get("ro.build.version.security_patch", "")
    if patch and patch < "2024-01-01":
        r.add("ostrzeżenie", f"Stare poprawki bezpieczeństwa ({patch}).", "Zaktualizuj system oficjalnym firmware.")
    if props.get("ro.build.tags", "") == "test-keys":
        r.add("info", "Firmware podpisany test-keys (custom ROM lub kompilacja deweloperska).")
    c = analyze_crash_log(log_text)
    if sum(c["liczniki"].values()) > 20:
        r.add("ostrzeżenie", f"Dużo awarii w logach ({sum(c['liczniki'].values())}).", "Zobacz analizę logów awarii.")
    if not r.findings:
        r.add("info", "System bez zastrzeżeń.")
    return r


# --- zbieranie danych z urządzenia (ADB) ---------------------------------------------------------
def collect_and_diagnose(adb, areas: list[str] | None = None, log=None) -> list[DiagResult]:
    """Zbiera dane przez ADB i uruchamia diagnostykę wskazanych obszarów."""
    from gsm_toolkit.android.device_info import parse_battery, parse_df, parse_meminfo
    from gsm_toolkit.android.system import ota_status
    from gsm_toolkit.protocols.serial_ports import com_diagnostics
    from gsm_toolkit.protocols.usb_detect import usb_diagnostics
    from gsm_toolkit.storage.memory import memory_info_adb
    say = log or (lambda s: None)
    areas = areas or ["bootloop", "boot", "update", "usb", "charging", "battery", "memory", "modem", "network", "system"]
    say("Zbieranie danych z urządzenia…")
    props = adb.getprop()
    logtxt = adb.logcat(3000, "all") if hasattr(adb, "logcat") else ""
    try:
        logtxt += "\n" + adb.shell("dmesg 2>/dev/null | tail -500", timeout=20)
    except Exception:  # noqa: BLE001
        pass
    bat = parse_battery(adb.shell("dumpsys battery"))
    res: list[DiagResult] = []
    for a in areas:
        say(f"Diagnostyka: {a}")
        if a == "bootloop":
            up = adb.shell("cat /proc/uptime").split()[:1]
            res.append(diagnose_bootloop({**props, "uptime": up[0] if up else 0}, logtxt))
        elif a == "boot":
            res.append(diagnose_boot_errors(logtxt))
        elif a == "update":
            res.append(diagnose_update(ota_status(adb), logtxt))
        elif a == "usb":
            res.append(diagnose_usb(usb_diagnostics(), com_diagnostics()))
        elif a == "charging":
            res.append(diagnose_charging(bat))
        elif a == "battery":
            res.append(diagnose_battery(bat))
        elif a == "memory":
            try:
                hw = memory_info_adb(adb)
            except Exception:  # noqa: BLE001
                hw = {}
            res.append(diagnose_memory(parse_meminfo(adb.shell("cat /proc/meminfo")), parse_df(adb.shell("df -k")), hw))
        elif a == "modem":
            res.append(diagnose_modem(props, adb.shell("dumpsys telephony.registry | head -200", timeout=20)))
        elif a == "network":
            res.append(diagnose_network(props, adb.shell("dumpsys telephony.registry | head -200", timeout=20),
                                        adb.shell("dumpsys connectivity | head -60", timeout=20)))
        elif a == "system":
            res.append(diagnose_system(props, logtxt))
    return res


def diagnostic_report(device: dict, results: list[DiagResult], crash: dict | None = None) -> Report:
    rep = Report(f"Raport diagnostyczny — {device.get('model', device.get('serial', 'urządzenie'))}", "diagnostyka")
    rep.add("Urządzenie", device)
    rep.add("Podsumowanie", [{"obszar": r.area, "status": r.status} for r in results])
    for r in results:
        rep.add(f"Obszar: {r.area}", r.to_dict())
    if crash:
        rep.add("Analiza logów awarii", crash)
    return rep


# --- naprawa -------------------------------------------------------------------------------------
REPAIRABLE = ["boot", "init_boot", "vendor_boot", "dtbo", "vbmeta", "vbmeta_system", "system", "system_ext", "vendor",
              "product", "odm", "recovery"]


def repair_system_files(firmware_dir: Path, ctx, serial: str | None = None, partitions: list[str] | None = None) -> Report:
    """Naprawa uszkodzonych plików systemowych w uprawnionych przypadkach: ponowne wgranie WYŁĄCZNIE oficjalnych
    obrazów partycji systemowych z rozpakowanego firmware (bez userdata, bez partycji identyfikacyjnych)."""
    from gsm_toolkit.firmware.flasher import Flasher, plan_from_directory
    plan = plan_from_directory(Path(firmware_dir), "fastboot")
    allowed = set(partitions or REPAIRABLE)
    for it in plan.items:
        it.selected = it.partition in allowed
    plan.wipe_data = False
    ctx.step(f"Naprawa: wgrywanie {[i.partition for i in plan.selected()]}")
    return Flasher(ctx, serial).execute(plan)


def restore_official_firmware(package: Path, ctx, serial: str | None = None, method: str = "auto") -> Report:
    """Przywracanie oficjalnego firmware: rozpoznanie pakietu → plan → Flasher (z weryfikacją zgodności)."""
    from gsm_toolkit.firmware.detect import identify
    from gsm_toolkit.firmware.flasher import FlashPlan, Flasher, plan_from_directory
    p = Path(package)
    typ = identify(p)["typ"] if p.is_file() else "katalog"
    ctx.step(f"Pakiet: {typ}")
    if p.is_dir():
        plan = plan_from_directory(p, "fastboot" if method == "auto" else method)
    elif "OTA" in typ or "zip" in typ.lower():
        plan = FlashPlan("sideload", [], package=p)
    elif "PAC" in typ:
        plan = FlashPlan("unisoc", [], package=p)
    elif "scatter" in typ:
        plan = FlashPlan("mtk", [], package=p)
    elif "rawprogram" in typ:
        plan = FlashPlan("edl", [], package=p)
    else:
        raise ValueError(f"Nieobsługiwany typ pakietu do automatycznego przywracania: {typ}")
    return Flasher(ctx, serial).execute(plan)
