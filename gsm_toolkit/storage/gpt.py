"""Parser tablicy GPT (z kontrolą CRC32, autodetekcja sektora 512/4096) + budowanie GPT do testów."""
from __future__ import annotations

import struct
import uuid
import zlib
from dataclasses import dataclass
from pathlib import Path

HDR = struct.Struct("<8sIIIIQQQQ16sQIII")   # 92 bajty
ENTRY = struct.Struct("<16s16sQQQ72s")     # 128 bajtów
TYPE_GUIDS = {
    "C12A7328-F81F-11D2-BA4B-00A0C93EC93B": "EFI System",
    "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7": "Basic data",
    "0FC63DAF-8483-4772-8E79-3D69D8477DE4": "Linux data",
    "DEA0BA2C-CBDD-4805-B4F9-F428251C3E98": "Qualcomm SBL1",
    "1B81E7E6-F50D-419B-A739-2AEEF8DA3335": "Android userdata",
    "97D7B011-54DA-4835-B3C4-917AD6E73D74": "Android system",
    "20117F86-E985-4357-B9EE-374BC1D8487D": "Android boot",
    "4627AE27-CFEF-48A1-88FE-99C3509ADE26": "Android raw",
    "193A5D47-5F2C-4D2E-AB2E-D78BF8F8BA2B": "Android config",
}


def guid_str(b: bytes) -> str:
    return str(uuid.UUID(bytes_le=b)).upper()


@dataclass
class GptPartition:
    index: int
    name: str
    type_guid: str
    unique_guid: str
    first_lba: int
    last_lba: int
    attributes: int
    sector_size: int

    @property
    def size(self) -> int:
        return (self.last_lba - self.first_lba + 1) * self.sector_size

    @property
    def offset(self) -> int:
        return self.first_lba * self.sector_size

    def to_dict(self) -> dict:
        return {"nr": self.index, "nazwa": self.name, "start_LBA": self.first_lba, "koniec_LBA": self.last_lba,
                "adres": hex(self.offset), "rozmiar": self.size, "typ": TYPE_GUIDS.get(self.type_guid, self.type_guid),
                "GUID": self.unique_guid, "atrybuty": hex(self.attributes)}


@dataclass
class GptTable:
    sector_size: int
    disk_guid: str
    first_usable: int
    last_usable: int
    backup_lba: int
    header_crc_ok: bool
    entries_crc_ok: bool
    partitions: list[GptPartition]

    def to_dict(self) -> dict:
        return {"sektor": self.sector_size, "GUID_dysku": self.disk_guid, "pierwszy_LBA": self.first_usable,
                "ostatni_LBA": self.last_usable, "kopia_LBA": self.backup_lba, "CRC_nagłówka": self.header_crc_ok,
                "CRC_wpisów": self.entries_crc_ok, "partycje": [p.to_dict() for p in self.partitions]}


def parse_gpt_bytes(data: bytes, sector_size: int | None = None) -> GptTable:
    sizes = [sector_size] if sector_size else [512, 4096]
    for ss in sizes:
        hdr_off = ss  # LBA1
        if data[hdr_off:hdr_off + 8] == b"EFI PART":
            return _parse(data, ss, hdr_off)
        if data[:8] == b"EFI PART":  # zrzut zaczynający się od nagłówka (np. gpt_main0.bin bez MBR)
            return _parse(data, ss, 0)
    raise ValueError("Nie znaleziono nagłówka GPT ('EFI PART')")


