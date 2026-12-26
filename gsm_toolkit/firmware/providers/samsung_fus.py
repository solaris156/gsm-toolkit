"""Natywny klient Samsung FUS (serwer Smart Switch/Kies): informacja o binarce, pobieranie, deszyfrowanie .enc2/.enc4.

Protokół odtworzony na podstawie publicznie opisanych narzędzi open-source (samloader i pochodne):
nonce szyfrowany AES-CBC, podpis Authorization, LOGIC_CHECK, klucz ENC4 = MD5(logic_check(wersja, LOGIC_VALUE_FACTORY)),
klucz ENC2 = MD5("region:model:wersja"), treść pliku szyfrowana AES-ECB. Wymaga pakietu `cryptography`.
Pobierane są wyłącznie oficjalne pliki z serwerów Samsunga; nowsze konta serwera mogą wymagać IMEI lub numeru
seryjnego **własnego** urządzenia (pole DEVICE_IMEI_PUSH) — nic nie jest generowane ani modyfikowane.
"""
from __future__ import annotations

import base64
import hashlib
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Callable

KEY_1 = "vicopx7dqu06emacgpnpy8j8zwhduwlh"
KEY_2 = "9u7qab84rpc16gvk"
FUS_URL = "https://neofussvr.sslcs.cdngc.net/"
DOWNLOAD_URL = "http://cloud-neofussvr.samsungmobile.com/NF_DownloadBinaryForMass.do"


class FusError(RuntimeError):
    pass


def _cipher(key: bytes, mode: str, iv: bytes | None = None):
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except ImportError as e:  # pragma: no cover
        raise FusError("Samsung FUS wymaga pakietu cryptography: pip install cryptography") from e
    m = modes.CBC(iv) if mode == "cbc" else modes.ECB()
    return Cipher(algorithms.AES(key), m)


def _pad(b: bytes) -> bytes:
    n = 16 - len(b) % 16
    return b + bytes([n]) * n


def _unpad(b: bytes) -> bytes:
    n = b[-1] if b else 0
    if not 1 <= n <= 16 or b[-n:] != bytes([n]) * n:
        raise FusError("Nieprawidłowe dopełnienie PKCS#7 (zły klucz lub uszkodzony plik)")
    return b[:-n]


def aes_cbc_encrypt(data: bytes, key: bytes) -> bytes:
    e = _cipher(key, "cbc", key[:16]).encryptor()
    return e.update(_pad(data)) + e.finalize()


def aes_cbc_decrypt(data: bytes, key: bytes) -> bytes:
    d = _cipher(key, "cbc", key[:16]).decryptor()
    return _unpad(d.update(data) + d.finalize())


def fkey(nonce: str) -> bytes:
    return ("".join(KEY_1[ord(c) % 16] for c in nonce[:16]) + KEY_2).encode()


def auth_signature(nonce: str) -> str:
    return base64.b64encode(aes_cbc_encrypt(nonce.encode(), fkey(nonce))).decode()


def decrypt_nonce(enc: str) -> str:
    return aes_cbc_decrypt(base64.b64decode(enc), KEY_1.encode()).decode()


def encrypt_nonce(nonce: str) -> str:
    """Odwrotność decrypt_nonce (strona serwera) — używane w symulatorze testowym."""
    return base64.b64encode(aes_cbc_encrypt(nonce.encode(), KEY_1.encode())).decode()


def logic_check(inp: str, nonce: str) -> str:
    if len(inp) < 16:
        raise FusError("logic_check wymaga co najmniej 16 znaków wejścia")
    return "".join(inp[ord(c) & 0xF] for c in nonce)


def normalize_version(ver: str) -> str:
    """PDA/CSC/MODEM/BOOTLOADER — uzupełnia brakujące pola jak serwer FUS."""
    parts = ver.strip().split("/")
    if len(parts) == 3:
        parts.append(parts[0])
    if len(parts) == 4 and not parts[2]:
        parts[2] = parts[0]
    if len(parts) != 4:
        raise FusError(f"Nieprawidłowy format wersji: {ver!r} (oczekiwano PDA/CSC/MODEM[/BL])")
    return "/".join(parts)


def enc4_key(version: str, logic_value_factory: str) -> bytes:
    return hashlib.md5(logic_check(version, logic_value_factory).encode()).digest()


def enc2_key(version: str, model: str, region: str) -> bytes:
    return hashlib.md5(f"{region}:{model}:{version}".encode()).digest()


def _data(tag: str, value: str) -> str:
    return f"<{tag}><Data>{value}</Data></{tag}>"


