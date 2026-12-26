import pytest

from gsm_toolkit.protocols.native.odin import OdinClient, OdinError, control_packet, parse_dvif
from sim_odin import PIT, OdinSim


def test_control_packet_and_dvif():
    p = control_packet(0x65, 2, 7)
    assert len(p) == 1024 and p[:12] == bytes.fromhex("65000000020000000700000000")[:12]
    assert parse_dvif("@#model=SM-A525F;sales=XEO;#@") == {"model": "SM-A525F", "sales": "XEO"}


def test_read_info_with_pit():
    sim = OdinSim()
    prog = []
    info = OdinClient(sim).read_info(dvif=True, progress=lambda d, t: prog.append(d))
    assert info["dvif"]["model"] == "SM-A525F" and info["protokół"] == "v2+"
    assert info["_pit_raw"] == PIT and len(info["pit"]["entries"]) == 36
    assert prog[-1] == len(PIT) and sim.requests[-1] == (0x67, 0) and sim.reboots == 0


def test_bad_handshake():
    class Bad(OdinSim):
        def on_host_write(self, data):
            self.respond(b"NOPE")
    with pytest.raises(OdinError):
        OdinClient(Bad()).handshake()


def test_session_closed_on_error():
    sim = OdinSim(pit=b"\x00" * 100)        # zły PIT -> błąd parsowania, ale sesja zamknięta
    with pytest.raises(Exception):
        OdinClient(sim).read_info()
    assert sim.requests[-1] == (0x67, 0)


def test_samsung_actions_native(tmp_path, monkeypatch):
    from gsm_toolkit.actions import get
    from gsm_toolkit.actions.base import NATIVE, RunCtx
    from gsm_toolkit.core.safety import OpContext
    from gsm_toolkit.protocols.native import odin
    monkeypatch.setattr(odin, "open_odin_transport", lambda: OdinSim())
    assert get("sam.dl_diag").status == NATIVE and get("modes.download").status == NATIVE
    res = get("sam.dl_diag").func(RunCtx(OpContext(log=lambda s: None), {"query": True}, {}))
    assert res["odin"]["protokół"] == "v2+" and "_pit_raw" not in res["odin"]
    monkeypatch.setattr(odin, "open_odin_transport", lambda: OdinSim())
    res = get("sam.pit").func(RunCtx(OpContext(log=lambda s: None), {"outdir": str(tmp_path)}, {}))
    assert (tmp_path / "device.pit").read_bytes() == PIT
