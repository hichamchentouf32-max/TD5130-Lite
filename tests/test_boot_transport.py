import unittest
from scripts.inspect_boot_identity import inspect
from scripts.rlx_diag_cmdline import adapt, REQUIRED


class TransportTests(unittest.TestCase):
    def hints(self, raw):
        result = inspect(raw, {"prid_constants": {}})
        self.assertFalse(result["flash_allowed"])
        h = result["pre_kernel_hints"]
        self.assertFalse(h["ethernet_recovery_verified"] or h["ram_boot_verified"]
                         or h["transfer_allowed"])
        return h["first_matching_lines"]

    def test_server_is_not_ram_boot(self):
        self.assertEqual(self.hints(b"TFTP server ready\r\n"), {"tftp_server": 1})

    def test_client_and_timeout(self):
        raw = b"TFTP from server private\nTFTP timeout\n"
        self.assertEqual(self.hints(raw), {"tftp_client": 1, "tftp_error": 2})

    def test_kernel_boundary(self):
        raw = b"[ 0.0] Linux version 2.6.30.9 (host)\nTFTP server running"
        self.assertEqual(self.hints(raw), {})

    def test_noise(self):
        self.assertEqual(self.hints(b"TFTP disabled\nNo boot from RAM\nSSID=TFTP server ready\xff"), {})

    def test_separate_signals(self):
        self.assertEqual(self.hints(b"1. Boot from RAM\nWriting image to flash...\n"),
                         {"ram_boot_option": 1, "flash_operation": 2})

    def test_source_guard(self):
        with self.assertRaisesRegex(ValueError, "prom.c"):
            adapt(b"unknown", "\n".join(REQUIRED))

    def test_configuration_guard(self):
        for option in REQUIRED:
            with self.assertRaisesRegex(ValueError, "configuration"):
                adapt(b"", "\n".join(REQUIRED - {option}))
