import json

import pytest

from gsm_toolkit.core.safety import ForbiddenOperation
from gsm_toolkit.protocols.diag import DiagPort, compare_nv_backups, export_nv_csv, qcn_backup
from sim_diag import DiagSim


def test_diag_info_with_async_frames():
    info = DiagPort(DiagSim()).info()
    assert info["wersja"]["model"] == "SIMMODEM" and info["build_id"] == "MPSS.SIM.1.0"
    assert info["esn"] == "0x80abcdef" and info["status"]["rf_mode"] == 3 and info["status"]["sid"] == 4145


def test_nv_read_and_forbidden_items():
    dp = DiagPort(DiagSim())
    r = dp.nv_read(10)
    assert r["status"] == 0 and r["data"].startswith("04")
    assert dp.nv_read(12345)["status"] == 5
    with pytest.raises(ForbiddenOperation):
        dp.nv_read(550)                    # IMEI — nigdy nie czytamy ani nie zapisujemy


def test_diag_error_response():
    with pytest.raises(ValueError, match="nieprawidłowa komenda"):
        DiagPort(DiagSim()).command(b"\x55")


def test_qcn_backup_compare_export(tmp_path):
    sim = DiagSim()
    a = qcn_backup(sim, tmp_path / "a.json", "SER1", items=[0, 10, 441, 550, 6873])
    data = json.loads(a.read_text())
    assert [it["item"] for it in data["items"]] == [0, 10, 441, 6873] and 0x26 in sim.requests
    sim2 = DiagSim(nv={0: b"\x01", 10: b"\x09", 441: b"\xff\xff"})
    b = qcn_backup(sim2, tmp_path / "b.json", "SER1", items=[0, 10, 441, 999])
    cmp = compare_nv_backups(a, b)
    assert {d["NV"] for d in cmp["różne"]} == {0, 10} and cmp["tylko_A"] == [6873] and cmp["tylko_B"] == [999]
    assert cmp["to_samo_urządzenie"]
    csv = export_nv_csv(a, tmp_path / "a.csv").read_text().splitlines()
    assert csv[0] == "NV;nazwa;status;dane_hex" and len(csv) == 5


def test_diag_actions_native(tmp_path, monkeypatch):
    from gsm_toolkit.actions import get
    from gsm_toolkit.actions.base import NATIVE, RunCtx
    from gsm_toolkit.core.safety import OpContext
    from gsm_toolkit.protocols import diag
    from gsm_toolkit.protocols.native import transport
    sim = DiagSim()
    monkeypatch.setattr(transport, "SerialTransport", lambda *a, **k: sim)
    for aid in ("qc.diag", "qc.qcn_backup", "modes.diag"):
        assert get(aid).status == NATIVE
    res = get("qc.diag").func(RunCtx(OpContext(log=lambda s: None), {"port": "/dev/ttyUSB9"}, {}))
    assert res["esn"] == "0x80abcdef"
    out = tmp_path / "q.json"
    get("qc.qcn_backup").func(RunCtx(OpContext(log=lambda s: None), {"port": "/dev/ttyUSB9", "serial": "S", "out": str(out)}, {}))
    assert json.loads(out.read_text())["device_serial"] == "S"
    assert diag.DiagPort
