# GSM Toolkit

Modułowa aplikacja desktopowa (Python 3.10+, PySide6/Qt6) dla serwisu telefonów: identyfikacja i diagnostyka,
tryby i protokoły (ADB, Fastboot/fastbootd, EDL, BROM/Preloader, Unisoc, Samsung Download), zarządzanie
aplikacjami, firmware i flashowanie, partycje, kopie zapasowe, Qualcomm, MediaTek, Unisoc, Samsung i inne platformy,
narzędzia serwisowe, sterowniki oraz administracja programu.

> **Uczciwie:** nic nie zostało przetestowane na fizycznym telefonie. Status „pełna” oznacza czysty Python
> przetestowany na danych syntetycznych (pytest). Pozostałe funkcje wymagają urządzenia, narzędzi zewnętrznych
> albo sprzętu.

## Funkcje interfejsu
- ciemny i jasny motyw (QSS), boczny pasek z 13 sekcjami katalogu oraz pulpit ze stanem narzędzi,
- panel urządzenia z auto-wykrywaniem (USB VID/PID, ADB, Fastboot), konsola logów na żywo, pasek postępu, powiadomienia,
- wszystkie długie operacje działają w wątkach (QThread), więc UI się nie blokuje,
- język PL (domyślny) i EN.

## Bezpieczeństwo
- tryb **dry-run** jest domyślnie włączony; operacje zapisu, flashowania i przywracania wymagają potwierdzenia,
- przed zapisem, tam gdzie to możliwe, tworzona jest automatyczna kopia; przywracanie NV/NVRAM/QCN działa tylko na tym samym urządzeniu,
- **nie ma** obchodzenia FRP, zmiany IMEI ani obchodzenia blokad (zapis partycji frp/persistent/config jest zablokowany),
- zarządzanie licencjami pominięto na życzenie użytkownika.

## Instalacja (Debian/Ubuntu)
```bash
git clone https://github.com/solaris156/gsm-toolkit.git && cd gsm-toolkit
./scripts/install_debian.sh      # apt (adb, fastboot, heimdall, ...), venv, reguły udev, grupy plugdev/dialout
gsm-toolkit
```
Ręcznie: `python3 -m venv venv && . venv/bin/activate && pip install -r requirements.txt && python -m gsm_toolkit` (`cryptography` jest potrzebne do deszyfrowania firmware Samsung).
Narzędzia opcjonalne: `pip install edlclient mtkclient`, a także spd_dump, samloader i odin4 (status oraz instrukcje instalacji są na pulpicie).
Windows: sekcja „Sterowniki i środowisko” podaje instrukcje dla sterowników (Google USB, Qualcomm, MediaTek, Unisoc, Samsung).

## Testy
```bash
QT_QPA_PLATFORM=offscreen python3 -m pytest -q     # parsery, logika, pokrycie katalogu, smoke GUI
python3 -m gsm_toolkit --smoke
```

## Struktura
`gsm_toolkit/core` (konfiguracja, SQLite, logi, raporty, użytkownicy, profile, wtyczki, aktualizacje, i18n, bezpieczeństwo),
`protocols` (adb, fastboot, edl, native — Sahara/Firehose, MTK BROM, Unisoc BSL, Odin, mtk, unisoc, heimdall, diag, usb, mtp), `firmware` (payload, sparse, tar.md5, lz4, scatter,
rawprogram, pac, kdz, ofp, formaty producentów, dostawcy firmware), `storage` (gpt, ext4, obrazy, pamięć), `platforms`,
`android`, `service`, `drivers`, `actions` (katalog akcji GUI), `gui`, `plugins` (przykładowa wtyczka).

## Natywne protokoły
Klienci protokołów napisani w czystym Pythonie (`gsm_toolkit/protocols/native`), testowane wyłącznie na symulatorach
urządzeń w `tests/` (**nietestowane na sprzęcie**):

