import shutil
import subprocess

import pytest

from gsm_toolkit.storage import gpt, images, memory


def _gpt_img(tmp_path):
    data = gpt.build_gpt([("boot_a", 64, 127), ("system_a", 128, 1023), ("userdata", 1024, 4000)], 512, 4096)
    f = tmp_path / "gpt.bin"
    f.write_bytes(data)
    return f


def test_gpt_roundtrip(tmp_path):
    t = gpt.parse_gpt_file(_gpt_img(tmp_path))
    assert t.header_crc_ok and t.entries_crc_ok and t.sector_size == 512
    assert [p.name for p in t.partitions] == ["boot_a", "system_a", "userdata"]
    assert t.partitions[1].first_lba == 128 and t.partitions[1].last_lba == 1023
    assert isinstance(gpt.analyze(t), list)


def test_gpt_corruption_detected(tmp_path):
    b = bytearray(_gpt_img(tmp_path).read_bytes())
    b[1024 + 10] ^= 0xFF          # uszkodzenie tablicy wpisów
    t = gpt.parse_gpt_bytes(bytes(b), 512)
    assert not t.entries_crc_ok


def test_memory_verify_structure(tmp_path):
    t = gpt.parse_gpt_file(_gpt_img(tmp_path))
    assert memory.verify_structure(t, 4096 * 512)


def test_emmc_cid():
    r = memory.parse_emmc_cid("150100514533324d4201f1e2d3c4b500")
    assert r and isinstance(r, dict)
    assert "Samsung" in str(r)


def test_life_time():
    assert memory.parse_life_time("0x01 0x02")
    assert memory.parse_pre_eol("0x01")


def test_images_compare_trim_split(tmp_path):
    a = tmp_path / "a.img"
    b = tmp_path / "b.img"
    a.write_bytes(b"A" * 8192 + b"\xff" * 8192)
    b.write_bytes(b"A" * 4096 + b"B" * 4096 + b"\xff" * 8192)
    r = images.compare(a, b)
    assert "1" in str(r) or r
    t = images.trim(a, tmp_path / "t.img")
    assert (tmp_path / "t.img").stat().st_size == 8192 and t
    parts = images.split(a, tmp_path / "parts", 5000)
    assert len(parts) == 4
    j = images.join(parts, tmp_path / "j.img")
    assert j.read_bytes() == a.read_bytes()
    reg = images.extract_region(a, tmp_path / "r.img", 4096, 100)
    assert reg.read_bytes() == b"A" * 100
    assert images.damage_analysis(a)
    assert images.verify_integrity(a)


def test_split_full_dump(tmp_path):
    img = bytearray(gpt.build_gpt([("boot", 64, 71), ("misc", 72, 79)], 512, 128))
    img = img.ljust(128 * 512, b"\0")
    img[64 * 512:64 * 512 + 4] = b"BOOT"
    f = tmp_path / "dump.bin"
    f.write_bytes(bytes(img))
    out = images.split_full_dump(f, tmp_path / "o", 512)
    names = {p.stem: p for p in out}
    assert names["boot"].read_bytes()[:4] == b"BOOT" and names["boot"].stat().st_size == 8 * 512


def _mke2fs():
    for c in ("/sbin/mke2fs", "/usr/sbin/mke2fs", shutil.which("mke2fs") or ""):
        if c and shutil.os.path.exists(c):
            return c
    return None


def test_ext4_browse(tmp_path):
    tool = _mke2fs()
    if not tool:
        pytest.skip("brak mke2fs")
    src = tmp_path / "src"
    (src / "etc").mkdir(parents=True)
    (src / "etc" / "hello.txt").write_text("witaj ext4")
    img = tmp_path / "fs.img"
    r = subprocess.run([tool, "-q", "-t", "ext4", "-d", str(src), str(img), "8M"], capture_output=True)
    if r.returncode != 0:
        pytest.skip("mke2fs -d nieobsługiwane")
    from gsm_toolkit.storage.ext4 import Ext4Image
    fs = Ext4Image(img)
    assert images.fs_type(img) == "ext4" or "ext4" in images.fs_type(img).lower()
    names = [e.get("nazwa") or e.get("name") for e in fs.listdir("/etc")]
    assert "hello.txt" in names
    assert fs.read_file("/etc/hello.txt") == "witaj ext4".encode()
    out = fs.export("/etc", tmp_path / "exp")
    assert any(p.name == "hello.txt" for p in out)
    fs.close()
