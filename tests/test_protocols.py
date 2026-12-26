import struct

from gsm_toolkit.protocols import diag, edl, mtk, unisoc, usb_detect


def test_hdlc_roundtrip():
    payload = bytes([0x00, 0x7E, 0x7D, 0x10, 0xFF])
    frame = diag.hdlc_encode(payload)
    assert frame.endswith(b"\x7e") and b"\x7e" not in frame[:-1]
    assert diag.hdlc_decode(frame) == payload


def test_crc16_known():
    assert diag.crc16(b"123456789") == 0x906E   # CRC-16/X-25


def test_nv_request():
    req = diag.nv_read_request(550)
    assert req[0] == 0x26 and struct.unpack_from("<H", req, 1)[0] == 550


def test_sahara_hello():
    pkt = struct.pack("<IIIIII", 1, 0x30, 2, 1, 0x400, 0) + b"\0" * 24
    r = edl.parse_sahara_hello(pkt)
    assert r and "2" in str(r)


def test_edl_output_and_errors():
    text = "HWID: 0x0013f0e100000000\nMSM_ID: 0x0013f0e1\nPK_HASH: abcd\nSerial: 0x1234\nERROR: sahara fail\n"
    assert edl.parse_edl_output(text)
    assert isinstance(edl.diagnose_edl_errors("Sahara fail\nNo devices found"), list)


def test_mtk_output():
    r = mtk.parse_mtk_output("CPU:\t\tMT6765(Helio P35/G35)\nHW code:\t\t0x766\nME_ID: 1234\n")
    assert r


def test_unisoc_parsers():
    assert isinstance(unisoc.analyze_flash_log("error: timeout\n"), list)
    assert isinstance(unisoc.parse_partition_list("boot 0x2000\n"), list)


LSUSB = """Bus 001 Device 005: ID 05c6:9008 Qualcomm, Inc. Gobi Wireless Modem (QDL mode)
Bus 001 Device 006: ID 0e8d:0003 MediaTek Inc. MT6227 phone
Bus 001 Device 007: ID 04e8:685d Samsung Electronics Co., Ltd GT-I9100 Phone [Galaxy S II] (Download mode)
Bus 001 Device 008: ID 1782:4d00 Spreadtrum Communications Inc. Unisoc
Bus 001 Device 009: ID 18d1:4ee7 Google Inc. Nexus/Pixel Device (charging + debug)
Bus 001 Device 001: ID 1d6b:0002 Linux Foundation 2.0 root hub
"""


def test_lsusb_modes():
    devs = usb_detect.parse_lsusb(LSUSB)
    modes = {f"{d.vid:04x}:{d.pid:04x}": d.mode for d in devs}
    assert "edl" in modes["05c6:9008"].lower()
    assert "brom" in modes["0e8d:0003"].lower()
    assert "download" in modes["04e8:685d"].lower()
    assert "unisoc" in modes["1782:4d00"].lower() or "download" in modes["1782:4d00"].lower()
