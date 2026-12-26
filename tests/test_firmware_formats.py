import hashlib
import io
import tarfile
import zipfile

import pytest

from gsm_toolkit.firmware import checksums, detect, kdz, lz4util, pac, payload, rawprogram, scatter, sparse, tar_md5
from gsm_toolkit.firmware import vendor_formats


def test_payload_roundtrip(tmp_path):
    parts = {"boot": b"B" * 8192 + b"x" * 100, "vendor": bytes(range(256)) * 40}
    p = tmp_path / "payload.bin"
    p.write_bytes(payload.build_payload(parts))
    pl = payload.Payload(p)
    names = [s.get("name") or s.get("nazwa") or next(iter(s.values())) for s in pl.summary()]
    assert set(names) == {"boot", "vendor"}
    out = pl.extract(tmp_path / "out")
    got = {f.stem: f.read_bytes() for f in out}
    for k, v in parts.items():
        assert got[k][:len(v)] == v


def test_sparse_roundtrip(tmp_path):
    raw = tmp_path / "raw.img"
    raw.write_bytes(b"\0" * 4096 * 4 + b"A" * 4096 + b"\0" * 4096 * 3 + bytes(range(256)) * 16)
    sp = sparse.sparsify(raw, tmp_path / "s.img")
    assert sparse.is_sparse(sp) and not sparse.is_sparse(raw)
    assert sparse.info(sp)
    back = sparse.unsparse(sp, tmp_path / "back.img")
    assert back.read_bytes() == raw.read_bytes()


def _make_tar_md5(tmp_path, files):
    tp = tmp_path / "AP_TEST.tar"
    with tarfile.open(tp, "w") as t:
        for name, data in files.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
    data = tp.read_bytes()
    md5 = hashlib.md5(data).hexdigest()
    out = tmp_path / "AP_TEST.tar.md5"
    out.write_bytes(data + f"{md5}  AP_TEST.tar\n".encode())
    return out


def test_tar_md5_verify_and_extract(tmp_path):
    import lz4.frame
    f = _make_tar_md5(tmp_path, {"boot.img.lz4": lz4.frame.compress(b"BOOT" * 100), "vbmeta.img": b"V" * 64})
    assert tar_md5.verify(f)["zgodna"] is True
    names = [c.get("name") or c.get("nazwa") for c in tar_md5.list_contents(f)]
    assert "boot.img.lz4" in names
    out = tar_md5.extract(f, tmp_path / "x")
    assert any(p.name == "boot.img" and p.read_bytes() == b"BOOT" * 100 for p in out)


def test_tar_md5_corrupted(tmp_path):
    f = _make_tar_md5(tmp_path, {"a.img": b"A" * 1000})
    b = bytearray(f.read_bytes())
    b[600] ^= 0xFF
    f.write_bytes(bytes(b))
    r = tar_md5.verify(f)
    assert r["zgodna"] is False


def test_samsung_version_parse():
    r = tar_md5.parse_samsung_version("AP_A525FXXU4CWA1_CL123_QB456_REV00_user_low_ship.tar.md5")
    assert r["model"] == "A525F" and r["region_kod"] == "XX" and r["rok"] == 2023 and r["miesiąc"] == 1
    assert r["wersja"] == "A525FXXU4CWA1"


def test_lz4_roundtrip(tmp_path):
    src = tmp_path / "a.bin"
    src.write_bytes(b"hello lz4 " * 500)
    c = lz4util.compress_file(src, tmp_path / "a.bin.lz4")
    assert lz4util.detect(c) != lz4util.detect(src)
    d = lz4util.decompress_file(c, tmp_path / "b.bin")
    assert d.read_bytes() == src.read_bytes()


SCATTER = """############################################################################################################
- general: MTK_PLATFORM_CFG
  info:
    - config_version: V1.1.2
      platform: MT6765
      project: test
      storage: EMMC
- partition_index: SYS0
  partition_name: preloader
  file_name: preloader_test.bin
  is_download: true
  type: SV5_BL_BIN
  linear_start_addr: 0x0
  physical_start_addr: 0x0
  partition_size: 0x40000
  region: EMMC_BOOT1_BOOT2
  storage: HW_STORAGE_EMMC
  operation_type: BOOTLOADERS
- partition_index: SYS1
  partition_name: boot
  file_name: boot.img
  is_download: true
  type: NORMAL_ROM
  linear_start_addr: 0x8000
  physical_start_addr: 0x8000
  partition_size: 0x2000000
  region: EMMC_USER
  storage: HW_STORAGE_EMMC
  operation_type: UPDATE
"""


def test_scatter(tmp_path):
    f = tmp_path / "MT6765_Android_scatter.txt"
    f.write_text(SCATTER)
    parts = scatter.parse_scatter(f)
    assert [p.name for p in parts] == ["preloader", "boot"]
    assert parts[1].partition_size == 0x2000000 and parts[1].is_download
    assert "MT6765" in str(scatter.scatter_info(f))
    assert scatter.validate_scatter(f)


