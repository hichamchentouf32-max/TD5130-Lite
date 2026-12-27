import io
import tarfile
import tempfile
import unittest
from pathlib import Path

from scripts.audit_vendor_reference import category, findings, inventory, kernel_version


class VendorReferenceTests(unittest.TestCase):
    def test_kernel_version(self):
        self.assertEqual(kernel_version("VERSION = 2\nPATCHLEVEL = 6\nSUBLEVEL = 30\nEXTRAVERSION = -rtl\n"),
                         "2.6.30-rtl")
        self.assertIsNone(kernel_version("VERSION = 2\nVERSION = 3\nPATCHLEVEL = 6\nSUBLEVEL = 30\n"))

    def test_path_selection_and_traversal(self):
        self.assertEqual(category("sdk/linux-2.6.30/Makefile"), "kernel_makefile")
        self.assertEqual(category("sdk/drivers/rtl8192cd/8192cd_osdep.c"), "wireless_driver")
        self.assertIsNone(category("../linux-2.6.30/Makefile"))
        self.assertIsNone(category("/linux-2.6.30/Makefile"))

    def test_lexical_matches_not_chip_binding(self):
        result = findings("wireless_driver", b"#ifdef CONFIG_RTL8672\n/* RTL8188RE */\nvirt_to_bus(p);\nKSEG1ADDR(p);")
        self.assertEqual(result["chip_tokens"], ["rtl8188re"])
        self.assertEqual(result["platform_symbols"], ["CONFIG_RTL8672"])
        self.assertEqual(result["dma_symbols"], ["KSEG1ADDR", "virt_to_bus"])

    def test_config_explicit_vs_reference(self):
        result = findings("configuration", b"CONFIG_RTL8672=y\n# CONFIG_CPU_LITTLE_ENDIAN is not set\nCONFIG_CPU_RLX5181=y\n")
        self.assertEqual(result["config_settings"], {"CONFIG_RTL8672": "y", "CONFIG_CPU_LITTLE_ENDIAN": "n", "CONFIG_CPU_RLX5181": "y"})
        self.assertEqual(findings("configuration", b"# CONFIG_RTL8672 is not set\nCONFIG_RTL8672=y\n")["config_settings"]["CONFIG_RTL8672"], "conflicting")

    def test_squashfs_versions(self):
        result = findings("filesystem_header", b"#define SQUASHFS_MAJOR 4\n#define SQUASHFS_MINOR 0\n")
        self.assertEqual(result["squashfs_version"], {"major": 4, "minor": 0})

    def test_tar_inventory_ignores_links_and_never_authorizes_flash(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reference.tar"
            with tarfile.open(path, "w") as tar:
                data = b"VERSION=2\nPATCHLEVEL=6\nSUBLEVEL=30\n"
                file = tarfile.TarInfo("sdk/linux-2.6.30/Makefile")
                file.size = len(data)
                tar.addfile(file, io.BytesIO(data))
                link = tarfile.TarInfo("sdk/8192cd_osdep.c")
                link.type = tarfile.SYMTYPE
                link.linkname = "/etc/passwd"
                tar.addfile(link)
            report = inventory(path)
            self.assertEqual(len(report["evidence"]), 1)
            self.assertEqual(report["evidence"][0]["kernel_version"], "2.6.30")
            self.assertFalse(report["flash_allowed"])
            self.assertFalse(report["wifi_binding_verified"])

    def test_duplicate_selected_member_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reference.tar"
            with tarfile.open(path, "w") as tar:
                for _ in range(2):
                    name = tarfile.TarInfo("sdk/linux/Makefile")
                    tar.addfile(name, io.BytesIO(b""))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                inventory(path)

    def test_registered_compression_table_ignores_unsupported_entries(self):
        sample = b"""static const struct squashfs_decompressor *decompressor[] = {
            &squashfs_zlib_comp_ops,
#ifdef CONFIG_SQUASHFS_LZMA
            &squashfs_lzma_comp_ops,
#else
            &squashfs_lzma_unsupported_comp_ops,
#endif
            &squashfs_lzo_unsupported_comp_ops,
        };"""
        result = findings("filesystem_decompressors", sample)
        self.assertEqual(result["registered_decompressor_tokens"], ["lzma", "zlib"])
        self.assertTrue(result["lzma_config_guard"])

    def test_pci_table_not_inferred_from_other_literals(self):
        sample = b"""int unrelated = 0x1234;
static struct pci_device_id rtl8192cd_pci_tbl[] = {
    { PCI_VENDOR_ID_REALTEK, 0x8176, 0 },
    { PCI_VENDOR_ID_REALTEK, 0x8178, 0 },
    { 0 }
};"""
        result = findings("wireless_driver", sample)
        self.assertEqual(result["realtek_pci_device_id_tokens"], ["0x8176", "0x8178"])

    def test_kconfig_declaration_is_not_selected_board(self):
        result = findings("platform", b"config RTL8676\n\tbool \"Realtek RTL8676\"\n# config RTL8672\nconfig ARCH_CPU_RLX5181\n")
        self.assertEqual(result["kconfig_declarations"], ["ARCH_CPU_RLX5181", "RTL8676"])
        self.assertNotIn("config_settings", result)

    def test_compressor_comparison_keeps_mount_gate_closed(self):
        from scripts.audit_vendor_reference import compare_images
        profile = {"squashfs_version": {"major": 4, "minor": 0},
                   "configured_compressor_tokens": ["gzip", "lzma"]}
        results = compare_images(profile, [
            {"major": 4, "minor": 0, "compressor": "gzip"},
            {"major": 4, "minor": 0, "compressor": "xz"},
            {"major": 3, "minor": 1, "compressor": "gzip"}])
        self.assertEqual([x["reference_metadata_match"] for x in results], [True, False, False])
        self.assertTrue(all(not x["reference_mount_verified"] for x in results))

    def test_summary_rejects_incomplete_evidence(self):
        from scripts.audit_vendor_reference import summarize_related_kernel
        with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
            summarize_related_kernel({"evidence": [
                {"kernel_version": "2.6.30.9", "path": "sdk/linux-2.6.30.9/Makefile"}
            ]})
