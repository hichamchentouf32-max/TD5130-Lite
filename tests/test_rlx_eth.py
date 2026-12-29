from pathlib import Path
import tempfile
import unittest

from scripts.inspect_rlx_eth import validate, ON, OFF
from scripts.rlx_eth_diag import stage


class WiredDiagnostic(unittest.TestCase):
    enabled = set(ON) | {"CPU_RLX5181", "CPU_BIG_ENDIAN", "BLK_DEV_INITRD"}

    def test_strict_profile(self):
        validate(self.enabled, {"cache": 61, "ll": 0})

    def test_missing_core(self):
        for name in self.enabled:
            with self.assertRaises(ValueError):
                validate(self.enabled - {name}, {})

    def test_unknown_board_features(self):
        for name in OFF + ["CPU_HAS_ULS", "CPU_HAS_LLSC", "CPU_HAS_SYNC",
                           "HAVE_EFFICIENT_UNALIGNED_ACCESS"]:
            with self.assertRaises(ValueError):
                validate(self.enabled | {name}, {})

    def test_kernel_opcodes(self):
        for name in ("lwl", "lwr", "swl", "swr", "ll", "sc", "lld", "scd", "sync"):
            with self.assertRaises(ValueError):
                validate(self.enabled, {name: 1})

    def test_wrong_tree(self):
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory)
            (tree / ".config").write_text("CONFIG_NET=y")
            with self.assertRaisesRegex(ValueError, "fresh"):
                stage(tree)

    def test_both_masks_and_port_guard(self):
        from scripts.rlx_eth_diag import compare_filters
        old = ("rule2->srcFilterIpAddrMask_ != rule2->srcFilterIpAddrMask_\n"
               "rule2->dstFilterIpAddrMask_ != rule2->dstFilterIpAddrMask_\n"
               "rule1->dstFilterIgnoreL4_==0 && rule1->dstFilterIgnoreL4_==0")
        fixed = compare_filters(old)
        for side in ("src", "dst"):
            self.assertIn(f"rule1->{side}FilterIpAddrMask_ != rule2->{side}FilterIpAddrMask_", fixed)
        self.assertIn("rule1->dstFilterIgnoreL4_==0 && rule1->dstFilterIgnoreL3L4_==0", fixed)
        for drift in (old + old, fixed, old.splitlines()[0]):
            with self.assertRaises(ValueError):
                compare_filters(drift)

    def test_reject_unreviewed_host_header(self):
        from scripts.check_rlx_byteorder import check
        with tempfile.TemporaryDirectory() as directory:
            tree = Path(directory)
            file = tree / "include/linux/unaligned/be_byteshift.h"
            file.parent.mkdir(parents=True)
            file.write_text("changed")
            with self.assertRaisesRegex(ValueError, "unreviewed"):
                check(tree)

    def test_link_report(self):
        import json
        from scripts.inspect_rlx_eth import REQUIRED
        path = Path(__file__).resolve().parents[1] / "research/RLX_ETHERNET.json"
        report = json.loads(path.read_text())
        self.assertEqual(set(report["network_functions"]), REQUIRED)
        self.assertEqual(sum(map(len, report["network_relocations"].values())), 10)
        self.assertTrue(report["selected_options"]["NET"])
        self.assertFalse(report["selected_options"]["MTD"])
        self.assertFalse(report["undefined"])
        for key in ("boot_verified", "flash_allowed", "phy_verified",
                    "packets_verified", "ethernet_recovery_verified"):
            self.assertFalse(report[key])
        validate(self.enabled, report["disassembly_counts"])