def test_rawprogram(tmp_path):
    f = tmp_path / "rawprogram0.xml"
    f.write_text('<?xml version="1.0"?><data>'
                 '<program SECTOR_SIZE_IN_BYTES="4096" file_sector_offset="0" filename="boot.img" label="boot_a" '
                 'num_partition_sectors="16384" physical_partition_number="0" sparse="false" start_sector="6"/>'
                 '<program SECTOR_SIZE_IN_BYTES="4096" filename="" label="userdata" num_partition_sectors="100" '
                 'physical_partition_number="0" sparse="false" start_sector="NUM_DISK_SECTORS-5."/></data>')
    e = rawprogram.parse_rawprogram(f)
    assert e[0].label == "boot_a" and e[0].num_sectors == 16384 and e[0].sector_size == 4096
    assert rawprogram.validate(f, tmp_path)


def test_pac_roundtrip(tmp_path):
    data = pac.build_pac([("FDL", "fdl1.bin", b"F" * 100, 0x5000), ("BOOT", "boot.img", b"B" * 5000, 0)])
    f = tmp_path / "t.pac"
    f.write_bytes(data)
    pf = pac.PacFile(f)
    assert pf.find("BOOT").size == 5000
    out = pf.extract(pf.find("BOOT"), tmp_path / "o")
    assert out.read_bytes() == b"B" * 5000
    assert pf.info()


def test_kdz_roundtrip(tmp_path):
    f = tmp_path / "t.kdz"
    f.write_bytes(kdz.build_kdz({"test.dz": b"DZ" * 300, "dll.dll": b"M" * 50}))
    assert kdz.detect(f)
    recs = kdz.read_records(f)
    assert {r.name for r in recs} == {"test.dz", "dll.dll"}
    out = kdz.extract_records(f, tmp_path / "o")
    assert any(p.read_bytes() == b"DZ" * 300 for p in out)


def test_huawei_and_nb0(tmp_path):
    f = tmp_path / "UPDATE.APP"
    f.write_bytes(vendor_formats.build_huawei_app({"BOOT": b"b" * 1000, "SYSTEM": b"s" * 3000}))
    assert len(vendor_formats.huawei_app_entries(f)) == 2
    out = vendor_formats.huawei_app_extract(f, tmp_path / "h")
    assert sorted(p.stat().st_size for p in out) == [1000, 3000]
    n = tmp_path / "fw.nb0"
    n.write_bytes(vendor_formats.build_nb0({"boot.img": b"x" * 10, "sys.img": b"y" * 20}))
    assert len(vendor_formats.nb0_entries(n)) == 2
    assert sorted(p.read_bytes() for p in vendor_formats.nb0_extract(n, tmp_path / "n")) == [b"x" * 10, b"y" * 20]


def test_motorola_xml(tmp_path):
    f = tmp_path / "flashfile.xml"
    f.write_text('<flashing><steps><step operation="getvar" var="max-sparse-size"/>'
                 '<step operation="flash" partition="boot" filename="boot.img" MD5="x"/>'
                 '<step operation="erase" partition="userdata"/></steps></flashing>')
    cmds = vendor_formats.motorola_to_fastboot(f, keep_data=True)
    assert ["flash", "boot", "boot.img"] in [c[-3:] for c in cmds]
    assert not any("userdata" in c for c in cmds)


def test_checksums(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"abc")
    assert checksums.file_hash(f, "md5") == "900150983cd24fb0d6963f7d28e17f72"
    assert checksums.multi_hash(f)["sha256"].startswith("ba7816bf")
    r = checksums.verify(f, "900150983cd24fb0d6963f7d28e17f72")
    assert r["zgodna"] is True
    assert checksums.parse_checksum_file("900150983cd24fb0d6963f7d28e17f72  a.bin\n")["a.bin"]


def test_detect_ota_zip(tmp_path):
    f = tmp_path / "ota.zip"
    with zipfile.ZipFile(f, "w", zipfile.ZIP_STORED) as z:
        z.writestr("META-INF/com/android/metadata", "ota-type=AB\npre-device=a52q\npost-build=x/y:14/UP1A/1:user\n")
        z.writestr("payload.bin", payload.build_payload({"boot": b"Q" * 5000}))
    assert "OTA" in detect.identify(f)["typ"]
    out = detect.extract_archive(f, tmp_path / "x")
    assert any(p.stem == "boot" and p.read_bytes()[:5000] == b"Q" * 5000 for p in out)


def test_detect_plain_zip(tmp_path):
    f = tmp_path / "fw.zip"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("images/boot.img", b"ANDROID!" + b"0" * 100)
        z.writestr("flash_all.sh", "fastboot flash boot images/boot.img\n")
    assert detect.identify(f)
    out = detect.extract_archive(f, tmp_path / "x")
    assert any(p.name == "boot.img" for p in out)


def test_detect_types(tmp_path):
    f = tmp_path / "x.pac"
    f.write_bytes(pac.build_pac([("BOOT", "boot.img", b"B" * 10, 0)]))
    assert "pac" in str(detect.identify(f)).lower()
    m = detect.parse_ota_metadata("ota-type=AB\npre-device=a52q\n")
    assert m.get("pre-device") == "a52q" or "a52q" in str(m)
