import pytest

from gsm_toolkit.protocols.native.mtk_brom import MtkBrom, MtkBromError, decode_target_config
from sim_mtk import MtkSim


def test_brom_info_full():
    info = MtkBrom(MtkSim()).info()
    assert info["hw_code"] == "0x0766" and info["chipset"].startswith("MT6765")
    assert info["tryb"] == "BROM" and info["hw_subcode"] == "0x8a00" and info["wersja_brom"] == "0x05"
    tc = info["target_config"]
    assert tc["SBC (Secure Boot)"] and not tc["SLA (autoryzacja)"] and tc["DAA (autoryzacja DA)"]
    assert info["me_id"] == bytes(range(16)).hex() and info["soc_id"] == bytes(range(32)).hex()


def test_preloader_mode_and_unknown_chip():
    info = MtkBrom(MtkSim(hw_code=0x1234, preloader=True, target_config=0)).info()
    assert info["tryb"] == "Preloader" and info["wersja_preloadera"] == 2
    assert "nieznany" in info["chipset"]
    assert not any(v for k, v in info["target_config"].items() if k != "raw")


def test_handshake_failure():
    class Dead(MtkSim):
        def _byte(self, b):
            pass
    with pytest.raises(MtkBromError):
        MtkBrom(Dead()).handshake(tries=5)


def test_bad_echo():
    sim = MtkSim(noise=b"")
    brom = MtkBrom(sim)
    brom.handshake()
    sim.respond(b"\x00")          # śmieciowy bajt przed echem
    with pytest.raises(MtkBromError):
        brom.hw_code()


def test_decode_target_config():
    d = decode_target_config(0x07)
    assert d["SBC (Secure Boot)"] and d["SLA (autoryzacja)"] and d["DAA (autoryzacja DA)"] and d["SW JTAG"]


def test_mtk_actions_native(monkeypatch):
    from gsm_toolkit.actions import get
    from gsm_toolkit.actions.base import NATIVE, RunCtx
    from gsm_toolkit.core.safety import OpContext
    from gsm_toolkit.protocols.native import mtk_brom
    monkeypatch.setattr(mtk_brom, "open_mtk_transport", lambda port=None: MtkSim())
    assert get("mtk.brom").status == NATIVE
    res = get("mtk.brom").func(RunCtx(OpContext(log=lambda s: None), {"query": True}, {}))
    assert res["brom"]["chipset"].startswith("MT6765")
    monkeypatch.setattr(mtk_brom, "open_mtk_transport", lambda port=None: MtkSim(hw_code=0x0788))
    res = get("mtk.chipset").func(RunCtx(OpContext(log=lambda s: None), {}, {}))
    assert res["chipset"].startswith("MT6771")
