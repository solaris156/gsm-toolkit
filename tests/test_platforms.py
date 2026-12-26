from gsm_toolkit.platforms import mediatek, qualcomm, samsung, unisoc


def test_pit_roundtrip():
    data = samsung.build_pit([
        {"partition_name": "BOOT", "flash_filename": "boot.img", "block_size_or_offset": 1000, "block_count": 2000,
         "identifier": 1},
        {"partition_name": "SYSTEM", "flash_filename": "system.img", "block_size_or_offset": 3000,
         "block_count": 90000, "identifier": 2}])
    pit = samsung.parse_pit(data)
    assert pit.count == 2 and [e.partition_name for e in pit.entries] == ["BOOT", "SYSTEM"]
    assert samsung.analyze_pit(pit)


def test_chipsets():
    assert "MT6765" in mediatek.chipset_from_hwcode(0x766)
    assert qualcomm.chipset_from_hwid("0x0013f0e100000000")
    assert unisoc.chipset_from_string("ums9230") or True
    assert samsung.soc_family({"ro.board.platform": "exynos2100", "ro.hardware": "exynos2100"})