- **Qualcomm Sahara + Firehose** (pyusb, 05C6:9008): HELLO, tryb poleceń (serial, HWID, PK hash, wersja SBL),
  wysyłanie programmera (READ_DATA/READ_DATA_64), configure z renegocjacją payloadu, getstorageinfo, GPT, odczyt,
  zapis i kasowanie partycji (dry-run, potwierdzenie, automatyczna kopia, blokada FRP/persist), peek tylko do odczytu,
  zgodność loadera z HWID/PK hash. Parametr „Silnik EDL”: `native` (domyślnie, z fallbackiem do `edl`, gdy brak
  pyusb/libusb/urządzenia) albo `edl` (bkerler/edl).
- **MediaTek BROM/Preloader** (pyserial, 0E8D:0003 / 0E8D:2000): handshake A0 0A 50 05 z resynchronizacją,
  HW code, sub code, wersje HW/SW, wersja BROM/preloadera, target config (SBC/SLA/DAA i pozostałe bity), ME ID,
  SoC ID, rozpoznawanie chipsetu z wbudowanej bazy HW code. Operacje Download Agenta dalej przez mtkclient.
- **Unisoc/Spreadtrum BSL** (pyusb, 1782:4D00): ramki HDLC 0x7E z escapingiem, CRC16 BootROM i suma kontrolna FDL,
  wersja BootROM/FDL1, CONNECT, wysyłanie i uruchamianie FDL1/FDL2 wprost z pliku PAC (dry-run + potwierdzenie),
  chipset z nazwy produktu PAC. Odczyt i flash partycji dalej przez spd_dump.
- **Samsung Odin/LOKE** (pyusb, 04E8:685D), tylko odczyt: opcjonalne DVIF (model, wersja, region), handshake
  ODIN → LOKE, sesja (wersja protokołu), typ urządzenia, pobranie PIT w częściach po 500 B z analizą, zamknięcie
  sesji. Flashowanie dalej przez heimdall/odin4 (natywny flash celowo nie został dodany).
- **Qualcomm DIAG/QCDM** (pyserial, ttyUSB): HDLC + CRC-16/X.25, pomijanie ramek asynchronicznych, wersja, build ID,
  ESN, status (tryb RF, SID/NID), odczyt elementów NV wyłącznie do odczytu (IMEI/MEID zawsze pomijane), kopia NV,
  porównanie dwóch kopii i eksport do CSV.

## Dostawcy firmware
- **Samsung FUS** (`firmware/providers/samsung_fus.py`, wymaga `cryptography`): nonce i podpis autoryzacji,
  sprawdzanie najnowszej wersji (BinaryInform), inicjalizacja i pobieranie z wznawianiem (`.part` + Range),
  deszyfrowanie `.enc4` (klucz z LOGIC_CHECK) i `.enc2` (klucz z regionu/modelu/wersji) z kontrolą paddingu.
  Akcje `fw.download` (model SM-… → FUS) i `fw.decrypt`. Testy wyłącznie na symulowanym serwerze —
  **nietestowane na prawdziwym serwerze Samsunga**; dla części modeli serwer wymaga IMEI/numeru seryjnego
  własnego urządzenia.
- **Linki Xiaomi i Motorola** (`firmware/providers/vendor_links.py`, akcja `fw.link`): rozpoznawanie offline
  oficjalnych linków (model/kod urządzenia, wersja, region, typ paczki). Pobieranie tylko z oficjalnych hostów —
  linki z mirrorów są odrzucane.

## Mapa funkcji
Pełna tabela „punkt katalogu → akcja → moduł → status” jest w **[docs/MAPA_FUNKCJI.md](docs/MAPA_FUNKCJI.md)**
(generowana przez `scripts/gen_feature_map.py`). Podsumowanie 260 punktów:

| Status | Punktów |
|---|---|
| pełna (czysty Python, testy syntetyczne) | 98 |
| wymaga urządzenia (ADB/Fastboot), nietestowana na telefonie | 104 |
| przez narzędzie zewnętrzne, nietestowana na telefonie | 27 |
| natywna, testy na symulatorze, nietestowana na sprzęcie | 22 |
| wymaga sprzętu, nietestowana | 8 |
| pominięta na życzenie użytkownika (licencje) | 1 |

## Licencja
MIT
