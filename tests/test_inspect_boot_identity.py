import unittest
from scripts.inspect_boot_identity import inspect, MAX_CAPTURE

REF = {"prid_constants": {"RLX5181": 52992, "RLX5281": 56321, "RLX4281": 56322}}


class BootIdentityTests(unittest.TestCase):
    def test_fixed_label_not_hardware_identity(self):
        r = inspect(b"system type : RTL8672\n", REF)
        self.assertEqual(r["system_labels"], ["RTL8672"])
        self.assertIsNone(r["actual_soc"])
        self.assertFalse(r["system_label_is_chip_proof"])

    def test_prid_hex_decimal_agree(self):
        r = inspect(b"[ 0.000] CPU revision is: 0000cf00\ncpu model : 52992\n", REF)
        self.assertEqual(r["reference_prid_matches"], ["RLX5181"])
        self.assertFalse(r["conflicting_observations"])
        self.assertFalse(r["physical_cpu_verified"])
        self.assertFalse(r["flash_allowed"])

    def test_different_rlx_ids_not_interchangeable(self):
        r = inspect(b"cpu model : 56322\n", REF)
        self.assertEqual(r["reference_prid_matches"], ["RLX4281"])

    def test_conflicting_prid(self):
        r = inspect(b"CPU revision is: 0000cf00\ncpu model: 56321\n", REF)
        self.assertTrue(r["conflicting_observations"])
        self.assertEqual(r["reference_prid_matches"], [])

    def test_unknown_full_revision_not_masked(self):
        r = inspect(b"CPU revision is: 0001cf00\n", REF)
        self.assertEqual(r["reference_prid_matches"], [])

    def test_whitelisted_output_only(self):
        r = inspect(b"Linux version 2.6.30.9 (user@host)\nSSID: private\nPASSWORD: private\n", REF)
        self.assertEqual(r["kernel_versions"], ["2.6.30.9"])
        self.assertNotIn("private", str(r))
        self.assertNotIn("user@host", str(r))

    def test_multiple_kernel_versions(self):
        r = inspect(b"Linux version 2.6.30.9\nLinux version 2.4.19\n", REF)
        self.assertTrue(r["conflicting_observations"])

    def test_invalid_size_and_revision(self):
        for raw in (b"", b"x" * (MAX_CAPTURE+1), b"cpu model: 9999999999\n"):
            with self.assertRaises(ValueError):
                inspect(raw, REF)
