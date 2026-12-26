import hashlib
import io
import random
import xml.etree.ElementTree as ET

import pytest

from gsm_toolkit.firmware.providers import samsung_fus as fus
from gsm_toolkit.firmware.providers.vendor_links import recognize_link

VERSION = "A525FXXU4CWA1/A525FOXM4CWA1/A525FXXU4CWA1/A525FXXU4CWA1"
FACTORY = "abcdefghijklmnop"
PLAIN = bytes(random.Random(1).randrange(256) for _ in range(100_000))


def _ecb_encrypt(data, key):
    e = fus._cipher(key, "ecb").encryptor()
    return e.update(fus._pad(data)) + e.finalize()


class FakeFusServer:
    """Symulator serwera FUS: nonce, weryfikacja podpisu i LOGIC_CHECK, BinaryInform/Init, pobieranie."""

    def __init__(self, require_imei=False, suffix=".enc4"):
        self.nonce = "0123456789ABCDEF"
        self.require_imei = require_imei
        self.name = "SM-A525F_1_20230101_xyz.zip" + suffix
        key = fus.enc4_key(VERSION, FACTORY) if suffix == ".enc4" else fus.enc2_key(VERSION, "SM-A525F", "XEO")
        self.blob = _ecb_encrypt(PLAIN, key)
        self.calls = []

    def _ok_sig(self, headers):
        return f'signature="{fus.auth_signature(self.nonce)}"' in headers.get("Authorization", "")

    def __call__(self, method, url, headers, body, stream=False):
        path = url.split("?")[0].rsplit("/", 1)[-1]
        self.calls.append(path)
        hdr = {"NONCE": fus.encrypt_nonce(self.nonce), "Set-Cookie": "JSESSIONID=abc; Path=/"}
        if path == "NF_DownloadGenerateNonce.do":
            return 200, hdr, b""
        if not self._ok_sig(headers):
            return 401, {}, b""
        if path == "NF_DownloadBinaryInform.do":
            root = ET.fromstring(body)
            put = lambda t: root.findtext(f"./FUSBody/Put/{t}/Data")  # noqa: E731
            ok = put("LOGIC_CHECK") == fus.logic_check(put("DEVICE_FW_VERSION"), self.nonce)
            if self.require_imei and not put("DEVICE_IMEI_PUSH"):
                ok = False
            st = "200" if ok else "408"
            return 200, hdr, (f"<FUSMsg><FUSBody><Results><Status>{st}</Status></Results><Put>"
                              f"<BINARY_NAME><Data>{self.name}</Data></BINARY_NAME>"
                              f"<BINARY_BYTE_SIZE><Data>{len(self.blob)}</Data></BINARY_BYTE_SIZE>"
                              f"<MODEL_PATH><Data>/neofus/9/</Data></MODEL_PATH>"
                              f"<LOGIC_VALUE_FACTORY><Data>{FACTORY}</Data></LOGIC_VALUE_FACTORY>"
                              f"<CURRENT_OS_VERSION><Data>S(Android 13)</Data></CURRENT_OS_VERSION>"
                              f"</Put></FUSBody></FUSMsg>").encode()
        if path == "NF_DownloadBinaryInitForMass.do":
            return 200, hdr, b"<FUSMsg><FUSBody><Results><Status>200</Status></Results></FUSBody></FUSMsg>"
        if path == "NF_DownloadBinaryForMass.do":
            assert "Cookie" in headers and self.name in url
            start = int(headers.get("Range", "bytes=0-")[6:-1] or 0)
            return (206 if start else 200), {}, io.BytesIO(self.blob[start:])
        return 404, {}, b""


def test_crypto_primitives():
    n = "0123456789ABCDEF"
    assert fus.decrypt_nonce(fus.encrypt_nonce(n)) == n
    assert len(fus.fkey(n)) == 32 and fus.logic_check("0123456789abcdef", "\x00\x01\x0f") == "01f"
    assert fus.normalize_version("A/B/") == "A/B/A/A"
    with pytest.raises(fus.FusError):
        fus.normalize_version("A")


