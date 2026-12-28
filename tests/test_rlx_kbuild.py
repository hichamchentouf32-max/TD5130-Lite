import tempfile
import unittest
from pathlib import Path

from scripts.rlx_kbuild import cfg, layout, ME_SHA, MIN_OFF, prepare, substitute


class KbuildPreparation(unittest.TestCase):
    root = cfg.PINNED[ME_SHA] + "/"

    def test_only_sources(self):
        self.assertEqual(layout(self.root + "kernel/time.c"), Path("linux/kernel/time.c"))
        for path in ("drivers/product/product.o", "drivers/mtd/mtd.lib", "kernel/a.cmd",
                     "init/built-in.a", "include/config/auto.conf", "x.ko", "x.bin"):
            self.assertIsNone(layout(self.root + path))

    def test_shared_header_boundary(self):
        prefix = self.root.split("/kernel/")[0] + "/include/"
        self.assertEqual(layout(prefix + "flash_layout_kernel.h"), Path("include/flash_layout_kernel.h"))
        self.assertIsNone(layout(prefix + "../other.h"))
        self.assertIsNone(layout(prefix + "bin/tool"))
        for tail in ("../file", "/tmp/file", "fs/../../bad"):
            with self.assertRaises(ValueError):
                layout(self.root + tail)

    def test_wrong_archive_and_reuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "wrong"
            source.write_bytes(b"unrecognized")
            dest = Path(tmp) / "fresh"
            with self.assertRaisesRegex(ValueError, "digest"):
                prepare(source, dest, True)
            with self.assertRaises(FileExistsError):
                prepare(source, dest, True)

    def test_checked_edits(self):
        self.assertEqual(substitute("abc", "b", "o"), "aoc")
        for text in ("xx", "bb"):
            with self.assertRaises(ValueError):
                substitute(text, "b", "o")

    def test_minimal_excludes_unverified_devices(self):
        self.assertTrue({"NET", "MTD", "BLOCK", "PCI", "RTL8192CD", "RTL867X_NETLOG",
                         "IRQ_VEC", "DEV_xDSL"} <= set(MIN_OFF))

    def test_makefile_lib_is_build_text(self):
        self.assertEqual(layout(self.root + "scripts/Makefile.lib"), Path("linux/scripts/Makefile.lib"))
        self.assertIsNone(layout(self.root + "drivers/mtd/mtd.lib"))

    def test_optional_guards(self):
        from scripts.rlx_kbuild import gate_optional_sources
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp)
            net = tree / "drivers/net/Makefile"
            asm = tree / "arch/rlx/kernel/genex.S"
            for p in [net, asm]:
                p.parent.mkdir(parents=True)
            net.write_text("obj-y += ethctl_implement.o\n")
            asm.write_text("NESTED(rlx_vec_dispatch, PT_SIZE, sp)\n    END(rlx_vec_dispatch)\n")
            gate_optional_sources(tree)
            self.assertIn("obj-$(CONFIG_NET)", net.read_text())
            self.assertTrue(asm.read_text().startswith("#ifdef CONFIG_IRQ_VEC\n"))
            self.assertTrue(asm.read_text().endswith("#endif\n"))

    def test_scan_only_executable_sections(self):
        import struct
        from scripts.inspect_rlx_kernel import scan_sections
        buf = bytearray(148)
        struct.pack_into(">I", buf, 32, 52)
        struct.pack_into(">HH", buf, 46, 40, 2)
        struct.pack_into(">10I", buf, 52, 0, 1, 6, 0, 132, 12, 0, 0, 4, 0)
        struct.pack_into(">10I", buf, 92, 0, 1, 3, 0, 144, 4, 0, 0, 4, 0)
        struct.pack_into(">4I", buf, 132, 0x22 << 26, 0x2f << 26, 0xf, 0x26 << 26)
        self.assertEqual(scan_sections(buf), (3, {"lwl": 1, "cache": 1, "sync": 1}))
        with self.assertRaises(ValueError):
            scan_sections(buf[:140])

    def test_link_evidence(self):
        import json
        root = Path(__file__).resolve().parents[1]
        r = json.loads((root / "research/RLX_KBUILD_MINIMAL.json").read_text())
        initial, gzip = r["initial_minimal"], r["gzip_minimal"]
        for build in (initial, gzip):
            self.assertEqual(build["expected_reference_sha256"], ME_SHA)
            self.assertEqual(build["undefined"], [])
            self.assertFalse(build["boot_verified"] or build["flash_allowed"])
            self.assertTrue(build["selected_options"]["SERIAL_8250_CONSOLE"])
            self.assertFalse(any(build["selected_options"][k] for k in ("NET", "PCI", "MTD", "IRQ_VEC")))
        def excluded(report):
            return sum(n for k, n in report["disassembly_counts"].items() if k != "cache")
        self.assertEqual(excluded(initial), 10)
        self.assertEqual(excluded(gzip), 0)
        self.assertTrue(gzip["selected_options"]["RD_GZIP"])
        self.assertFalse(gzip["selected_options"]["RD_LZMA"] or gzip["selected_options"]["RD_BZIP2"])
