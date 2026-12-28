import json
import unittest
from pathlib import Path

from scripts.rlx_link import time_header
from scripts.compare_rlx_repeater import PROFILES, REMOVED, compare, index


class RepeaterComparison(unittest.TestCase):
    root = Path(__file__).resolve().parents[1] / "research"

    def setUp(self):
        self.base = json.loads((self.root / "RLX_OBJECT_PROBE.json").read_text())

    def test_profiles(self):
        r = json.loads((self.root / "RLX_REPEATER_LINK.json").read_text())
        self.assertFalse(r["bootable"] or r["flash_allowed"])
        self.assertEqual(set(r["dsl_dependencies_removed"]), REMOVED)
        profiles = index(self.base)
        self.assertEqual(len(r["profiles"]), 4)
        self.assertEqual({(p["flash_hypothesis"], p["pci_single_controller"]) for p in r["profiles"]}, PROFILES)
        for p in r["profiles"]:
            key = p["flash_hypothesis"], p["pci_single_controller"]
            old = set(profiles[key]["extensions"]["runtime"]["final_link"]["undefined_references"])
            self.assertEqual(len(old), p["reference_missing"])
            self.assertTrue(REMOVED <= old)
            pending = old - REMOVED
            self.assertEqual(len(pending), p["without_dsl_missing"])
            self.assertTrue(set(p["resolved"]) <= pending)
            self.assertFalse(set(p["introduced"]) & old)
            self.assertEqual(len(pending - set(p["resolved"]) | set(p["introduced"])), p["final_missing"])
            self.assertLess(p["final_missing"], len(pending))
            self.assertEqual(p["objects"], 160 if key[1] else 152)
            final = pending - set(p["resolved"]) | set(p["introduced"])
            removed = set(p["services_resolved"])
            introduced = set(p["services_introduced"])
            self.assertTrue({"panic", "tick_init", "seq_read", "call_rcu"} <= removed)
            self.assertFalse(final & removed)
            self.assertTrue(introduced <= final)
            self.assertEqual(len((final - introduced) | removed), p["foundation_missing"])
            self.assertLess(len(final), p["foundation_missing"])
            self.assertFalse(p["image_retained"])
            self.assertNotEqual(p["link_exit_code"], 0)

    def test_duplicate(self):
        self.base["scenarios"].append(self.base["scenarios"][0])
        with self.assertRaises(ValueError):
            index(self.base)

    def test_control(self):
        next(s for s in self.base["scenarios"] if s["negative_uls_control"])["strict_instruction_gate_passed"] = True
        with self.assertRaises(ValueError):
            index(self.base)

    def test_different_compiler(self):
        with self.assertRaises(ValueError):
            compare(self.base, dict(self.base, compiler="other"))


class TimeConstants(unittest.TestCase):
    config = "#define CONFIG_HZ 100\n" + "".join(
        f"#define CONFIG_{name} 1\n" for name in
        ("CLASSIC_RCU", "RWSEM_GENERIC_SPINLOCK", "GENERIC_CLOCKEVENTS", "PROC_FS"))
    table = "], 100 => [" + ",".join(str(n) for n in range(1, 21)) + ",]"

    def test_order_and_types(self):
        header = time_header(self.table, self.config)
        self.assertEqual(header.count("#define "), 20)
        self.assertIn("#define HZ_TO_MSEC_MUL32 U64_C(1)\n", header)
        self.assertIn("#define MSEC_TO_HZ_SHR32 8\n", header)
        self.assertIn("#define USEC_TO_HZ_DEN U64_C(20)\n", header)

    def test_bad_rows(self):
        for bad in ("", self.table * 2, self.table.replace("20,", ""), self.table.replace("20,", "expr,")):
            with self.assertRaises(ValueError):
                time_header(bad, self.config)

    def test_config_mismatch(self):
        for name in ("100", "CLASSIC_RCU", "PROC_FS", "GENERIC_CLOCKEVENTS", "RWSEM_GENERIC_SPINLOCK"):
            with self.assertRaises(ValueError):
                time_header(self.table, self.config.replace(name, "OTHER"))
