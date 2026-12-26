from gsm_toolkit.android import apps, device_info


def test_battery():
    r = device_info.parse_battery("Current Battery Service state:\n  AC powered: false\n  USB powered: true\n"
                                  "  level: 87\n  scale: 100\n  temperature: 291\n  voltage: 4123\n  health: 2\n")
    assert r["poziom_%"] == 87 and r["temperatura_C"] == 29.1


def test_meminfo_df():
    m = device_info.parse_meminfo("MemTotal:        5860000 kB\nMemAvailable:    2000000 kB\n")
    assert m["MemTotal"] == 5860000 * 1024
    d = device_info.parse_df("Filesystem 1K-blocks Used Available Use% Mounted on\n"
                             "/dev/block/dm-5 115000000 40000000 75000000 35% /data\n")
    assert d and "/data" in str(d)


def test_screen():
    assert device_info.parse_wm_size("Physical size: 1080x2400") == "1080x2400"
    assert device_info.parse_wm_density("Physical density: 420") == "420"


def test_imei_parse_and_luhn():
    out = ("Result: Parcel(\n  0x00000000: 00000000 0000000f 00350033 00340030 '........3.5.0.4.'\n"
           "  0x00000010: 00300035 00320037 00340036 00310035 '5.0.7.2.6.4.5.1.'\n"
           "  0x00000020: 00350036 00000038                   '6.5.8...        ')")
    s = device_info.parse_service_call_string(out)
    assert s.startswith("35045072645165")
    assert device_info.luhn_ok("490154203237518")
    assert not device_info.luhn_ok("490154203237519")


def test_partitions_byname():
    r = device_info.parse_partitions_byname("lrwxrwxrwx 1 root root 16 2024-01-01 00:00 boot_a -> /dev/block/sda12\n")
    assert r and r[0]["nazwa"] if "nazwa" in r[0] else r


def test_pm_list_and_filter():
    pk = apps.parse_pm_list("package:/system/app/Foo/Foo.apk=com.android.foo\n"
                            "package:/data/app/~~x/com.example.bar-1/base.apk=com.example.bar\n")
    names = [p.name for p in pk]
    assert names == ["com.android.foo", "com.example.bar"]
    assert [p.name for p in apps.filter_packages(pk, "bar")] == ["com.example.bar"]


def test_dumpsys_package():
    r = apps.parse_dumpsys_package("Packages:\n  Package [com.example.bar] (abc):\n    versionCode=12 minSdk=21\n"
                                   "    versionName=1.2\n    requested permissions:\n      android.permission.CAMERA\n")
    assert "1.2" in str(r)
