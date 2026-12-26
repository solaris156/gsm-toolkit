# Mapa funkcji: katalog → akcja → moduł → status

Wygenerowano skryptem `scripts/gen_feature_map.py`. Nic nie było testowane na fizycznym telefonie.

## Podsumowanie statusów punktów katalogu

- **wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie**: 104
- **pełna**: 98
- **przez narzędzie zewnętrzne – nietestowana na telefonie**: 27
- **natywna, testy na symulatorze, nietestowana na sprzęcie**: 22
- **wymaga sprzętu – nietestowana**: 8
- **pominięta na życzenie użytkownika**: 1

## Identyfikacja i diagnostyka

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Automatyczne wykrywanie podłączonego telefonu. | Wykryj podłączone urządzenia | `protocols.modes, protocols.usb_detect` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt producenta urządzenia. | Pełna identyfikacja (ADB) | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt modelu urządzenia. | Pełna identyfikacja (ADB) | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt numeru seryjnego. | Pełna identyfikacja (ADB) | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt numeru IMEI. | Pełna identyfikacja (ADB); Odczyt IMEI (tylko odczyt) | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt wersji Androida. | Pełna identyfikacja (ADB) | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt wersji firmware. | Pełna identyfikacja (ADB); Właściwości systemu (getprop) | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt wersji bootloadera. | Pełna identyfikacja (ADB) | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o procesorze. | Procesor i architektura | `android.device_info, platforms` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt architektury procesora. | Procesor i architektura | `android.device_info, platforms` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o pamięci RAM. | RAM i pamięć wewnętrzna | `android.device_info, storage.memory` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o pamięci wewnętrznej. | RAM i pamięć wewnętrzna | `android.device_info, storage.memory` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o baterii. | Bateria | `android.device_info.parse_battery` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt temperatury baterii. | Bateria | `android.device_info.parse_battery` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt stanu ładowania. | Bateria | `android.device_info.parse_battery` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o ekranie. | Ekran | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt rozdzielczości ekranu. | Ekran | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o sieci komórkowej. | Sieć komórkowa, SIM, operator, modem | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o karcie SIM. | Sieć komórkowa, SIM, operator, modem | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o operatorze. | Sieć komórkowa, SIM, operator, modem | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o wersji modemu. | Sieć komórkowa, SIM, operator, modem | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o zabezpieczeniach Androida. | Zabezpieczenia, poprawki, bootloader, root | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt poziomu poprawek bezpieczeństwa. | Zabezpieczenia, poprawki, bootloader, root | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o bootloaderze. | Pełna identyfikacja (ADB); Zabezpieczenia, poprawki, bootloader, root | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o Root. | Zabezpieczenia, poprawki, bootloader, root | `android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o partycjach. | Partycje i systemy plików | `storage.partitions, android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o systemie plików. | Partycje i systemy plików | `storage.partitions, android.device_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt logów systemowych. | Logi systemowe (logcat) | `protocols.adb.logcat` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka połączenia USB. | Diagnostyka połączenia USB | `protocols.usb_detect, protocols.serial_ports` | pełna |
| Diagnostyka sterowników. | Diagnostyka sterowników | `drivers.linux` | pełna |
| Diagnostyka komunikacji ADB. | Diagnostyka komunikacji ADB | `android.device_info.adb_diagnostics` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka Fastboot. | Diagnostyka Fastboot | `protocols.fastboot.diagnose` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Rozpoznawanie trybu pracy urządzenia. | Rozpoznaj tryb pracy urządzenia | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Wykrywanie błędów komunikacji. | Wykryj podłączone urządzenia; Diagnostyka komunikacji ADB | `protocols.modes, protocols.usb_detect` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |

## Obsługa trybów i protokołów

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Obsługa ADB. | ADB — stan i urządzenia | `protocols.adb` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Obsługa Fastboot. | Fastboot — urządzenia i zmienne | `protocols.fastboot` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Obsługa Fastbootd. | Fastbootd (userspace) | `protocols.fastboot` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Obsługa MTP. | MTP — wykrywanie i montowanie | `protocols.mtp (jmtpfs/mtp-detect)` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Obsługa PTP. | PTP — lista / pobieranie zdjęć | `protocols.mtp (gphoto2)` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Obsługa Recovery. | Recovery — wykryj urządzenie | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Obsługa Sideload. | Sideload pakietu ZIP | `protocols.adb.sideload` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Obsługa Download Mode. | Samsung Download Mode | `protocols.native.odin, protocols.heimdall` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa Qualcomm EDL. | Qualcomm EDL / Firehose | `protocols.native.qualcomm_edl` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa Qualcomm Firehose. | Qualcomm EDL / Firehose | `protocols.native.qualcomm_edl` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa MediaTek BROM. | MediaTek BROM / Preloader | `protocols.native.mtk_brom` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa MediaTek Preloader. | MediaTek BROM / Preloader | `protocols.native.mtk_brom` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa MediaTek Meta Mode. | MediaTek Meta Mode | `protocols.mtk.enter_meta_mode (pyserial)` | wymaga sprzętu – nietestowana |
| Obsługa Unisoc Download Mode. | Unisoc Download Mode | `protocols.native.unisoc_bsl` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa DIAG. | Qualcomm DIAG | `protocols.diag (HDLC/pyserial)` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa trybów serwisowych producentów. | Tryby serwisowe producentów | `protocols.modes.KEY_COMBOS` | pełna |
| Automatyczne przełączanie obsługiwanych trybów. | Automatyczne przełączanie trybu | `protocols.modes.switch_mode` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Restart urządzenia do System Mode. | Restart → System | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Restart urządzenia do Recovery. | Restart → Recovery | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Restart urządzenia do Bootloader. | Restart → Bootloader | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Restart urządzenia do Fastboot. | Restart → Fastboot(d) | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Restart urządzenia do Download Mode. | Restart → Download Mode | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Restart urządzenia do EDL w zgodnych przypadkach. | Restart → EDL (zgodne urządzenia) | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Restart urządzenia do Sideload. | Restart → Sideload | `protocols.modes` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Wyjście z trybów serwisowych. | Wyjście z trybu serwisowego | `protocols.modes.exit_service_mode` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |

## ADB i zarządzanie Androidem

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Instalowanie aplikacji APK. | Instaluj APK / wiele APK / XAPK (USB) | `android.apps.AppManager.install/install_xapk` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Instalowanie wielu plików APK. | Instaluj APK / wiele APK / XAPK (USB) | `android.apps.AppManager.install/install_xapk` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Instalowanie aplikacji XAPK. | Instaluj APK / wiele APK / XAPK (USB) | `android.apps.AppManager.install/install_xapk` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odinstalowywanie aplikacji. | Odinstaluj aplikację | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Włączanie aplikacji. | Włącz aplikację | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Wyłączanie aplikacji. | Wyłącz aplikację | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt listy aplikacji. | Lista / filtrowanie / wyszukiwanie aplikacji | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Filtrowanie aplikacji. | Lista / filtrowanie / wyszukiwanie aplikacji | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Wyszukiwanie aplikacji. | Lista / filtrowanie / wyszukiwanie aplikacji | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji o pakietach. | Informacje o pakiecie | `android.apps.parse_dumpsys_package` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Czyszczenie danych aplikacji. | Wyczyść dane aplikacji | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Czyszczenie pamięci podręcznej. | Wyczyść pamięć podręczną | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Zarządzanie uprawnieniami aplikacji. | Uprawnienia aplikacji | `android.apps.grant/revoke` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Zarządzanie aplikacjami systemowymi. | Aplikacje systemowe | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Zarządzanie aplikacjami użytkownika. | Lista / filtrowanie / wyszukiwanie aplikacji; Odinstaluj aplikację | `android.apps` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Instalowanie aplikacji przez USB. | Instaluj APK / wiele APK / XAPK (USB) | `android.apps.AppManager.install/install_xapk` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Zarządzanie wieloma urządzeniami jednocześnie. | Wiele urządzeń: polecenie na wszystkich; Wiele urządzeń: instalacja APK | `protocols.adb` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Wykonywanie poleceń ADB. | Wykonaj polecenie ADB | `protocols.adb` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt logcat. | Logcat | `protocols.adb.logcat` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Odczyt informacji systemowych. | Informacje systemowe | `android.system.system_info` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Otwieranie ustawień systemowych. | Otwórz ustawienia systemowe | `android.system.open_settings` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Otwieranie ustawień sieciowych. | Otwórz ustawienia systemowe; Otwórz ustawienia sieciowe | `android.system.open_settings` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Zmiana języka systemowego. | Zmień język systemu | `android.system.set_locale` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Zarządzanie aktualizacjami OTA. | Aktualizacje OTA (stan / automatyczne) | `android.system.ota_status/set_ota_auto` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Włączanie debugowania USB. | Włączanie debugowania USB | `android.system.enable_usb_debugging` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Wykonywanie kopii obsługiwanych danych aplikacji. | Kopia danych aplikacji (APK + dostępne dane) | `android.apps.pull_apk/backup_app_data` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |

## Firmware i flashowanie

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Odczyt informacji o firmware. | Informacje o firmware | `firmware.detect` | pełna |
| Pobieranie firmware. | Pobieranie firmware; Rozpoznawanie oficjalnych linków (Xiaomi, Motorola); Deszyfrowanie Samsung .enc2/.enc4 | `firmware.providers.samsung_fus, firmware.providers.http_download` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Wyszukiwanie firmware według modelu. | Wyszukiwanie firmware | `firmware.providers` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Wyszukiwanie firmware według regionu. | Wyszukiwanie firmware | `firmware.providers` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Wyszukiwanie firmware według wersji. | Wyszukiwanie firmware | `firmware.providers` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Rozpoznawanie plików firmware. | Rozpoznawanie plików firmware | `firmware.detect.identify` | pełna |
| Rozpakowywanie archiwów firmware. | Rozpakowywanie archiwów | `firmware.detect.extract_archive` | pełna |
| Weryfikacja sum kontrolnych MD5. | Weryfikacja MD5 | `firmware.checksums` | pełna |
| Weryfikacja sum kontrolnych SHA-256. | Weryfikacja SHA-256 | `firmware.checksums` | pełna |
| Flashowanie firmware. | Flashowanie firmware (kreator) | `firmware.flasher` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Flashowanie całego pakietu firmware. | Flashowanie firmware (kreator) | `firmware.flasher` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Flashowanie wybranych komponentów. | Flashowanie firmware (kreator) | `firmware.flasher` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Flashowanie przez Fastboot. | Flashowanie przez Fastboot | `firmware.flasher (fastboot)` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Flashowanie przez Download Mode. | Flashowanie przez Download Mode (Odin) | `firmware.flasher → protocols.heimdall (odin4/heimdall)` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Flashowanie przez EDL. | Flashowanie przez EDL | `firmware.flasher → protocols.edl` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Flashowanie przez BROM. | Flashowanie przez BROM (MTK) | `firmware.flasher → protocols.mtk` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Flashowanie przez Preloader. | Flashowanie przez Preloader (MTK) | `firmware.flasher → protocols.mtk` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Flashowanie przez Sideload. | Flashowanie przez Sideload | `firmware.flasher (adb sideload)` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Obsługa plików Scatter. | Plik Scatter | `firmware.scatter` | pełna |
| Obsługa plików XML. | Plik XML (rawprogram/patch/flashfile) | `firmware.rawprogram, firmware.vendor_formats` | pełna |
| Obsługa plików PAC. | Plik PAC | `firmware.pac` | pełna |
| Obsługa plików KDZ. | Plik KDZ/DZ | `firmware.kdz` | pełna |
| Obsługa plików TAR.MD5. | Plik TAR.MD5 | `firmware.tar_md5` | pełna |
| Obsługa plików LZ4. | Plik LZ4 | `firmware.lz4util` | pełna |
| Obsługa plików IMG. | Plik IMG (sparse/raw) | `firmware.sparse, storage.images` | pełna |
| Obsługa plików ZIP. | Plik ZIP | `firmware.detect.inspect_zip` | pełna |
| Obsługa plików OFP. | Plik OFP (Oppo/Realme) | `firmware.ofp` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Obsługa plików payload.bin. | Plik payload.bin | `firmware.payload` | pełna |
| Automatyczne rozpoznawanie wersji firmware. | Rozpoznanie wersji firmware | `firmware.detect.detect_version` | pełna |
| Weryfikacja zgodności firmware z modelem. | Zgodność firmware z modelem | `firmware.detect.check_compatibility` | pełna |
| Tworzenie raportu z flashowania. | Raport z flashowania (symulacja dry-run) | `firmware.flasher.Flasher.report, core.reports` | pełna |
| Wykrywanie błędów podczas flashowania. | Wykrywanie błędów flashowania | `firmware.flasher.detect_errors` | pełna |
| Naprawa przerwanego procesu aktualizacji. | Naprawa przerwanej aktualizacji (A/B) | `firmware.flasher.repair_interrupted_update` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |

## Pamięć i partycje

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Odczyt tablicy GPT. | Odczyt tablicy GPT | `storage.gpt, storage.partitions.read_gpt_adb` | pełna |
| Analiza struktury partycji. | Analiza struktury partycji | `storage.gpt.analyze` | pełna |
| Wyświetlanie nazw partycji. | Nazwy, rozmiary i adresy partycji | `storage.gpt, storage.partitions.list_partitions_adb` | pełna |
| Wyświetlanie rozmiarów partycji. | Nazwy, rozmiary i adresy partycji | `storage.gpt, storage.partitions.list_partitions_adb` | pełna |
| Wyświetlanie adresów partycji. | Nazwy, rozmiary i adresy partycji | `storage.gpt, storage.partitions.list_partitions_adb` | pełna |
| Odczyt obrazów partycji. | Odczyt obrazów partycji | `storage.partitions.backup_partitions` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Zapis obrazów partycji. | Zapis obrazu partycji | `storage.partitions, protocols.*` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Tworzenie kopii zapasowych partycji. | Odczyt obrazów partycji | `storage.partitions.backup_partitions` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Przywracanie partycji. | Przywracanie partycji z kopii | `storage.partitions.restore_partitions` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Porównywanie obrazów partycji. | Porównywanie obrazów | `storage.images.compare` | pełna |
| Weryfikacja integralności obrazów. | Weryfikacja integralności obrazu | `storage.images.verify_integrity` | pełna |
| Zarządzanie obrazami RAW. | Obrazy RAW (przycinanie, podział, regiony) | `storage.images` | pełna |
| Obsługa pamięci eMMC. | Pamięć eMMC / UFS (identyfikacja, zużycie) | `storage.memory.memory_info_adb` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Obsługa pamięci UFS. | Pamięć eMMC / UFS (identyfikacja, zużycie) | `storage.memory.memory_info_adb` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Obsługa pamięci NAND. | Pamięć NAND (MTK) | `storage.memory.nand_info_mtk (mtkclient)` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Obsługa pamięci NOR. | Pamięć NOR / SPI Flash (programator) | `storage.memory (flashrom)` | wymaga sprzętu – nietestowana |
| Obsługa pamięci SPI Flash. | Pamięć NOR / SPI Flash (programator) | `storage.memory (flashrom)` | wymaga sprzętu – nietestowana |
| Obsługa pamięci EEPROM. | Pamięć EEPROM (CH341A / I²C) | `storage.memory (ch341eeprom/i2c-tools)` | wymaga sprzętu – nietestowana |
| Obsługa systemów EXT4. | EXT4 — przeglądanie | `storage.ext4 (czysty Python)` | pełna |
| Przeglądanie systemu plików. | EXT4 — przeglądanie | `storage.ext4 (czysty Python)` | pełna |
| Eksportowanie plików z partycji. | Eksport plików z partycji EXT4 | `storage.ext4.Ext4Image.export` | pełna |
| Importowanie plików do partycji w obsługiwanych warunkach. | Import pliku do obrazu EXT4 | `storage.ext4.import_file (debugfs)` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Analiza uszkodzeń partycji. | Analiza uszkodzeń partycji | `storage.images.damage_analysis` | pełna |
| Weryfikacja struktury pamięci. | Weryfikacja struktury pamięci | `storage.memory.verify_structure` | pełna |
| Tworzenie pełnych obrazów pamięci. | Pełny obraz pamięci | `protocols.edl.read_full_flash, protocols.mtk.read_full, storage.memory` | przez narzędzie zewnętrzne – nietestowana na telefonie |

## Kopie zapasowe i przywracanie

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Tworzenie kopii firmware. | Kopia firmware (partycje systemowe) | `storage.partitions.backup_partitions` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Przywracanie firmware. | Przywracanie firmware z kopii | `storage.partitions.restore_partitions` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Tworzenie kopii partycji. | Kopia wybranych partycji | `storage.partitions.backup_partitions` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Przywracanie partycji. | Przywracanie partycji | `storage.partitions.restore_partitions` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Tworzenie kopii konfiguracji urządzenia. | Kopia konfiguracji urządzenia | `android.system.backup_config` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Przywracanie konfiguracji urządzenia. | Przywracanie konfiguracji | `android.system.restore_config` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Tworzenie kopii dostępnych danych użytkownika. | Kopia danych użytkownika (/sdcard) | `android.system.backup_user_data` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Eksportowanie logów serwisowych. | Eksport logów serwisowych | `android.system.export_service_logs` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Importowanie kopii zapasowych. | Import kopii zapasowej | `storage.partitions.import_backup` | pełna |
| Weryfikacja kopii zapasowych. | Weryfikacja kopii | `storage.partitions.verify_backup` | pełna |
| Porównywanie kopii zapasowych. | Porównanie kopii | `storage.partitions.compare_backups` | pełna |
| Archiwizacja danych serwisowych. | Archiwizacja danych serwisowych | `storage.partitions.archive_service_data` | pełna |

## Qualcomm

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Rozpoznawanie chipsetów Qualcomm. | Rozpoznawanie chipsetu Qualcomm | `platforms.qualcomm` | pełna |
| Diagnostyka połączenia EDL. | Diagnostyka połączenia EDL | `protocols.modes, protocols.usb_detect` | pełna |
| Obsługa protokołu Sahara. | Protokół Sahara (HELLO / info) | `protocols.native.sahara` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa Firehose. | Firehose — informacje o pamięci; Podgląd pamięci (Firehose peek, tylko odczyt); Kasowanie partycji (Firehose erase) | `protocols.native.firehose` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Odczyt informacji o pamięci. | Firehose — informacje o pamięci | `protocols.native.firehose` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa plików programmer. | Plik programmer — analiza | `protocols.edl.validate_programmer` | pełna |
| Odczyt partycji. | Odczyt partycji (EDL) | `protocols.native.firehose.read_partition` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Zapis partycji. | Zapis partycji (EDL) | `protocols.native.firehose.write_partition` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Tworzenie kopii QCN. | Kopia QCN (NV przez DIAG) | `protocols.diag.qcn_backup` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Przywracanie kopii QCN. | Przywracanie QCN (to samo urządzenie) | `protocols.diag.qcn_restore` | wymaga sprzętu – nietestowana |
| Analiza danych NV. | Analiza / porównanie / eksport danych NV | `protocols.diag.analyze_nv_backup` | pełna |
| Odczyt informacji DIAG. | Odczyt informacji DIAG | `protocols.diag.DiagPort` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Analiza danych modemu. | Analiza danych modemu | `service.diagnostics.diagnose_modem` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Weryfikacja zgodności loadera. | Zgodność loadera z urządzeniem | `protocols.edl.validate_programmer` | pełna |
| Diagnostyka błędów EDL. | Diagnostyka błędów EDL | `protocols.edl.diagnose_edl_errors` | pełna |

## MediaTek

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Rozpoznawanie chipsetów MediaTek. | Rozpoznawanie chipsetu MediaTek | `platforms.mediatek` | pełna |
| Obsługa BROM. | BROM / Preloader — wykrywanie i target config | `protocols.native.mtk_brom` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa Preloader. | BROM / Preloader — wykrywanie i target config | `protocols.native.mtk_brom` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa Meta Mode. | Meta Mode / Factory Mode | `protocols.mtk.enter_meta_mode` | wymaga sprzętu – nietestowana |
| Analiza plików Scatter. | Analiza pliku Scatter | `firmware.scatter` | pełna |
| Odczyt informacji o pamięci. | Informacje o pamięci (mtkclient) | `protocols.mtk.target_config` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Odczyt informacji o partycjach. | Informacje o partycjach | `protocols.mtk.printgpt, firmware.scatter` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Flashowanie firmware. | Flashowanie firmware (scatter/obraz) | `firmware.flasher → protocols.mtk` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Tworzenie kopii NVRAM. | Kopia NVRAM | `protocols.mtk.backup_nv` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Przywracanie kopii NVRAM. | Przywracanie NVRAM (to samo urządzenie) | `protocols.mtk.restore_nv` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Tworzenie kopii NVDATA. | Kopia NVDATA | `protocols.mtk.backup_nv` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Przywracanie kopii NVDATA. | Przywracanie NVDATA (to samo urządzenie) | `protocols.mtk.restore_nv` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Analiza danych RPMB. | Analiza danych RPMB | `protocols.mtk.analyze_rpmb` | pełna |
| Diagnostyka komunikacji MTK. | Diagnostyka komunikacji MTK | `protocols.mtk.parse_mtk_output, protocols.usb_detect` | pełna |
| Weryfikacja zgodności plików firmware. | Zgodność plików firmware | `firmware.scatter.validate_scatter` | pełna |

## Unisoc

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Rozpoznawanie chipsetów Unisoc. | Rozpoznawanie chipsetu Unisoc | `platforms.unisoc` | pełna |
| Obsługa trybu Download. | Tryb Download — wykrywanie | `protocols.modes, protocols.unisoc` | pełna |
| Odczyt informacji o urządzeniu. | BootROM / FDL — informacje o urządzeniu (natywnie) | `protocols.native.unisoc_bsl` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Odczyt informacji o pamięci. | Informacje o pamięci i partycjach (spd_dump) | `protocols.unisoc.device_info` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Obsługa plików PAC. | Plik PAC — analiza / ekstrakcja | `firmware.pac` | pełna |
| Flashowanie firmware. | Flashowanie firmware (PAC) | `firmware.flasher → protocols.unisoc` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Odczyt partycji. | Odczyt partycji | `protocols.unisoc.read_partition` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Tworzenie kopii partycji. | Kopia partycji (z manifestem) | `storage.partitions.backup_partitions (unisoc)` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Diagnostyka połączenia. | Diagnostyka połączenia | `protocols.usb_detect` | pełna |
| Analiza błędów flashowania. | Analiza błędów flashowania | `protocols.unisoc.analyze_flash_log` | pełna |

## Samsung i pozostałe platformy

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Odczyt informacji CSC. | Odczyt informacji CSC | `platforms.samsung.read_csc` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Zmiana CSC w obsługiwanych urządzeniach. | Zmiana CSC (oficjalny HOME_CSC/CSC) | `platforms.samsung.change_csc (odin4)` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Obsługa plików PIT. | Plik PIT (odczyt / z urządzenia) | `platforms.samsung.parse_pit, protocols.native.odin (dump PIT), protocols.heimdall` | pełna |
| Analiza tablicy partycji Samsung. | Analiza tablicy partycji Samsung | `platforms.samsung.analyze_pit` | pełna |
| Obsługa firmware Odin. | Firmware Odin (TAR.MD5) | `firmware.tar_md5, protocols.heimdall` | pełna |
| Obsługa Exynos. | Exynos | `platforms.samsung.soc_family` | pełna |
| Obsługa Qualcomm w urządzeniach Samsung. | Qualcomm w Samsungach | `platforms.samsung.soc_family` | pełna |
| Obsługa MediaTek w urządzeniach Samsung. | MediaTek w Samsungach | `platforms.samsung.soc_family` | pełna |
| Diagnostyka Download Mode. | Diagnostyka Download Mode | `protocols.native.odin, platforms.samsung` | natywna, testy na symulatorze, nietestowana na sprzęcie |
| Obsługa firmware Huawei. | Firmware Huawei | `platforms.vendors, firmware.vendor_formats (UPDATE.APP)` | pełna |
| Obsługa firmware Motorola. | Firmware Motorola | `platforms.vendors, firmware.vendor_formats (flashfile.xml)` | pełna |
| Obsługa firmware Xiaomi. | Firmware Xiaomi | `platforms.vendors, firmware.vendor_formats, firmware.flasher.plan_from_xiaomi` | pełna |
| Obsługa firmware Oppo. | Firmware Oppo | `platforms.vendors, firmware.ofp (oppo_decrypt), firmware.payload` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Obsługa firmware Vivo. | Firmware Vivo | `platforms.vendors, firmware.payload, firmware.rawprogram, firmware.scatter` | pełna |
| Obsługa firmware Realme. | Firmware Realme | `platforms.vendors, firmware.ofp (oppo_decrypt), firmware.payload` | przez narzędzie zewnętrzne – nietestowana na telefonie |
| Obsługa firmware Tecno. | Firmware Tecno | `platforms.vendors, firmware.scatter, firmware.pac` | pełna |
| Obsługa firmware Infinix. | Firmware Infinix | `platforms.vendors, firmware.scatter, firmware.pac` | pełna |
| Obsługa firmware Nokia. | Firmware Nokia | `platforms.vendors, firmware.vendor_formats (NB0), firmware.payload` | pełna |
| Obsługa firmware LG. | Firmware LG | `platforms.vendors, firmware.kdz` | pełna |

## Narzędzia serwisowe i naprawcze

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Diagnostyka bootloopów. | Diagnostyka bootloopów | `service.diagnostics.diagnose_bootloop` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka Soft Brick. | Diagnostyka Soft Brick | `service.diagnostics.diagnose_soft_brick` | pełna |
| Analiza błędów uruchamiania. | Analiza błędów uruchamiania | `service.diagnostics.diagnose_boot_errors` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Naprawa uszkodzonych plików systemowych w uprawnionych przypadkach. | Naprawa plików systemowych (oficjalny firmware) | `service.diagnostics.repair_system_files` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Przywracanie oficjalnego firmware. | Przywracanie oficjalnego firmware | `service.diagnostics.restore_official_firmware → firmware.flasher` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka problemów z aktualizacją. | Diagnostyka problemów z aktualizacją | `service.diagnostics.diagnose_update` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka problemów z USB. | Diagnostyka problemów z USB | `service.diagnostics.diagnose_usb` | pełna |
| Diagnostyka problemów z ładowaniem. | Diagnostyka ładowania | `service.diagnostics.diagnose_charging` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka problemów z baterią. | Diagnostyka baterii | `service.diagnostics.diagnose_battery` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka problemów z pamięcią. | Diagnostyka pamięci | `service.diagnostics.diagnose_memory` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka problemów z modemem. | Diagnostyka modemu | `service.diagnostics.diagnose_modem` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka problemów z siecią. | Diagnostyka sieci | `service.diagnostics.diagnose_network` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Diagnostyka problemów z systemem. | Diagnostyka systemu | `service.diagnostics.diagnose_system` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |
| Analiza logów awarii. | Analiza logów awarii | `service.diagnostics.analyze_crash_log` | pełna |
| Generowanie raportów diagnostycznych. | Raport diagnostyczny (wszystkie obszary) | `service.diagnostics.diagnostic_report` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |

## Sterowniki i środowisko

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Instalacja sterowników USB. | Instalacja sterowników USB (udev/grupy) | `drivers.linux, drivers.windows` | pełna |
| Aktualizacja sterowników USB. | Aktualizacja sterowników USB (reguły) | `drivers.linux` | pełna |
| Weryfikacja sterowników. | Weryfikacja sterowników | `drivers.linux.verify_drivers` | pełna |
| Wykrywanie konfliktów sterowników. | Wykrywanie konfliktów (ModemManager, moduły) | `drivers.linux.detect_conflicts` | pełna |
| Zarządzanie sterownikami ADB. | Sterowniki ADB | `drivers.linux.driver_management_info, drivers.windows` | pełna |
| Zarządzanie sterownikami Fastboot. | Sterowniki Fastboot | `drivers.linux.driver_management_info, drivers.windows` | pełna |
| Zarządzanie sterownikami Qualcomm. | Sterowniki Qualcomm | `drivers.linux.driver_management_info, drivers.windows` | pełna |
| Zarządzanie sterownikami MediaTek. | Sterowniki MediaTek | `drivers.linux.driver_management_info, drivers.windows` | pełna |
| Zarządzanie sterownikami Unisoc. | Sterowniki Unisoc | `drivers.linux.driver_management_info, drivers.windows` | pełna |
| Instalacja wymaganych bibliotek systemowych. | Instalacja wymaganych bibliotek systemowych | `drivers.linux.install_system_packages` | pełna |
| Diagnostyka portów COM. | Diagnostyka portów COM / ttyUSB / ttyACM | `protocols.serial_ports` | wymaga sprzętu – nietestowana |
| Diagnostyka portów USB. | Diagnostyka portów USB | `protocols.usb_detect` | wymaga sprzętu – nietestowana |
| Zarządzanie konfiguracją połączeń. | Konfiguracja połączeń (ADB TCP / szeregowe) | `drivers.connections` | wymaga urządzenia (ADB/Fastboot) – nietestowana na telefonie |

## System programu i administracja

| Punkt katalogu | Akcja (GUI) | Moduł | Status |
|---|---|---|---|
| Historia podłączonych urządzeń. | Historia podłączonych urządzeń | `core.database` | pełna |
| Historia wykonanych operacji. | Historia wykonanych operacji | `core.database` | pełna |
| Rejestrowanie logów. | Logi programu | `core.logging_setup` | pełna |
| Eksportowanie raportów. | Eksport raportów (historia) | `core.reports` | pełna |
| Automatyczne aktualizacje programu. | Sprawdzanie aktualizacji programu | `core.updater.check_for_update` | pełna |
| Aktualizowanie baz modeli. | Aktualizacja bazy modeli | `core.updater.update_model_db` | pełna |
| Aktualizowanie baz firmware. | Aktualizacja bazy firmware | `core.updater.update_firmware_db` | pełna |
| Zarządzanie licencjami. | — | — | pominięta na życzenie użytkownika: Pominięte na życzenie użytkownika („Bez zarządzania licencjami”). |
| Zarządzanie kontami użytkowników. | Konta użytkowników | `core.users` | pełna |
| Zarządzanie profilami serwisowymi. | Profile serwisowe | `core.profiles` | pełna |
| System wtyczek. | System wtyczek | `core.plugins` | pełna |
| Automatyczne wykrywanie dostępnych modułów. | Wykrywanie dostępnych modułów i narzędzi | `core.plugins.discover_modules, core.tools` | pełna |
| Konfiguracja interfejsu. | Konfiguracja interfejsu | `core.config, gui.theme` | pełna |
| Wielojęzyczny interfejs. | Język interfejsu | `core.i18n` | pełna |
| System powiadomień. | Powiadomienia (test) | `core.notifications` | pełna |
| Diagnostyka błędów programu. | Diagnostyka błędów programu | `core.logging_setup (excepthook, crash_last.txt)` | pełna |
| Automatyczne zapisywanie logów. | Automatyczne zapisywanie logów | `core.logging_setup` | pełna |
| Eksportowanie pełnego raportu naprawy. | Pełny raport naprawy | `core.reports.full_repair_report` | pełna |
