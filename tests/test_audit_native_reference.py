import unittest

from scripts.audit_native_reference import (
    SQUASHFS_MAGIC, SUPERBLOCK, assess, inspect_superblock, reference_profile,
)

MAKE = "VERSION = 2\nPATCHLEVEL = 4\nSUBLEVEL = 19\nEXTRAVERSION = -uc1\n"
CONFIG = "\n".join((
    "CONFIG_RTL8671=y", "CONFIG_RTL8672=y", "CONFIG_CPU_RLX5181=y",
    "# CONFIG_CPU_RLX4181 is not set", "# CONFIG_CPU_LX5280 is not set",
    "# CONFIG_CPU_LITTLE_ENDIAN is not set", "CONFIG_RTL8672_SPI_FLASH=y",
    "CONFIG_SQUASHFS=y", "CONFIG_SQUASHFS_LZMA=y",
))
HEADER = "#define SQUASHFS_MAJOR 2\n#define SQUASHFS_MINOR 1\n"


def superblock(**overrides):
    fields = dict(magic=SQUASHFS_MAGIC, inodes=12, timestamp=0, block=131072,
                  fragments=1, compressor=4, log=17, flags=0, ids=1,
                  major=4, minor=0, root=0, used=9500)
    fields.update(overrides)
    return SUPERBLOCK.pack(*fields.values(), *([0] * 6))


class ReferenceAuditTests(unittest.TestCase):
    def test_historical_profile(self):
        p = reference_profile(MAKE, CONFIG, HEADER)
        self.assertEqual(p["kernel_version"], "2.4.19-uc1")
        self.assertEqual(p["cpu_selection"], "RLX5181")
        self.assertTrue(p["rtl8671_also_enabled"])
        self.assertEqual((p["squashfs_major"], p["squashfs_minor"]), (2, 1))

    def test_both_compression_modes_mismatch(self):
        p = reference_profile(MAKE, CONFIG, HEADER)
        rows = [inspect_superblock(superblock(compressor=c), 12288) for c in (1, 4)]
        result = assess(p, rows)
        self.assertEqual([r["compressor"] for r in result["image_checks"]], ["gzip", "xz"])
        self.assertTrue(all(not r["same_major_as_reference"] for r in result["image_checks"]))
        self.assertFalse(result["actual_board_verified"])
        self.assertFalse(result["flash_allowed"])

    def test_reference_rejects_ambiguous_or_missing_config(self):
        for c in (CONFIG.replace("CONFIG_CPU_RLX5181=y", "CONFIG_CPU_RLX5181=n"),
                  CONFIG + "\nCONFIG_RTL8672=y", CONFIG.replace("CONFIG_RTL8672=y", "CONFIG_RTL8672=n"),
                  CONFIG.replace("# CONFIG_CPU_LX5280 is not set", "CONFIG_CPU_LX5280=y"),
                  CONFIG.replace("CONFIG_SQUASHFS=y", "CONFIG_SQUASHFS=n")):
            with self.subTest(config=c), self.assertRaises(ValueError):
                reference_profile(MAKE, c, HEADER)

    def test_reference_rejects_invalid_source_metadata(self):
        for make, header in ((MAKE + "VERSION = 2\n", HEADER), (MAKE, ""),
                             (MAKE, HEADER + "#define SQUASHFS_MAJOR 2\n")):
            with self.subTest(make=make, header=header), self.assertRaises(ValueError):
                reference_profile(make, CONFIG, header)

    def test_superblock_rejects_bad_inputs(self):
        for changes in (dict(magic=0), dict(major=2), dict(minor=1), dict(inodes=0),
                        dict(block=100), dict(log=99), dict(used=13000),
                        dict(used=95), dict(compressor=99)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                inspect_superblock(superblock(**changes), 12288)

    def test_truncation(self):
        with self.assertRaises(ValueError):
            inspect_superblock(superblock()[:-1], 12288)
        with self.assertRaises(ValueError):
            inspect_superblock(superblock(), 90)

    def test_same_version_never_proves_mount(self):
        p = reference_profile(MAKE, CONFIG, HEADER.replace("MAJOR 2", "MAJOR 4"))
        result = assess(p, [inspect_superblock(superblock(), 12288)])
        self.assertTrue(result["image_checks"][0]["same_major_as_reference"])
        self.assertFalse(result["image_checks"][0]["reference_mount_verified"])


if __name__ == "__main__":
    unittest.main()
