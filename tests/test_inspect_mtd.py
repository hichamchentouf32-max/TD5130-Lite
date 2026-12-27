import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from scripts.inspect_mtd import MAX_CAPTURE_BYTES, inspect_capture, main

HEADER = b'dev:    size   erasesize  name\n'
SAMPLE = HEADER + (
    b'mtd0: 00400000 00010000 "all"\n'
    b'mtd1: 00300000 00010000 "firmware"\n'
    b'mtd2: 00010000 00010000 "config"\n'
)


class MtdTests(unittest.TestCase):
    def test_geometry_and_hash(self):
        report = inspect_capture(SAMPLE)
        self.assertEqual(report["entries"][1]["size_bytes"], 3145728)
        self.assertEqual(report["capture_sha256"], hashlib.sha256(SAMPLE).hexdigest())
        self.assertIsNone(report["candidate_size_comparison"])

    def test_overlapping_aliases_not_summed_or_authorized(self):
        report = inspect_capture(SAMPLE, "mtd1", 3145728)
        self.assertIsNone(report["physical_flash_bytes"])
        self.assertIsNone(report["writable_partition_bytes"])
        self.assertFalse(report["partition_offsets_verified"])
        self.assertFalse(report["flash_allowed"])
        self.assertTrue(report["candidate_size_comparison"]["within_reported_size_and_project_goal"])

    def test_exact_size_and_goal(self):
        for device, size, expected in (("mtd1", 3145728, True),
                                       ("mtd1", 3145729, False),
                                       ("mtd0", 3145729, False),
                                       ("mtd2", 65537, False)):
            with self.subTest(device=device, size=size):
                result = inspect_capture(SAMPLE, device, size)
                self.assertEqual(result["candidate_size_comparison"]["within_reported_size_and_project_goal"], expected)
                self.assertFalse(result["flash_allowed"])

    def test_erase_rounding_not_hidden(self):
        sample = HEADER + b'mtd3: 00011000 00010000 "odd"\n'
        report = inspect_capture(sample, "mtd3", 65537)
        self.assertFalse(report["entries"][0]["size_erase_aligned"])
        comp = report["candidate_size_comparison"]
        self.assertEqual(comp["erase_rounded_bytes"], 131072)
        self.assertTrue(comp["within_reported_size_and_project_goal"])
        self.assertFalse(comp["erase_rounded_within_reported_size"])

    def test_duplicate_device(self):
        with self.assertRaises(ValueError):
            inspect_capture(SAMPLE + b'mtd1: 00010000 00010000 "dup"\n')

    def test_duplicate_names_permitted(self):
        report = inspect_capture(SAMPLE + b'mtd3: 00010000 00010000 "config"\n')
        self.assertEqual(len(report["entries"]), 4)
        self.assertFalse(report["flash_allowed"])

    def test_invalid_geometry(self):
        for row in (b'mtd0: 00000000 00010000 "bad"\n',
                    b'mtd0: 00010000 00000000 "bad"\n',
                    b'mtd0: 00001000 00010000 "bad"\n'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                inspect_capture(HEADER + row)

    def test_truncated_and_malformed_captures(self):
        for raw in (b'', HEADER, b'other\n', SAMPLE + b'mtd3: 1000',
                    SAMPLE + b'noise\n', SAMPLE + b'\xff', b'a' * (MAX_CAPTURE_BYTES + 1)):
            with self.subTest(raw=raw[:40]), self.assertRaises(ValueError):
                inspect_capture(raw)

    def test_candidate_validation(self):
        for candidate, size in (("mtd9", 1), ("mtd1", 0), ("mtd1", -1),
                                ("mtd1", True), ("mtd1", None), (None, 1)):
            with self.subTest(candidate=candidate, size=size), self.assertRaises(ValueError):
                inspect_capture(SAMPLE, candidate, size)

    def test_crlf(self):
        self.assertEqual(len(inspect_capture(SAMPLE.replace(b'\n', b'\r\n'))["entries"]), 3)

    def test_cli_valid_and_invalid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mtd.txt"
            path.write_bytes(SAMPLE)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(main([str(path)]), 0)
            self.assertFalse(json.loads(output.getvalue())["flash_allowed"])
            path.write_bytes(b'invalid')
            output = io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exit_status:
                    main([str(path)])
            self.assertEqual(exit_status.exception.code, 2)
            self.assertEqual(output.getvalue(), "")

    def test_cli_rejects_directory(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exit_status:
                main([tmp])
            self.assertEqual(exit_status.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
