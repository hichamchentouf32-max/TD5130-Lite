import json
import unittest
from pathlib import Path

from scripts.identify_board import identify

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "hardware/board_profiles.json").read_text())


class BoardIdentityTests(unittest.TestCase):
    def check(self, observations, state, profiles):
        result = identify(observations, CATALOG)
        self.assertEqual(result["state"], state)
        self.assertEqual(result["candidate_profiles"], profiles)
        self.assertFalse(result["board_verified"])
        self.assertFalse(result["flash_allowed"])
        return result

    def test_no_evidence(self):
        self.check({}, "ambiguous", ["td5130-4m", "td5130-8m", "td5136-8m"])

    def test_shared_pcb_does_not_identify_model(self):
        self.check({"pcb_label": "TD5130/TD5136"}, "ambiguous",
                   ["td5130-4m", "td5130-8m", "td5136-8m"])

    def test_current_photos(self):
        obs = json.loads((ROOT / "hardware/observed_board.json").read_text())
        result = self.check(obs, "ambiguous", ["td5130-4m", "td5130-8m"])
        self.assertEqual(result["missing_observations"], ["soc", "wifi", "flash_bytes", "ram_bytes"])

    def test_radio_does_not_disambiguate_td5130_flash(self):
        self.check({"wifi": "rtl8188re-gr"}, "ambiguous", ["td5130-4m", "td5130-8m"])

    def test_eight_mebibytes_alone_not_enough(self):
        self.check({"flash_bytes": 8388608}, "ambiguous", ["td5130-8m", "td5136-8m"])

    def test_model_and_capacity_partial(self):
        self.check({"model_label": "TD5130", "flash_bytes": 4194304},
                   "partial_match", ["td5130-4m"])

    def test_conflicting_model_and_wifi(self):
        result = self.check({"model_label": "TD5130", "wifi": "RTL8192CE"},
                            "conflict_or_unknown_variant", [])
        self.assertIn("wifi", result["excluded_profiles"]["td5130-4m"])

    def test_unknown_soc(self):
        self.check({"soc": "RTL8676"}, "conflict_or_unknown_variant", [])

    def test_complete_match_is_not_flash_authorization(self):
        result = self.check({"model_label": "td5130", "soc": "rtl8672-vk",
                             "wifi": "rtl8188re-gr", "flash_bytes": 8388608,
                             "ram_bytes": 33554432},
                            "documented_profile_match", ["td5130-8m"])
        self.assertTrue(result["profile_match"])
        self.assertEqual(result["missing_observations"], [])

    def test_invalid_input(self):
        for obs in ([], {"flash_bytes": True}, {"flash_bytes": "4MB"},
                    {"ram_bytes": 0}, {"wifi": ""}, {"board_verified": True}):
            with self.subTest(obs=obs), self.assertRaises(ValueError):
                identify(obs, CATALOG)

    def test_target_still_fail_closed(self):
        t = json.loads((ROOT / "hardware/target.json").read_text())
        self.assertTrue(t["model_label_verified"])
        self.assertFalse(t["board_verified"])
        self.assertFalse(t["flash_allowed"])
        self.assertIsNone(t["actual_flash_bytes"])
        self.assertIsNone(t["writable_partition_bytes"])


if __name__ == "__main__":
    unittest.main()
