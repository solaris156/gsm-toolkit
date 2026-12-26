"""Czytnik EXT4 w czystym Pythonie (tylko odczyt): superblok, deskryptory grup, i-węzły,
extenty, katalogi (liniowe i htree — odczyt liniowy), eksport plików. Import plików
(zapis) realizowany przez `debugfs -w` z e2fsprogs na kopii obrazu.
"""
from __future__ import annotations

import shlex
import stat
import struct
from dataclasses import dataclass
from pathlib import Path

from gsm_toolkit.core.safety import OpContext
from gsm_toolkit.core.tools import TOOLS, run

EXT4_MAGIC = 0xEF53
INCOMPAT_64BIT = 0x80
INCOMPAT_EXTENTS = 0x40
EXTENTS_FL = 0x80000
INLINE_DATA_FL = 0x10000000


@dataclass
class DirEntry:
    name: str
    inode: int
    ftype: int

    @property
    def kind(self) -> str:
        return {1: "plik", 2: "katalog", 7: "dowiązanie"}.get(self.ftype, str(self.ftype))


class Ext4Image:
    def __init__(self, path: str | Path, offset: int = 0):
        self.path = Path(path)
        self.offset = offset
        self.f = open(self.path, "rb")
        sb = self._read(1024, 1024)
        if struct.unpack_from("<H", sb, 0x38)[0] != EXT4_MAGIC:
            self.f.close()
            raise ValueError("To nie jest system plików ext2/3/4")
        self.inodes_count, self.blocks_lo = struct.unpack_from("<II", sb, 0)
        self.free_blocks_lo, self.free_inodes = struct.unpack_from("<II", sb, 0x0C)[0], struct.unpack_from("<I", sb, 0x10)[0]
        self.first_data_block = struct.unpack_from("<I", sb, 0x14)[0]
        self.block_size = 1024 << struct.unpack_from("<I", sb, 0x18)[0]
        self.blocks_per_group = struct.unpack_from("<I", sb, 0x20)[0]
        self.inodes_per_group = struct.unpack_from("<I", sb, 0x28)[0]
        self.mount_count, self.max_mount = struct.unpack_from("<Hh", sb, 0x34)
        self.state = struct.unpack_from("<H", sb, 0x3A)[0]
        self.rev = struct.unpack_from("<I", sb, 0x4C)[0]
        self.inode_size = struct.unpack_from("<H", sb, 0x58)[0] if self.rev else 128
        self.feature_compat, self.feature_incompat, self.feature_ro = struct.unpack_from("<III", sb, 0x5C)
        self.uuid = sb[0x68:0x78].hex()
        self.volume_name = sb[0x78:0x88].split(b"\x00")[0].decode(errors="replace")
        self.last_mounted = sb[0x88:0xC8].split(b"\x00")[0].decode(errors="replace")
        self.desc_size = struct.unpack_from("<H", sb, 0xFE)[0] if self.feature_incompat & INCOMPAT_64BIT else 32
        self.desc_size = self.desc_size or 32
        blocks_hi = struct.unpack_from("<I", sb, 0x150)[0] if self.feature_incompat & INCOMPAT_64BIT else 0
        self.blocks_count = self.blocks_lo | (blocks_hi << 32)
        self.group_count = (self.blocks_count - self.first_data_block + self.blocks_per_group - 1) // self.blocks_per_group

    def close(self) -> None:
        self.f.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def _read(self, off: int, size: int) -> bytes:
        self.f.seek(self.offset + off)
        return self.f.read(size)

    def info(self) -> dict:
        return {"rozmiar_bloku": self.block_size, "bloki": self.blocks_count, "wolne_bloki": self.free_blocks_lo,
                "i-węzły": self.inodes_count, "wolne_i-węzły": self.free_inodes, "grupy": self.group_count,
                "rozmiar_i-węzła": self.inode_size, "etykieta": self.volume_name, "UUID": self.uuid,
                "ostatni_montaż": self.last_mounted, "stan": "czysty" if self.state & 1 else "NIECZYSTY (wymaga fsck)",
                "błędy": bool(self.state & 2), "64bit": bool(self.feature_incompat & INCOMPAT_64BIT),
                "extenty": bool(self.feature_incompat & INCOMPAT_EXTENTS), "liczba_montowań": self.mount_count}

    # --- i-węzły -----------------------------------------------------------
    def _group_desc(self, group: int) -> bytes:
        gdt_block = self.first_data_block + 1
        return self._read(gdt_block * self.block_size + group * self.desc_size, self.desc_size)

    def inode(self, ino: int) -> bytes:
        group, index = divmod(ino - 1, self.inodes_per_group)
        gd = self._group_desc(group)
        table = struct.unpack_from("<I", gd, 8)[0]
        if self.desc_size >= 64:
            table |= struct.unpack_from("<I", gd, 0x28)[0] << 32
        return self._read(table * self.block_size + index * self.inode_size, self.inode_size)

    @staticmethod
    def inode_meta(raw: bytes) -> dict:
        mode, uid, size_lo = struct.unpack_from("<HHI", raw, 0)
        mtime = struct.unpack_from("<I", raw, 0x10)[0]
        flags = struct.unpack_from("<I", raw, 0x20)[0]
        size_hi = struct.unpack_from("<I", raw, 0x6C)[0]
        return {"mode": mode, "uid": uid, "size": size_lo | (size_hi << 32), "mtime": mtime, "flags": flags}

    def _blocks(self, raw: bytes) -> list[tuple[int, int, int]]:
        """Lista (logiczny_blok, fizyczny_blok, długość)."""
        flags = struct.unpack_from("<I", raw, 0x20)[0]
        iblock = raw[0x28:0x28 + 60]
        if flags & EXTENTS_FL:
            return self._extent_node(iblock)
        out = []
        ptrs = struct.unpack("<15I", iblock)
        for i, b in enumerate(ptrs[:12]):
            if b:
                out.append((i, b, 1))
        per = self.block_size // 4
        if ptrs[12]:
            ind = struct.unpack(f"<{per}I", self._read(ptrs[12] * self.block_size, self.block_size))
            out += [(12 + i, b, 1) for i, b in enumerate(ind) if b]
        if ptrs[13]:
            dind = struct.unpack(f"<{per}I", self._read(ptrs[13] * self.block_size, self.block_size))
            for j, ib in enumerate(dind):
                if ib:
                    ind = struct.unpack(f"<{per}I", self._read(ib * self.block_size, self.block_size))
                    out += [(12 + per + j * per + i, b, 1) for i, b in enumerate(ind) if b]
        return out

    def _extent_node(self, node: bytes) -> list[tuple[int, int, int]]:
        magic, entries, _, depth = struct.unpack_from("<HHHH", node, 0)
        if magic != 0xF30A:
            raise ValueError("Uszkodzony nagłówek extentów")
        out = []
        for i in range(entries):
            e = node[12 + i * 12: 24 + i * 12]
            if depth == 0:
                lblk, ln, hi, lo = struct.unpack("<IHHI", e)
                if ln > 32768:  # extent niezainicjalizowany
                    ln -= 32768
                out.append((lblk, (hi << 32) | lo, ln))
            else:
                lblk, lo, hi, _ = struct.unpack("<IIHH", e)
                child = self._read(((hi << 32) | lo) * self.block_size, self.block_size)
                out += self._extent_node(child)
        return out

    def read_inode_data(self, ino: int, limit: int | None = None) -> bytes:
        raw = self.inode(ino)
        meta = self.inode_meta(raw)
        size = meta["size"] if limit is None else min(meta["size"], limit)
        if meta["flags"] & INLINE_DATA_FL or (stat.S_ISLNK(meta["mode"]) and meta["size"] < 60 and not meta["flags"] & EXTENTS_FL):
            return raw[0x28:0x28 + size]
        buf = bytearray(size)
        for lblk, pblk, ln in self._blocks(raw):
            start = lblk * self.block_size
            if start >= size:
                continue
            data = self._read(pblk * self.block_size, ln * self.block_size)
            end = min(size, start + len(data))
            buf[start:end] = data[:end - start]
        return bytes(buf)

    # --- katalogi ------------------------------------------------------------
    def listdir_inode(self, ino: int) -> list[DirEntry]:
        data = self.read_inode_data(ino)
        out, pos = [], 0
        while pos + 8 <= len(data):
            inode, rec_len, name_len, ftype = struct.unpack_from("<IHBB", data, pos)
            if rec_len < 8:
                break
            if inode and name_len:
                name = data[pos + 8:pos + 8 + name_len].decode("utf-8", "replace")
                if name not in (".", ".."):
                    out.append(DirEntry(name, inode, ftype))
            pos += rec_len
        return sorted(out, key=lambda e: (e.ftype != 2, e.name))

    def lookup(self, path: str) -> int:
        ino = 2
        for part in [p for p in path.split("/") if p]:
            for e in self.listdir_inode(ino):
                if e.name == part:
                    ino = e.inode
                    break
            else:
                raise FileNotFoundError(path)
        return ino

    def listdir(self, path: str = "/") -> list[dict]:
        out = []
        for e in self.listdir_inode(self.lookup(path)):
            m = self.inode_meta(self.inode(e.inode))
            out.append({"nazwa": e.name, "typ": e.kind, "rozmiar": m["size"], "tryb": oct(m["mode"] & 0o7777), "i-węzeł": e.inode})
        return out

    def read_file(self, path: str) -> bytes:
        return self.read_inode_data(self.lookup(path))

    def export(self, path: str, dest: str | Path) -> list[Path]:
        """Eksport pliku lub katalogu (rekurencyjnie) z obrazu."""
        dest = Path(dest)
        ino = self.lookup(path)
        mode = self.inode_meta(self.inode(ino))["mode"]
        if stat.S_ISDIR(mode):
            dest.mkdir(parents=True, exist_ok=True)
            out = []
            for e in self.listdir_inode(ino):
                if e.ftype in (1, 2):
                    out += self.export(f"{path.rstrip('/')}/{e.name}", dest / e.name)
            return out
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.read_inode_data(ino))
        return [dest]


def import_file(image: Path, local: Path, target_path: str, ctx: OpContext) -> str:
    """Import pliku do obrazu EXT4 (obsługiwane warunki: obraz RAW, nie zamontowany, e2fsprogs/debugfs)."""
    tool = TOOLS["debugfs"].require()
    if not ctx.guard(f"debugfs -w: zapis {local.name} → {target_path} w {image.name}"):
        return "dry-run"
    if ctx.auto_backup:
        import shutil
        bak = image.with_suffix(image.suffix + ".bak")
        shutil.copy2(image, bak)
        ctx.step(f"Kopia obrazu przed zapisem: {bak}")
    parent, name = target_path.rsplit("/", 1) if "/" in target_path.strip("/") else ("/", target_path.strip("/"))
    script = f"cd {shlex.quote(parent or '/')}\nrm {shlex.quote(name)}\nwrite {shlex.quote(str(local))} {shlex.quote(name)}\n"
    return run(tool + ["-w", "-f", "-", str(image)], input_data=script.encode(), timeout=300, check=False)


def fsck(image: Path) -> str:
    return run(TOOLS["e2fsck"].require() + ["-n", "-f", str(image)], timeout=600, check=False)
