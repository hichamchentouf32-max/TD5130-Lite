import tempfile
import unittest
from pathlib import Path

from scripts.audit_rlx_config import (CORE_REQUIRED, FLASH, audit, normalize_kconfig,
                                      strict_issues)


class RLXConfigTests(unittest.TestCase):
    def valid(self, flash):
        return dict(CORE_REQUIRED, **{key: "y" if key == flash else "n" for key in FLASH})

    def test_4m_and_8m_hypotheses(self):
        for flash in ("4M_FLASH", "8M_FLASH"):
            self.assertEqual(strict_issues(self.valid(flash), flash), [])

    def test_rle0412_cannot_select_5181_profile(self):
        s = self.valid("4M_FLASH")
        s["RLE0412"] = "y"
        self.assertIn("RLE0412", strict_issues(s, "4M_FLASH"))

    def test_multiple_cpu_flags_rejected(self):
        s = self.valid("4M_FLASH")
        s["CPU_RLX5281"] = "y"
        self.assertIn("CPU_RLX5281", strict_issues(s, "4M_FLASH"))

    def test_uls_both_flags_rejected(self):
        s = self.valid("4M_FLASH")
        s["ARCH_CPU_ULS"] = s["CPU_HAS_ULS"] = "y"
        self.assertEqual(set(strict_issues(s, "4M_FLASH")), {"ARCH_CPU_ULS", "CPU_HAS_ULS"})

    def test_sync_llsc_and_dma_gate(self):
        s = self.valid("4M_FLASH")
        s.update(CPU_HAS_SYNC="y", CPU_HAS_LLSC="y", DMA_NONCOHERENT="n")
        self.assertEqual(set(strict_issues(s, "4M_FLASH")), {"CPU_HAS_SYNC", "CPU_HAS_LLSC", "DMA_NONCOHERENT"})

    def test_no_flash_capacity_inference(self):
        s = self.valid("4M_FLASH")
        self.assertEqual(set(strict_issues(s, "8M_FLASH")), {"4M_FLASH", "8M_FLASH"})
        with self.assertRaises(ValueError):
            strict_issues(s, "16M_FLASH")

    def test_missing_symbol_rejected(self):
        s = self.valid("4M_FLASH")
        del s["CPU_BIG_ENDIAN"]
        self.assertIn("CPU_BIG_ENDIAN", strict_issues(s, "4M_FLASH"))

    def test_parser_normalization_exact(self):
        original = b'tristate "Fintek F75375S/SP and F75373";'
        self.assertEqual(normalize_kconfig("drivers/hwmon/Kconfig", original),
                         (original[:-1], True))
        with self.assertRaises(ValueError):
            normalize_kconfig("drivers/hwmon/Kconfig", b'anything else')

    def test_shell_macro_rejected(self):
        with self.assertRaises(ValueError):
            normalize_kconfig("Kconfig", b'$(shell, echo x)')
        with self.assertRaises(ValueError):
            normalize_kconfig("lib/Kconfig.debug", b'$(INSTALL_HDR_PATH) $(shell, echo x)')

    def test_unrecognized_archive_cannot_enter_parser(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "untrusted.tar"
            path.write_bytes(b"not a pinned archive")
            with self.assertRaisesRegex(ValueError, "unrecognized archive hash"):
                audit(path)
