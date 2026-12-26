"""Windows: informacje i instrukcje instalacji sterowników (aplikacja projektowana głównie pod Linux/Debian)."""
from __future__ import annotations

DRIVERS = [
    {"nazwa": "Google USB Driver (ADB/Fastboot)", "źródło": "https://developer.android.com/studio/run/win-usb",
     "uwagi": "Menedżer urządzeń → Aktualizuj sterownik → wskaż folder usb_driver. Alternatywa: sterownik producenta."},
    {"nazwa": "Samsung USB Driver", "źródło": "https://developer.samsung.com/android-usb-driver",
     "uwagi": "Wymagany dla ADB i Download Mode (Odin). Heimdall na Windows wymaga WinUSB (Zadig)."},
    {"nazwa": "Qualcomm HS-USB QDLoader 9008", "źródło": "Pakiet producenta / Windows Update",
     "uwagi": "Dla QFIL. Narzędzie edl (bkerler) wymaga WinUSB/libusb-win32 przez Zadig zamiast QDLoader."},
    {"nazwa": "MediaTek USB VCOM (Preloader/DA)", "źródło": "Pakiet SP Flash Tool / producenta",
     "uwagi": "mtkclient na Windows wymaga UsbDk (https://github.com/daynix/UsbDk/releases)."},
    {"nazwa": "Unisoc/Spreadtrum SCI USB2Serial", "źródło": "Pakiet ResearchDownload / producenta",
     "uwagi": "spd_dump na Windows: sterownik libusb (Zadig) dla 1782:4d00."},
    {"nazwa": "Zadig (WinUSB/libusb)", "źródło": "https://zadig.akeo.ie/",
     "uwagi": "Options → List All Devices → wybierz urządzenie (np. QUSB_BULK, MediaTek USB Port) → WinUSB → Replace Driver."},
]

CHECKLIST = [
    "Menedżer urządzeń: brak żółtych wykrzykników przy urządzeniu.",
    "adb devices pokazuje urządzenie jako 'device' (nie 'unauthorized').",
    "fastboot devices zwraca numer seryjny w trybie bootloadera.",
    "Porty COM: Menedżer urządzeń → Porty (COM i LPT) — sprawdź numer portu dla DIAG/META.",
    "Konflikty: odinstaluj stare sterowniki (np. przez USBDeview) jeśli urządzenie wykrywane niepoprawnie.",
]


def instructions() -> dict:
    return {"sterowniki": DRIVERS, "lista_kontrolna": CHECKLIST,
            "uwaga": "GSM Toolkit jest rozwijany i testowany na Debianie. Na Windows instrukcje mają charakter informacyjny."}
