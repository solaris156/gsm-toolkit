"""Minimalny dekoder/enkoder protobuf (wire format) — bez zależności od protoc.

Używany do odczytu DeltaArchiveManifest z payload.bin (update_metadata.proto AOSP).
"""
from __future__ import annotations

from collections import defaultdict


def read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        if pos >= len(buf):
            raise ValueError("Ucięty varint")
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7
        if shift > 70:
            raise ValueError("Za długi varint")


def decode(buf: bytes) -> dict[int, list]:
    """Zwraca {numer_pola: [wartości]}; wartości: int (varint/fixed) lub bytes (length-delimited)."""
    out: dict[int, list] = defaultdict(list)
    pos = 0
    while pos < len(buf):
        key, pos = read_varint(buf, pos)
        field, wt = key >> 3, key & 7
        if wt == 0:
            v, pos = read_varint(buf, pos)
        elif wt == 1:
            v = int.from_bytes(buf[pos:pos + 8], "little")
            pos += 8
        elif wt == 2:
            ln, pos = read_varint(buf, pos)
            v = buf[pos:pos + ln]
            if len(v) != ln:
                raise ValueError("Ucięte pole length-delimited")
            pos += ln
        elif wt == 5:
            v = int.from_bytes(buf[pos:pos + 4], "little")
            pos += 4
        else:
            raise ValueError(f"Nieobsługiwany wire type {wt}")
        out[field].append(v)
    return out


def first(msg: dict[int, list], field: int, default=None):
    v = msg.get(field)
    return v[0] if v else default


# --- enkoder (dla testów i narzędzi) -----------------------------------------
def varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def field_varint(num: int, value: int) -> bytes:
    return varint(num << 3) + varint(value)


def field_bytes(num: int, value: bytes) -> bytes:
    return varint((num << 3) | 2) + varint(len(value)) + value
