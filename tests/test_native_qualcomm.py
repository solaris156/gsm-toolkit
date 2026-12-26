import struct

import pytest

from gsm_toolkit.core.safety import ForbiddenOperation, OpContext
from gsm_toolkit.protocols.native.firehose import FirehoseClient, FirehoseError
from gsm_toolkit.protocols.native.qualcomm_edl import NativeEdl
from gsm_toolkit.protocols.native.sahara import SaharaClient, SaharaError
from sim_qualcomm import HWID, QualcommSim

LOADER = b"\x7fELF\x02" + b"L" * 10000


def _loader_file(tmp_path, name=None):
    f = tmp_path / (name or f"{HWID:016x}_{bytes(range(8)).hex()}_fhprg.elf")
    f.write_bytes(LOADER)
    return f


def test_sahara_identify_and_upload():
    sim = QualcommSim(LOADER)
    s = SaharaClient(sim)
    assert s.connect()["version"] == 2
    info = s.command_mode_info()
    assert info["serial"] == "0x1234abcd"
    assert info["hwid"] == f"0x{HWID:016x}" and info["msm_id"] == "0x0013f0e1"
    assert info["pk_hash"] == bytes(range(32)).hex()
    prog = []
    r = s.upload_loader(LOADER, progress=lambda d, t: prog.append(d))
    assert r["wysłano_B"] == len(LOADER) and bytes(sim.received) == LOADER and prog[-1] == len(LOADER)


def test_sahara_rejects_bad_packet():
    sim = QualcommSim(LOADER)
    sim._out[:] = struct.pack("<II", 99, 4)
    with pytest.raises(SaharaError):
        SaharaClient(sim).connect()


def test_native_edl_full_session(tmp_path):
    sim = QualcommSim(LOADER)
    edl = NativeEdl(_loader_file(tmp_path), "ufs", transport=sim)
    info = edl.info()
    assert info["zgodność_loadera"]["zgodność"]["HWID"] == "OK"
    names = [p["name"] for p in info["gpt"]["partycje"]]
    assert names == ["boot_a", "frp", "modem"]
    assert edl.storage_info()["storage_info"]["prod_name"].startswith("KLUDG")
    out = tmp_path / "boot.img"
    edl.read_partition("boot_a", out, OpContext(log=lambda s: None))
    assert out.read_bytes()[:4] == b"BOOT" and out.stat().st_size == 16 * 4096
    assert edl.peek(0x100, 4) == bytes([0x00, 0x01, 0x02, 0x03])


def test_native_edl_write_dry_run_confirm_and_frp(tmp_path):
    sim = QualcommSim(LOADER)
    edl = NativeEdl(_loader_file(tmp_path), "ufs", transport=sim)
    img = tmp_path / "new.img"
    img.write_bytes(b"NEWBOOT" * 100)
    dry = OpContext(dry_run=True, log=lambda s: None)
    assert edl.write_partition("boot_a", img, dry) == "dry-run"
    assert sim.disk[0][16 * 4096:16 * 4096 + 4] == b"BOOT"
    ok = OpContext(dry_run=False, confirmed=True, auto_backup=True, device_serial="T1", log=lambda s: None)
    assert "Zapisano" in edl.write_partition("boot_a", img, ok)
    assert sim.disk[0][16 * 4096:16 * 4096 + 7] == b"NEWBOOT"
    assert "program" in sim.commands
    with pytest.raises(ForbiddenOperation):
        edl.write_partition("frp", img, ok)
    assert "Wyczyszczono" in edl.erase_partition("modem", ok)
    assert sim.disk[0][36 * 4096:37 * 4096] == b"\0" * 4096


def test_firehose_payload_renegotiation():
    sim = QualcommSim(LOADER, nak_payload=True)
    s = SaharaClient(sim)
    s.connect()
    s.upload_loader(LOADER)
    fh = FirehoseClient(sim, "ufs")
    assert fh.configure()["max_payload"] == 65536


