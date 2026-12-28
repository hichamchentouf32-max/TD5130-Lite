import json
from pathlib import Path
import unittest

from scripts import rlx_vfs_pilot as pilot
from scripts.compare_rlx_repeater import index


class VFSPilot(unittest.TestCase):
    def test_separate_inputs(self):
        self.assertEqual(len(pilot.INPUTS), len(set(pilot.INPUTS)))
        self.assertFalse(set(pilot.INPUTS) & pilot.probe.SOURCES)
        self.assertEqual(len(pilot.INPUTS) - len(pilot.HEADERS), 20)

    def test_pilot_never_accepted_as_matrix(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            index({"scenarios": [dict(flash_hypothesis="4M_FLASH", pci_single_controller=True,
                                       negative_uls_control=False, strict_instruction_gate_passed=True,
                                       partial_link={})]})

    def test_no_implicit_pilot(self):
        with self.assertRaisesRegex(ValueError, "pilot inputs"):
            pilot.probe.audit(None, None, None, True, pilot_inputs=pilot.INPUTS)
        with self.assertRaisesRegex(ValueError, "pilot inputs"):
            pilot.probe.audit(None, None, None, False, pilot=lambda *_: None)

    def test_cumulative_results(self):
        root = Path(__file__).resolve().parents[1] / "research"
        result = json.loads((root / "RLX_VFS_PILOT.json").read_text())
        self.assertFalse(result["full_matrix"] or result["flash_allowed"] or result["bootable"])
        self.assertEqual(result["source_sha256"], pilot.probe.ME_SHA)
        self.assertEqual((result["flash_hypothesis"], result["pci"]), ("4M_FLASH", True))
        reference = json.loads((root / "RLX_REPEATER_LINK.json").read_text())
        prior = next(p["final_missing"] for p in reference["profiles"]
                     if p["flash_hypothesis"] == "4M_FLASH" and p["pci_single_controller"])
        self.assertEqual(result["sysfs_missing"], prior)
        total = 0
        self.assertEqual(len(result["stages"]), len(pilot.GROUPS))
        for row, (stage, names, _) in zip(result["stages"], pilot.GROUPS):
            total += len(pilot.sources(names))
            self.assertEqual((row["stage"], row["cumulative_sources"]), (stage, total))
            self.assertFalse(set(row["resolved"]) & set(row["introduced"]))
            self.assertEqual(prior - len(row["resolved"]) + len(row["introduced"]), row["missing"])
            self.assertEqual(bool(row["link_exit"]), bool(row["missing"]))
            prior = row["missing"]
