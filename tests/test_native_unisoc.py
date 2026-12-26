import pytest

from gsm_toolkit.firmware.pac import build_pac
from gsm_toolkit.protocols.native.unisoc_bsl import (BslClient, BslError, crc16_bsl, decode_frame, encode_frame,
                                                    escape, fdl_from_pac, unescape)
from sim_unisoc import UnisocSim

FDL1 = bytes(range(256)) * 5 + b"\x7e\x7d" * 50
FDL2 = b"F2" * 3000


def test_framing_and_crc():
    assert crc16_bsl(b"123456789") == 0x31C3          # CRC-16/XMODEM wektor kontrolny
    data = bytes([0x7E, 0x7D, 1])
    assert unescape(escape(data)) == data and 0x7E not in escape(data)
    f = encode_frame(0x81, b"SPRD3\0")
    assert decode_frame(f[1:-1]) == (0x81, b"SPRD3\0")
    with pytest.raises(BslError):
        decode_frame(f[1:-3] + b"\x00\x00")


def test_load_fdl1_fdl2():
    sim = UnisocSim()
    prog = []
    res = BslClient(sim).load_fdl(FDL1, FDL2, 0x5000, 0x9EFFFE00, progress=lambda d, t: prog.append(d))
    assert res["bootrom"] == "SPRD3" and res["fdl1"].startswith("Spreadtrum Boot Block")
    assert sim.loads == [(0x5000, FDL1), (0x9EFFFE00, FDL2)] and sim.stage == "fdl2"
    assert prog[-1] == len(FDL2)


def test_bad_address_rejected():
    with pytest.raises(BslError, match="zły adres"):
        BslClient(UnisocSim(reject_addr=0x5000)).load_fdl(FDL1)


def test_no_device_answer():
    class Silent(UnisocSim):
        def on_host_write(self, data):
            pass
    with pytest.raises(BslError):
        BslClient(Silent()).check_baud(tries=2)


def test_fdl_from_pac(tmp_path):
    pac = tmp_path / "fw.pac"
    pac.write_bytes(build_pac([("FDL", "fdl1.bin", FDL1, 0x5000), ("FDL2", "fdl2.bin", FDL2, 0x9EFFFE00),
                               ("BOOT", "boot.img", b"B" * 10, 0)], product="ums9230_demo"))
    f = fdl_from_pac(pac)
    assert f["fdl1"] == FDL1 and f["fdl2"] == FDL2 and f["fdl2_addr"] == 0x9EFFFE00 and f["produkt"] == "ums9230_demo"


def test_unisoc_action_native(tmp_path, monkeypatch):
    from gsm_toolkit.actions import get
    from gsm_toolkit.actions.base import NATIVE, RunCtx
    from gsm_toolkit.core.safety import OpContext
    from gsm_toolkit.protocols.native import unisoc_bsl
    pac = tmp_path / "fw.pac"
    pac.write_bytes(build_pac([("FDL", "fdl1.bin", FDL1, 0x5000), ("FDL2", "fdl2.bin", FDL2, 0x9EFFFE00)],
                              product="ums9230_demo"))
    sim = UnisocSim()
    monkeypatch.setattr(unisoc_bsl, "open_spd_transport", lambda: sim)
    a = get("spd.bsl")
    assert a.status == NATIVE
    dry = a.func(RunCtx(OpContext(dry_run=True, log=lambda s: None), {"pac": str(pac), "load_fdl": True}, {}))
    assert dry["fdl"] == "dry-run" and sim.loads == []
    res = a.func(RunCtx(OpContext(dry_run=False, confirmed=True, log=lambda s: None),
                        {"pac": str(pac), "load_fdl": True}, {}))
    assert res["bootrom"] == "SPRD3" and res["chipset"] == "T606" and res["fdl"]["fdl2"] == "uruchomiony"
