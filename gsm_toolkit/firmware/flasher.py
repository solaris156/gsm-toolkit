"""Silnik flashowania: plan (pełny pakiet / wybrane komponenty), backendy, raport, wykrywanie błędów,
naprawa przerwanej aktualizacji.

Backendy: fastboot (wbudowany klient), sideload (adb), Download Mode (heimdall/odin4),
EDL (bkerler/edl), BROM/Preloader (mtkclient), Unisoc (spd_dump).
Wszystkie zapisy przechodzą przez OpContext.guard (dry-run + potwierdzenie).
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from gsm_toolkit.core.reports import Report
from gsm_toolkit.core.safety import OpContext, check_partition_write
from gsm_toolkit.core.tools import CommandError

ERROR_PATTERNS = {
    r"FAILED \(remote: '?(?:Partition|partition).*not found": "Partycja nie istnieje — niezgodny firmware lub zły slot.",
    r"FAILED \(remote: '?.*(locked|Flashing is not allowed)": "Bootloader zablokowany — flash niemożliwy bez oficjalnego odblokowania.",
    r"FAILED \(remote: '?.*(size too large|too large)": "Obraz większy niż partycja.",
    r"anti.?rollback|rollback": "Ochrona anti-rollback — firmware starszy niż dopuszczalny.",
    r"(?i)signature|verification failed|SECURE CHECK FAIL": "Błąd weryfikacji podpisu — firmware nie jest oficjalny dla tego modelu.",
    r"(?i)no such device|device not found|waiting for": "Utracono połączenie z urządzeniem — sprawdź kabel/port.",
    r"(?i)timeout|timed out": "Przekroczono czas — urządzenie przestało odpowiadać.",
    r"(?i)libusb.*(access|permission)|insufficient permissions": "Brak uprawnień USB — reguły udev/plugdev.",
    r"(?i)Odin.*FAIL|Complete\(Write\) operation failed": "Błąd zapisu w trybie Download (Samsung).",
    r"(?i)E:Signature verification failed|Installation aborted": "Recovery odrzucił pakiet (podpis/zgodność).",
    r"(?i)not enough space|no space": "Brak miejsca (super/partycje dynamiczne).",
}


def detect_errors(log_text: str) -> list[str]:
    hits = []
    for pat, msg in ERROR_PATTERNS.items():
        if re.search(pat, log_text, re.I) and msg not in hits:
            hits.append(msg)
    return hits


@dataclass
class FlashItem:
    partition: str
    image: Path
    selected: bool = True


@dataclass
class FlashPlan:
    method: str                      # fastboot | sideload | heimdall | odin4 | edl | mtk | unisoc
    items: list[FlashItem] = field(default_factory=list)
    package: Path | None = None      # pakiet (zip/tar/pac/scatter/rawprogram)
    wipe_data: bool = False
    slot: str = ""
    options: dict = field(default_factory=dict)

    def selected(self) -> list[FlashItem]:
        return [i for i in self.items if i.selected]


def plan_from_directory(directory: Path, method: str = "fastboot") -> FlashPlan:
    """Plan fastboot z katalogu obrazów (np. wynik ekstrakcji payload.bin lub ROM fastboot)."""
    plan = FlashPlan(method)
    skip = {"userdata", "metadata", "frp", "persist", "modemst1", "modemst2", "fsg", "fsc", "nvram", "nvdata", "efs"}
    for img in sorted(directory.glob("*.img")):
        name = img.stem
        plan.items.append(FlashItem(name, img, selected=name not in skip))
    return plan


def plan_from_xiaomi(script: Path) -> FlashPlan:
    from gsm_toolkit.firmware.vendor_formats import xiaomi_flash_script

    info = xiaomi_flash_script(script)
    base = script.parent
    plan = FlashPlan("fastboot", options={"anti_rollback": info["anti_rollback"], "produkt": info["produkt"]})
    for e in info["flash"]:
        plan.items.append(FlashItem(e["partycja"], base / e["plik"], selected=e["partycja"] != "userdata"))
    return plan


def plan_from_motorola(xml: Path) -> FlashPlan:
    from gsm_toolkit.firmware.vendor_formats import motorola_to_fastboot

    plan = FlashPlan("fastboot")
    for c in motorola_to_fastboot(xml):
        if c[0] == "flash":
            plan.items.append(FlashItem(c[1], xml.parent / c[2]))
    return plan


class Flasher:
    def __init__(self, ctx: OpContext, serial: str | None = None):
        self.ctx = ctx
        self.serial = serial
        self.log_lines: list[str] = []
        self._orig_log = ctx.log
        ctx.log = self._capture

    def _capture(self, s: str) -> None:
        self.log_lines.append(s)
        self._orig_log(s)

    def execute(self, plan: FlashPlan) -> Report:
        started = time.time()
        status, error = "OK", ""
        try:
            for it in plan.selected():
                check_partition_write(it.partition)
                if not it.image.exists():
                    raise FileNotFoundError(f"Brak pliku {it.image}")
            getattr(self, f"_flash_{plan.method}")(plan)
        except (CommandError, RuntimeError, ValueError, FileNotFoundError, PermissionError) as e:
            status, error = "BŁĄD", str(e)
            self.ctx.step(f"Błąd: {e}")
        finally:
            self.ctx.log = self._orig_log
        return self.report(plan, status, error, time.time() - started)

    # --- backendy ---------------------------------------------------------
    def _flash_fastboot(self, plan: FlashPlan) -> None:
        from gsm_toolkit.protocols.fastboot import Fastboot

        fb = Fastboot(self.serial)
        items = plan.selected()
        for n, it in enumerate(items, 1):
            if self.ctx.cancel.cancelled:
                raise RuntimeError("Anulowano")
            self.ctx.step(f"[{n}/{len(items)}] {it.partition} ← {it.image.name}")
            fb.flash(it.partition, it.image, self.ctx, plan.slot)
            self.ctx.progress(n, len(items))
        if plan.wipe_data and self.ctx.guard("fastboot -w (kasowanie danych użytkownika)"):
            fb.raw("-w", timeout=300)

    def _flash_sideload(self, plan: FlashPlan) -> None:
        from gsm_toolkit.protocols.adb import Adb

        if not plan.package:
            raise ValueError("Sideload wymaga pakietu ZIP")
        if self.ctx.guard(f"adb sideload {plan.package.name}"):
            Adb(self.serial).sideload(plan.package, on_line=self.ctx.log, cancel=self.ctx.cancel)

    def _flash_odin4(self, plan: FlashPlan) -> None:
        from gsm_toolkit.protocols.heimdall import odin4_flash

        files = {it.partition: it.image for it in plan.selected()}  # klucze BL/AP/CP/CSC/USERDATA
        odin4_flash(files, self.ctx, plan.options.get("device", ""))

    def _flash_heimdall(self, plan: FlashPlan) -> None:
        from gsm_toolkit.protocols.heimdall import heimdall_flash

        heimdall_flash({it.partition: it.image for it in plan.selected()}, self.ctx)

    def _flash_edl(self, plan: FlashPlan) -> None:
        from gsm_toolkit.protocols.edl import EdlTool

        tool = EdlTool(plan.options.get("loader"), plan.options.get("memory", ""))
        if plan.package and plan.package.suffix.lower() == ".xml":
            patch = Path(plan.options.get("patch") or plan.package.with_name(plan.package.name.replace("rawprogram", "patch")))
            tool.flash_qfil(plan.package, patch, plan.package.parent, self.ctx)
        else:
            for it in plan.selected():
                tool.write_partition(it.partition, it.image, self.ctx)

    def _flash_mtk(self, plan: FlashPlan) -> None:
        from gsm_toolkit.protocols.mtk import MtkClient

        client = MtkClient(plan.options.get("loader"))
        if plan.package and "scatter" in plan.package.name.lower():
            client.flash_scatter(plan.package, self.ctx, [i.partition for i in plan.selected()] or None)
        else:
            for it in plan.selected():
                client.write_partition(it.partition, it.image, self.ctx)

    def _flash_unisoc(self, plan: FlashPlan) -> None:
        from gsm_toolkit.protocols.unisoc import SpdDump

        if not plan.package:
            raise ValueError("Unisoc wymaga pliku PAC")
        work = plan.package.parent / (plan.package.stem + "_pac")
        SpdDump.from_pac(plan.package, work).flash_pac(plan.package, work, self.ctx, [i.partition for i in plan.selected()] or None)

    # --- raport -----------------------------------------------------------
    def report(self, plan: FlashPlan, status: str, error: str, duration: float) -> Report:
        log_text = "\n".join(self.log_lines)
        r = Report(f"Raport z flashowania ({plan.method})", "flash")
        r.add("Podsumowanie", {"metoda": plan.method, "status": status, "dry-run": self.ctx.dry_run,
                               "czas_s": round(duration, 1), "pakiet": str(plan.package or ""), "błąd": error})
        r.add("Komponenty", [{"partycja": i.partition, "plik": i.image.name, "wybrany": i.selected} for i in plan.items])
        r.add("Wykryte błędy", detect_errors(log_text) or ["brak"])
        r.add("Kroki", self.ctx.report)
        r.add("Log", log_text[-20000:])
        return r


def repair_interrupted_update(serial: str | None, ctx: OpContext) -> dict:
    """Naprawa przerwanej aktualizacji A/B: analiza slotów w fastboot i przełączenie na sprawny slot."""
    from gsm_toolkit.protocols.fastboot import Fastboot

    fb = Fastboot(serial)
    v = fb.getvar_all()
    cur = v.get("current-slot", "")
    res = {"aktualny_slot": cur, "sloty": {}}
    if not cur:
        res["zalecenie"] = ("Urządzenie bez A/B: wejdź do recovery i ponów `adb sideload` pełnego OTA lub wgraj pełny "
                            "firmware (Download/EDL/BROM). Pliki partycji odtwórz z oficjalnego pakietu.")
        return res
    for s in ("a", "b"):
        res["sloty"][s] = {"successful": v.get(f"slot-successful:{s}", "?"), "unbootable": v.get(f"slot-unbootable:{s}", "?"),
                           "retry": v.get(f"slot-retry-count:{s}", "?")}
    other = "b" if cur.strip("_") == "a" else "a"
    o = res["sloty"][other]
    if o["successful"] == "yes" and o["unbootable"] != "yes":
        res["akcja"] = f"Przełączenie na sprawny slot {other}"
        res["wynik"] = fb.set_active(other, ctx)
    else:
        res["zalecenie"] = "Drugi slot nie jest oznaczony jako sprawny — wgraj pełny oficjalny firmware (fastboot update/payload)."
    return res