class FusClient:
    """Sesja FUS. `http` można podmienić (testy): http(method, url, headers, body) -> (status, headers, body|stream)."""

    def __init__(self, http: Callable | None = None):
        self.http = http or self._urllib
        self.nonce = ""
        self.auth = ""
        self.session = ""
        self._request("NF_DownloadGenerateNonce.do")

    @staticmethod
    def _urllib(method, url, headers, body, stream=False):
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        r = urllib.request.urlopen(req, timeout=60)  # noqa: S310 - stałe adresy serwerów Samsung
        return r.status, dict(r.headers), (r if stream else r.read())

    def _headers(self) -> dict:
        h = {"Authorization": f'FUS nonce="", signature="{self.auth}", nc="", type="", realm="", newauth="1"',
             "User-Agent": "Kies2.0_FUS"}
        if self.session:
            h["Cookie"] = f"JSESSIONID={self.session}"
        return h

    def _request(self, path: str, body: str = "") -> bytes:
        status, headers, data = self.http("POST", FUS_URL + path, self._headers(), body.encode())
        if status != 200:
            raise FusError(f"FUS {path}: HTTP {status}")
        h = {k.lower(): v for k, v in headers.items()}
        if h.get("nonce"):
            self.nonce = decrypt_nonce(h["nonce"])
            self.auth = auth_signature(self.nonce)
        cookie = h.get("set-cookie", "")
        if "JSESSIONID=" in cookie:
            self.session = cookie.split("JSESSIONID=")[1].split(";")[0]
        return data

    def binary_inform(self, version: str, model: str, region: str, imei: str = "") -> dict:
        version = normalize_version(version)
        body = ("<FUSMsg><FUSHdr><ProtoVer>1.0</ProtoVer></FUSHdr><FUSBody><Put>"
                + _data("ACCESS_MODE", "2") + _data("BINARY_NATURE", "1") + _data("CLIENT_PRODUCT", "Smart Switch")
                + _data("CLIENT_VERSION", "4.3.23123_1") + (_data("DEVICE_IMEI_PUSH", imei) if imei else "")
                + _data("DEVICE_FW_VERSION", version) + _data("DEVICE_LOCAL_CODE", region)
                + _data("DEVICE_MODEL_NAME", model) + _data("LOGIC_CHECK", logic_check(version, self.nonce))
                + "</Put></FUSBody></FUSMsg>")
        root = ET.fromstring(self._request("NF_DownloadBinaryInform.do", body))
        status = root.findtext("./FUSBody/Results/Status")
        if status != "200":
            hint = " (serwer może wymagać IMEI/numeru seryjnego urządzenia albo wersja nie istnieje)" \
                if status in ("400", "408") else ""
            raise FusError(f"FUS BinaryInform: status {status}{hint}")
        get = lambda t: root.findtext(f"./FUSBody/Put/{t}/Data") or ""  # noqa: E731
        return {"wersja": version, "model": model, "region": region, "plik": get("BINARY_NAME"),
                "rozmiar": int(get("BINARY_BYTE_SIZE") or 0), "crc32": get("BINARY_CRC"),
                "ścieżka": get("MODEL_PATH"), "logic_value_factory": get("LOGIC_VALUE_FACTORY"),
                "android": get("CURRENT_OS_VERSION") or get("DEVICE_USER_OS")}

    def binary_init(self, filename: str) -> None:
        body = ("<FUSMsg><FUSHdr><ProtoVer>1.0</ProtoVer></FUSHdr><FUSBody><Put>"
                + _data("BINARY_FILE_NAME", filename)
                + _data("LOGIC_CHECK", logic_check(filename.split(".")[0][-16:], self.nonce))
                + "</Put></FUSBody></FUSMsg>")
        root = ET.fromstring(self._request("NF_DownloadBinaryInitForMass.do", body))
        if root.findtext("./FUSBody/Results/Status") != "200":
            raise FusError("FUS BinaryInit: odmowa serwera")

    def download(self, info: dict, outdir: Path, progress=None) -> Path:
        outdir = Path(outdir)
        outdir.mkdir(parents=True, exist_ok=True)
        self.binary_init(info["plik"])
        out = outdir / info["plik"]
        part = out.with_suffix(out.suffix + ".part")
        start = part.stat().st_size if part.exists() else 0
        h = self._headers()
        if start:
            h["Range"] = f"bytes={start}-"
        url = f"{DOWNLOAD_URL}?file={info['ścieżka']}{info['plik']}"
        status, _, stream = self.http("GET", url, h, None, stream=True)
        if status not in (200, 206):
            raise FusError(f"Pobieranie: HTTP {status}")
        if status == 200:
            start = 0
        done = start
        with open(part, "ab" if start else "wb") as f:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, info.get("rozmiar") or done)
        if info.get("rozmiar") and done != info["rozmiar"]:
            raise FusError(f"Niepełny plik: {done}/{info['rozmiar']} B (można wznowić)")
        part.replace(out)
        return out


def decrypt_file(enc: Path, key: bytes, out: Path, progress=None) -> Path:
    """AES-ECB strumieniowo; dopełnienie PKCS#7 usuwane z ostatniego bloku."""
    enc, out = Path(enc), Path(out)
    size = enc.stat().st_size
    if size % 16:
        raise FusError("Rozmiar pliku zaszyfrowanego nie jest wielokrotnością 16 B")
    d = _cipher(key, "ecb").decryptor()
    done, held = 0, b""
    with open(enc, "rb") as f, open(out, "wb") as o:
        for chunk in iter(lambda: f.read(4 << 20), b""):
            plain = held + d.update(chunk)
            o.write(plain[:-16])
            held = plain[-16:]
            done += len(chunk)
            if progress:
                progress(done, size)
        o.write(_unpad(held + d.finalize()))
    return out


def fus_download_decrypt(model: str, region: str, version: str, outdir: Path, imei: str = "",
                         progress=None, client: FusClient | None = None, decrypt: bool = True) -> dict:
    cl = client or FusClient()
    model = model.upper()
    region = region.upper()
    info = cl.binary_inform(version, model, region, imei)
    enc = cl.download(info, outdir, progress)
    res = {k: v for k, v in info.items() if k != "logic_value_factory"} | {"pobrano": str(enc)}
    if decrypt:
        if enc.suffix == ".enc4":
            key = enc4_key(info["wersja"], info["logic_value_factory"])
        elif enc.suffix == ".enc2":
            key = enc2_key(info["wersja"], model, region)
        else:
            return res | {"uwagi": "plik nie jest szyfrowany (.enc2/.enc4)"}
        res["odszyfrowano"] = str(decrypt_file(enc, key, enc.with_suffix(""), progress))
    return res