def _parse(data: bytes, ss: int, hdr_off: int) -> GptTable:
    h = HDR.unpack_from(data, hdr_off)
    (_, rev, hsize, hcrc, _, cur, backup, first, last, dguid, ent_lba, n_ent, ent_size, ent_crc) = h
    raw_hdr = bytearray(data[hdr_off:hdr_off + hsize])
    raw_hdr[16:20] = b"\x00\x00\x00\x00"
    header_ok = zlib.crc32(bytes(raw_hdr)) & 0xFFFFFFFF == hcrc
    ent_off = (ent_lba - cur) * ss + hdr_off if hdr_off else ss * (ent_lba - cur)
    entries_raw = data[ent_off:ent_off + n_ent * ent_size]
    entries_ok = zlib.crc32(entries_raw) & 0xFFFFFFFF == ent_crc and len(entries_raw) == n_ent * ent_size
    parts = []
    for i in range(n_ent):
        raw = entries_raw[i * ent_size:i * ent_size + ENTRY.size]
        if len(raw) < ENTRY.size:
            break
        tg, ug, fl, ll, attr, name = ENTRY.unpack(raw)
        if tg == b"\x00" * 16:
            continue
        parts.append(GptPartition(i + 1, name.decode("utf-16-le", "ignore").split("\x00")[0], guid_str(tg), guid_str(ug),
                                  fl, ll, attr, ss))
    return GptTable(ss, guid_str(dguid), first, last, backup, header_ok, entries_ok, parts)


def parse_gpt_file(path: str | Path, sector_size: int | None = None) -> GptTable:
    with open(path, "rb") as f:
        data = f.read(4096 * 40)
    return parse_gpt_bytes(data, sector_size)


def analyze(table: GptTable, disk_size: int | None = None) -> list[str]:
    """Analiza struktury partycji: nakładanie, przerwy, wyjście poza obszar, CRC."""
    issues = []
    if not table.header_crc_ok:
        issues.append("Błędna suma CRC nagłówka GPT")
    if not table.entries_crc_ok:
        issues.append("Błędna suma CRC tablicy wpisów GPT")
    ps = sorted(table.partitions, key=lambda p: p.first_lba)
    for a, b in zip(ps, ps[1:]):
        if a.last_lba >= b.first_lba:
            issues.append(f"Nakładanie: {a.name} i {b.name}")
    for p in ps:
        if p.first_lba < table.first_usable or p.last_lba > table.last_usable:
            issues.append(f"{p.name} poza obszarem użytkowym GPT")
        if p.last_lba < p.first_lba:
            issues.append(f"{p.name}: koniec przed początkiem")
    names = [p.name for p in ps]
    for n in set(names):
        if names.count(n) > 1:
            issues.append(f"Zduplikowana nazwa partycji: {n}")
    if disk_size and table.backup_lba and (table.backup_lba + 1) * table.sector_size > disk_size:
        issues.append("Kopia GPT wskazuje poza rozmiar obrazu (obraz niepełny?)")
    return issues


def build_gpt(partitions: list[tuple[str, int, int]], sector_size: int = 512, total_lbas: int = 4096) -> bytes:
    """Buduje obraz z MBR ochronnym + GPT. partitions: [(nazwa, first_lba, last_lba)]."""
    ent_size, n_ent = 128, 128
    entries = b""
    for name, fl, ll in partitions:
        entries += ENTRY.pack(uuid.UUID("0FC63DAF-8483-4772-8E79-3D69D8477DE4").bytes_le, uuid.uuid4().bytes_le,
                              fl, ll, 0, name.encode("utf-16-le").ljust(72, b"\x00"))
    entries = entries.ljust(ent_size * n_ent, b"\x00")
    ent_lbas = len(entries) // sector_size
    first_usable = 2 + ent_lbas
    hdr = bytearray(HDR.pack(b"EFI PART", 0x10000, 92, 0, 0, 1, total_lbas - 1, first_usable, total_lbas - first_usable - 1,
                             uuid.uuid4().bytes_le, 2, n_ent, ent_size, zlib.crc32(entries) & 0xFFFFFFFF))
    crc = zlib.crc32(bytes(hdr)) & 0xFFFFFFFF
    hdr[16:20] = struct.pack("<I", crc)
    mbr = bytearray(sector_size)
    mbr[446:462] = bytes([0, 0, 2, 0, 0xEE, 0xFF, 0xFF, 0xFF]) + struct.pack("<II", 1, min(total_lbas - 1, 0xFFFFFFFF))
    mbr[510:512] = b"\x55\xaa"
    img = bytes(mbr) + bytes(hdr).ljust(sector_size, b"\x00") + entries
    return img.ljust(total_lbas * sector_size, b"\x00")