def test_fus_download_and_decrypt_enc4(tmp_path):
    srv = FakeFusServer()
    prog = []
    res = fus.fus_download_decrypt("sm-a525f", "xeo", VERSION, tmp_path, client=fus.FusClient(srv),
                                   progress=lambda d, t: prog.append(d))
    assert (tmp_path / srv.name).read_bytes() == srv.blob
    from pathlib import Path
    assert hashlib.sha256(Path(res["odszyfrowano"]).read_bytes()).digest() == hashlib.sha256(PLAIN).digest()
    assert res["android"] == "S(Android 13)" and "logic_value_factory" not in res
    assert srv.calls[:3] == ["NF_DownloadGenerateNonce.do", "NF_DownloadBinaryInform.do", "NF_DownloadBinaryInitForMass.do"]


def test_fus_enc2_and_resume(tmp_path):
    srv = FakeFusServer(suffix=".enc2")
    (tmp_path / (srv.name + ".part")).write_bytes(srv.blob[:4096])        # przerwane pobieranie
    res = fus.fus_download_decrypt("SM-A525F", "XEO", VERSION, tmp_path, client=fus.FusClient(srv))
    from pathlib import Path
    assert Path(res["odszyfrowano"]).read_bytes() == PLAIN


def test_fus_requires_imei(tmp_path):
    srv = FakeFusServer(require_imei=True)
    with pytest.raises(fus.FusError, match="IMEI"):
        fus.FusClient(srv).binary_inform(VERSION, "SM-A525F", "XEO")
    assert fus.FusClient(srv).binary_inform(VERSION, "SM-A525F", "XEO", imei="R58N12345AB")["rozmiar"] > 0


def test_decrypt_wrong_key(tmp_path):
    f = tmp_path / "x.enc4"
    f.write_bytes(_ecb_encrypt(PLAIN, fus.enc4_key(VERSION, FACTORY)))
    with pytest.raises(fus.FusError):
        fus.decrypt_file(f, b"\x00" * 16, tmp_path / "x")


def test_vendor_links():
    r = recognize_link("https://bigota.d.miui.com/V12.0.3.0.QFKMIXM/"
                       "raphael_global_images_V12.0.3.0.QFKMIXM_20200813.0000.00_10.0_global_d8f4e5f8a3.tgz")
    assert r["oficjalny"] and r["paczka"]["codename"] == "raphael" and r["paczka"]["region_wersji"] == "Global"
    r = recognize_link("https://hugeota.d.miui.com/OS1.0.5.0.UNCEUXM/miui_SWEETEEAGlobal_OS1.0.5.0.UNCEUXM_a1b2c3d4e5_14.0.zip")
    assert r["paczka"]["typ"].startswith("Recovery") and r["paczka"]["region_wersji"].startswith("Europa")
    r = recognize_link("https://rsddownload-secure.lenovo.com/XT2041-1_SOFIAP_RETEU_11_RPES31.Q4U-47-35-9_"
                       "subsidy-DEFAULT_regulatory-DEFAULT_CFC.xml.zip")
    assert r["oficjalny"] and r["paczka"]["model"] == "XT2041-1" and r["paczka"]["android"] == "11"
    r = recognize_link("https://example-mirror.xyz/raphael.tgz")
    assert not r["oficjalny"] and r["paczka"] == "nie rozpoznano nazwy paczki"


def test_firmware_actions(tmp_path, monkeypatch):
    from gsm_toolkit.actions import get
    from gsm_toolkit.actions.base import NATIVE, RunCtx
    from gsm_toolkit.core.safety import OpContext
    srv = FakeFusServer()
    monkeypatch.setattr(fus.FusClient, "_urllib", staticmethod(srv))
    assert get("fw.download").status == NATIVE
    p = {"model": "SM-A525F", "region": "XEO", "version": VERSION, "outdir": str(tmp_path)}
    assert get("fw.download").func(RunCtx(OpContext(dry_run=True, log=lambda s: None), p, {}))["dry_run"]
    res = get("fw.download").func(RunCtx(OpContext(dry_run=False, confirmed=True, log=lambda s: None), p, {}))
    assert open(res["odszyfrowano"], "rb").read() == PLAIN
    links = get("fw.link").func(RunCtx(OpContext(), {"url": "https://bigota.d.miui.com/a/b.zip"}, {}))
    assert links[0]["oficjalny"]
