import json
import unittest
from pathlib import Path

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
            self.assertEqual(p["objects"], 135 if key[1] else 127)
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