def test_firehose_nak(tmp_path):
    sim = QualcommSim(LOADER)
    s = SaharaClient(sim)
    s.connect()
    s.upload_loader(LOADER)
    fh = FirehoseClient(sim, "ufs")
    fh.configure()
    with pytest.raises(FirehoseError):
        fh.read_sectors(7, 0, 1)
    with pytest.raises(ValueError):
        fh.peek(0, 0)


def test_loader_mismatch(tmp_path):
    sim = QualcommSim(LOADER)
    edl = NativeEdl(_loader_file(tmp_path, "0000000000000001_0001020304050607_x.elf"), transport=sim)
    assert edl.check_loader()["ok"] is False


def _run(action_id, params, monkeypatch, sim, dry_run=False):
    from gsm_toolkit.actions import get
    from gsm_toolkit.actions.base import RunCtx
    from gsm_toolkit.protocols.native import qualcomm_edl
    monkeypatch.setattr(qualcomm_edl, "open_edl_transport", lambda: sim)
    logs = []
    op = OpContext(dry_run=dry_run, confirmed=True, auto_backup=False, log=logs.append)
    return get(action_id).func(RunCtx(op, params, {}))


def test_actions_use_native_engine(tmp_path, monkeypatch):
    from gsm_toolkit.actions import get
    from gsm_toolkit.actions.base import NATIVE
    for aid in ("qc.sahara", "qc.firehose", "qc.read", "qc.write", "qc.peek", "qc.erase"):
        assert get(aid).status == NATIVE
    loader = str(_loader_file(tmp_path))
    info = _run("qc.sahara", {"loader": loader, "memory": "ufs"}, monkeypatch, QualcommSim(LOADER))
    assert info["serial"] == "0x1234abcd" and info["zgodność_loadera"]["ok"]
    st = _run("qc.firehose", {"loader": loader}, monkeypatch, QualcommSim(LOADER))
    assert "storage_info" in st["storage"]
    pk = _run("qc.peek", {"loader": loader, "address": "0x100", "size": 8}, monkeypatch, QualcommSim(LOADER))
    assert pk["rozmiar"] == 8 and pk["hex"].startswith("00000100  00 01 02")
    comp = _run("qc.loader_compat", {"loader": loader, "query": True}, monkeypatch, QualcommSim(LOADER))
    assert comp["zgodność"]["HWID"] == "OK"
    img = tmp_path / "n.img"
    img.write_bytes(b"X" * 4096)
    assert _run("qc.write", {"loader": loader, "partition": "boot_a", "image": str(img)}, monkeypatch,
                QualcommSim(LOADER), dry_run=True) == "dry-run"
    with pytest.raises(ForbiddenOperation):
        _run("qc.erase", {"loader": loader, "partition": "frp"}, monkeypatch, QualcommSim(LOADER))


def test_native_engine_fallback_without_device(monkeypatch):
    from gsm_toolkit.actions.base import RunCtx
    from gsm_toolkit.actions.qualcomm import edl_tool
    from gsm_toolkit.core.tools import TOOLS
    from gsm_toolkit.protocols.edl import EdlTool
    from gsm_toolkit.protocols.native import qualcomm_edl
    from gsm_toolkit.protocols.native.transport import TransportError

    def boom():
        raise TransportError("brak urządzenia")
    monkeypatch.setattr(qualcomm_edl, "open_edl_transport", boom)
    c = RunCtx(OpContext(log=lambda s: None), {}, {})
    monkeypatch.setattr(TOOLS["edl"], "available", lambda: True)
    assert isinstance(edl_tool(c), EdlTool)
    monkeypatch.setattr(TOOLS["edl"], "available", lambda: False)
    with pytest.raises(RuntimeError, match="Natywny EDL"):
        edl_tool(c)
    assert isinstance(edl_tool(RunCtx(OpContext(), {"engine": "edl"}, {})), EdlTool)
