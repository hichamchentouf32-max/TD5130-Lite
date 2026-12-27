import struct
import unittest

from scripts.audit_candidate_elf import audit_elf

EH = 52
PH = 32
ABI = EH + 2 * PH
CODE = 0x100


def fixture():
    data = bytearray(CODE + 16)
    data[:7] = b"\x7fELF\x01\x02\x01"
    struct.pack_into(">HHIIIIIHHHHHH", data, 16, 2, 8, 1, 0x400000,
                     EH, 0, 0x1001, EH, PH, 2, 0, 0, 0)
    struct.pack_into(">IIIIIIII", data, EH, 1, CODE, 0x400000, 0, 16, 32, 5, 0x100)
    struct.pack_into(">IIIIIIII", data, EH + PH, 0x70000003, ABI, 0, 0, 24, 24, 4, 8)
    struct.pack_into(">HBBBBBBIIII", data, ABI, 0, 1, 0, 1, 0, 0, 3, 0, 0, 0, 0)
    return data


class CandidateElfTests(unittest.TestCase):
    def reject_word(self, offset, value, fmt=">I"):
        data = fixture()
        struct.pack_into(fmt, data, offset, value)
        with self.assertRaises(ValueError):
            audit_elf(data)

    def test_expected_candidate_metadata_only(self):
        report = audit_elf(fixture())
        self.assertTrue(report["candidate_metadata_ok"])
        self.assertFalse(report["native_rlx_execution_verified"])
        self.assertFalse(report["flash_allowed"])

    def test_bad_identity(self):
        for index, value in ((0, 0), (4, 2), (5, 1), (6, 0)):
            data = fixture()
            data[index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                audit_elf(data)

    def test_wrong_type_machine_version(self):
        for offset, value, fmt in ((16, 1, ">H"), (18, 62, ">H"), (20, 0, ">I")):
            self.reject_word(offset, value, fmt)

    def test_wrong_architecture_and_abi(self):
        for flags in (0, 0x1021, 0x50001001, 0x02001001, 0x2001):
            self.reject_word(36, flags)

    def test_invalid_program_table(self):
        for offset, value, fmt in ((28, 0, ">I"), (28, 0xfffffff0, ">I"),
                                   (42, 31, ">H"), (44, 0, ">H"), (44, 257, ">H")):
            self.reject_word(offset, value, fmt)

    def test_invalid_entry(self):
        for entry in (0x400001, 0x400010, 0x500000):
            self.reject_word(24, entry)

    def test_dynamic_image(self):
        for kind in (2, 3):
            self.reject_word(EH + PH, kind)

    def test_invalid_load_segment(self):
        for offset, value in ((4, CODE + 1), (8, 0xfffffff0),
                              (16, 33), (20, 15), (24, 4), (28, 3)):
            self.reject_word(EH + offset, value)

    def test_missing_or_malformed_abi(self):
        self.reject_word(EH + PH, 0)
        self.reject_word(EH + PH + 16, 23)

    def test_abi_flags_wrong_profile(self):
        for index, value in ((1, 1), (2, 2), (3, 1), (4, 2),
                             (5, 1), (6, 1), (7, 1), (11, 1), (15, 1)):
            data = fixture()
            data[ABI + index] = value
            with self.subTest(index=index), self.assertRaises(ValueError):
                audit_elf(data)

    def test_truncated_inputs(self):
        data = fixture()
        for cut in (0, 16, 51, 57, 117, 139, CODE + 15):
            with self.subTest(cut=cut), self.assertRaises(ValueError):
                audit_elf(data[:cut])


if __name__ == "__main__":
    unittest.main()
