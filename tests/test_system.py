import json

import pytest

from gsm_toolkit.core import safety
from gsm_toolkit.core.safety import ForbiddenOperation, NotConfirmed, OpContext


def test_frp_and_forbidden_partitions():
    for name in ("frp", "persistent", "config"):
        with pytest.raises(ForbiddenOperation):
            safety.check_partition_write(name)
    safety.check_partition_write("boot")


def test_dry_run_guard():
    logs = []
    op = OpContext(dry_run=True, log=logs.append)
    assert op.guard("zapis boot") is False
    assert logs


def test_not_confirmed():
    op = OpContext(dry_run=False, confirmed=False, log=lambda s: None)
    with pytest.raises(NotConfirmed):
        op.guard("zapis")


def test_same_device_check():
    safety.check_same_device({"device_serial": "ABC"}, "ABC")
    with pytest.raises(Exception):
        safety.check_same_device({"device_serial": "ABC"}, "XYZ")


def test_db_history():
    from gsm_toolkit.core.database import get_db
    db = get_db()
    db.record_device("S1", "Samsung", "SM-A525F", "adb")
    db.log_operation("test", "ok", "S1", "admin", True, {"a": 1})
    assert db.devices()[0]["serial"] == "S1"
    assert db.operations()[0]["action"] == "test"


def test_users():
    from gsm_toolkit.core.users import UserManager
    um = UserManager()
    um.create("jan", "tajne123")
    assert um.verify("jan", "tajne123")
    assert not um.verify("jan", "zle")
    row = um.db.query("SELECT * FROM users WHERE username='jan'")[0] if hasattr(um, "db") else {}
    assert "tajne123" not in json.dumps(row, default=str)
    um.change_password("jan", "nowe456")
    assert um.verify("jan", "nowe456")
    assert um.ensure_default_admin() in (True, False)


def test_profiles():
    from gsm_toolkit.core.profiles import ProfileManager
    pm = ProfileManager()
    pm.save("serwis", {"dry_run": False, "theme": "light"})
    assert pm.get("serwis")["theme"] == "light"
    assert "serwis" in [p if isinstance(p, str) else p.get("name") for p in pm.list()]
    pm.delete("serwis")


def test_reports(tmp_path):
    from gsm_toolkit.core.reports import Report, full_repair_report
    r = Report("Test", "diagnostyka").add("Sekcja", {"a": 1, "b": [1, 2]})
    h = r.save("html", tmp_path / "r.html")
    j = r.save("json", tmp_path / "r.json")
    assert "<html" in h.read_text().lower()
    assert json.loads(j.read_text())
    fr = full_repair_report({"serial": "S1"}, [{"obszar": "bateria", "wynik": "ok"}], [], "notatka")
    assert "S1" in fr.to_html()


def test_report_pdf(tmp_path):
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from gsm_toolkit.core.reports import Report
    p = Report("PDF", "x").add("A", "b").save("pdf", tmp_path / "r.pdf")
    assert p.read_bytes()[:4] == b"%PDF"


def test_config_and_i18n():
    from gsm_toolkit.core import i18n
    i18n.set_language("en")
    assert i18n.tr("Uruchom") == "Run"
    assert i18n.tr("Firmware i flashowanie") == "Firmware & flashing"
    i18n.set_language("pl")
    assert i18n.tr("Uruchom") == "Uruchom"


def test_updater_version():
    from gsm_toolkit.core.updater import lookup_model, parse_version, update_firmware_db, update_model_db
    assert parse_version("v1.2.10") > parse_version("1.2.9")
    assert update_model_db() >= 5
    assert lookup_model("sm-a525f")["brand"] == "Samsung"
    assert update_firmware_db() >= 1


def test_plugins():
    from gsm_toolkit.core.plugins import PluginRegistry, discover_modules
    reg = PluginRegistry()
    infos = reg.discover()
    ex = [i for i in infos if i.name == "Przykładowa wtyczka"]
    assert ex and ex[0].loaded
    a = reg.actions[0]
    assert a.func(type("C", (), {"p": lambda self, n, d=None: "abc"})())["md5"] == "900150983cd24fb0d6963f7d28e17f72"
    assert all(m["status"] == "OK" for m in discover_modules())


def test_broken_plugin_does_not_crash(tmp_path):
    from gsm_toolkit.core.plugins import PluginRegistry
    (tmp_path / "bad.py").write_text("raise RuntimeError('x')")
    infos = PluginRegistry().discover([tmp_path])
    assert infos[0].loaded is False and "x" in infos[0].error


def test_notifications():
    from gsm_toolkit.core.notifications import bus
    got = []
    cb = got.append
    bus.subscribe(cb)
    bus.notify("T", "M", "success")
    bus.unsubscribe(cb)
    assert got[0].title == "T"


def test_udev_rules():
    from gsm_toolkit.drivers.linux import generate_udev_rules
    r = generate_udev_rules()
    for vid in ("18d1", "05c6", "0e8d", "1782", "04e8"):
        assert vid in r
    assert "plugdev" in r


def test_tools_status():
    from gsm_toolkit.core.tools import TOOLS, tool_status
    st = tool_status()
    assert len(st) == len(TOOLS)
    assert all(row["instalacja"] for row in st)
