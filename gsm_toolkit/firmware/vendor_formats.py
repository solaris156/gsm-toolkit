"""Formaty firmware producentów: Huawei UPDATE.APP, Nokia NB0, Motorola flashfile.xml, Xiaomi flash_all.sh."""
from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

# ---------------------------------------------------------------- Huawei ---
HUAWEI_MAGIC = 0xA55AAA55
HW_HDR = struct.Struct("<IIi8sII16s16s16s16sHHH")  # 98 bajtów


def huawei_app_entries(path: str | Path) -> list[dict]:
    """UPDATE.APP: sekwencja bloków z magic 0xA55AAA55, nagłówkiem, tablicą CRC i danymi (wyrównanie 4 B)."""
    out = []
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(0)
        # pomiń wypełnienie zerami na początku
        pos = 0
        while pos < size:
            f.seek(pos)
            word = f.read(4)
            if len(word) < 4:
                break
            if struct.unpack("<I", word)[0] == HUAWEI_MAGIC:
                f.seek(pos)
                h = HW_HDR.unpack(f.read(HW_HDR.size))
                _, hdr_len, _, hw_id, seq, fsize, date, time_, ftype, _, _, _, _ = h
                data_off = pos + hdr_len
                out.append({"nazwa": ftype.split(b"\x00")[0].decode("ascii", "replace"), "rozmiar": fsize,
                            "offset": data_off, "hardware_id": hw_id.split(b"\x00")[0].decode("ascii", "replace"),
                            "data": date.split(b"\x00")[0].decode("ascii", "replace"), "seq": seq})
                pos = data_off + fsize
                pos += (-pos) % 4
            else:
                pos += 4
    return out


def huawei_app_extract(path: str | Path, outdir: str | Path) -> list[Path]:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    res = []
    with open(path, "rb") as f:
        for e in huawei_app_entries(path):
            f.seek(e["offset"])
            p = outdir / f"{e['nazwa'].lower() or 'blob'}.img"
            p.write_bytes(f.read(e["rozmiar"]))
            res.append(p)
    return res


def build_huawei_app(files: dict[str, bytes]) -> bytes:
    out = b"\x00" * 92
    for i, (name, data) in enumerate(files.items()):
        crc_table = b"\x00\x00" * max(1, (len(data) + 4095) // 4096)
        hdr = HW_HDR.pack(HUAWEI_MAGIC, HW_HDR.size + len(crc_table), 1, b"HW7x27", i, len(data), b"2024.01.01",
                          b"12.00.00", name.encode(), b"", 0, 4096, 0)
        out += hdr + crc_table + data
        out += b"\x00" * ((-len(out)) % 4)
    return out


# ----------------------------------------------------------------- Nokia ---
def nb0_entries(path: str | Path) -> list[dict]:
    """Nokia/FIH NB0: [count:u32] + count×{offset,size,unk1,unk2,name[48]} ; offset względny do końca nagłówka."""
    with open(path, "rb") as f:
        count = struct.unpack("<I", f.read(4))[0]
        if not 0 < count < 512:
            raise ValueError("To nie jest plik NB0")
        base = 4 + count * 64
        out = []
        for _ in range(count):
            off, size, _, _, name = struct.unpack("<IIII48s", f.read(64))
            out.append({"nazwa": name.split(b"\x00")[0].decode("ascii", "replace"), "offset": base + off, "rozmiar": size})
    return out


def nb0_extract(path: str | Path, outdir: str | Path) -> list[Path]:
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    res = []
    with open(path, "rb") as f:
        for e in nb0_entries(path):
            f.seek(e["offset"])
            p = outdir / Path(e["nazwa"]).name
            p.write_bytes(f.read(e["rozmiar"]))
            res.append(p)
    return res


def build_nb0(files: dict[str, bytes]) -> bytes:
    hdr, blob = struct.pack("<I", len(files)), b""
    for name, data in files.items():
        hdr += struct.pack("<IIII48s", len(blob), len(data), 0, 0, name.encode())
        blob += data
    return hdr + blob


# -------------------------------------------------------------- Motorola ---
def motorola_steps(path: str | Path) -> dict:
    """flashfile.xml/servicefile.xml -> kroki fastboot."""
    root = ET.parse(path).getroot()
    hdr = root.find(".//phone_model")
    steps = []
    for s in root.iter("step"):
        a = s.attrib
        steps.append({"operacja": a.get("operation", ""), "partycja": a.get("partition", ""), "plik": a.get("filename", ""),
                      "md5": a.get("MD5", ""), "var": a.get("var", "")})
    return {"model": hdr.attrib.get("model", "") if hdr is not None else "", "kroki": steps}


def motorola_to_fastboot(path: str | Path, keep_data: bool = True) -> list[list[str]]:
    cmds = []
    for s in motorola_steps(path)["kroki"]:
        op = s["operacja"]
        if op == "flash":
            cmds.append(["flash", s["partycja"], s["plik"]])
        elif op == "erase":
            if keep_data and s["partycja"] in ("userdata", "metadata"):
                continue
            cmds.append(["erase", s["partycja"]])
        elif op == "getvar":
            cmds.append(["getvar", s["var"]])
        elif op == "oem":
            cmds.append(["oem", s["var"]])
    return cmds


# ---------------------------------------------------------------- Xiaomi ---
def xiaomi_flash_script(path: str | Path) -> dict:
    """flash_all.sh / flash_all_except_storage.sh -> lista (partycja, plik) i wersja anti-rollback."""
    text = Path(path).read_text(errors="replace")
    flashes = re.findall(r"fastboot\s+(?:\$\*|%\*)?\s*flash\s+(\S+)\s+(\S+)", text)
    anti = re.search(r"CURRENT_ANTI_VER\s*=\s*(\d+)", text)
    product = re.search(r"getvar product.*?\^product:\s*(\w+)", text, re.S) or re.search(r'product.*?"(\w+)"', text)
    return {"flash": [{"partycja": p, "plik": f.replace("%~dp0", "").replace("`dirname $0`/", "")} for p, f in flashes],
            "anti_rollback": int(anti.group(1)) if anti else None,
            "produkt": product.group(1) if product else "",
            "kasuje_dane": bool(re.search(r"(erase|flash)\s+userdata", text))}
