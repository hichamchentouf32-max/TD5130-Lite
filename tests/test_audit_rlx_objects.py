import struct
import unittest

from scripts.audit_rlx_objects import parse_offsets, scan_object


def fixture(words=(0, 0x8c880000), flags=0x1001, endian=2, section_flags=6):
    code = struct.pack(">" + "I"*len(words), *words)
    shoff = 52+len(code)
    ident = b"\x7fELF" + bytes((1, endian, 1)) + bytes(9)
    header = struct.pack(">HHIIIIIHHHHHH", 1, 8, 1, 0, 0, shoff, flags, 52, 0, 0, 40, 2, 0)
    section = struct.pack(">10I", 0, 1, section_flags, 0, 52, len(code), 0, 0, 4, 0)
    return ident+header+code+bytes(40)+section


class ProbeTests(unittest.TestCase):
    def test_real_marker_format(self):
        self.assertEqual(parse_offsets("->#comment\n->A 0 offsetof(x,y)\n->B $564 offsetof(z,w)\n->", {"A","B"}),
                         {"A":0,"B":564})

    def test_missing_offset(self):
        with self.assertRaises(ValueError):
            parse_offsets("->A 4 expr", {"B"})

    def test_reject_duplicate_or_malformed(self):
        for s in ("->A 4 x\n->A 8 y", "->A x expr", "->A -1 expr"):
            with self.subTest(s=s), self.assertRaises(ValueError):
                parse_offsets(s, {"A"})

    def test_strict_clean(self):
        r = scan_object(fixture())
        self.assertEqual(r["executable_words"], 2)
        self.assertEqual(r["forbidden_instruction_counts"], {})

    def test_every_forbidden_opcode_and_sync(self):
        ops = (0x22, 0x26, 0x2a, 0x2e, 0x30, 0x38, 0x34, 0x3c)
        r = scan_object(fixture(tuple(x << 26 for x in ops)+(0xf,)))
        self.assertEqual(r["forbidden_instruction_counts"], dict.fromkeys(
            ("lwl","lwr","swl","swr","ll","sc","lld","scd","sync"), 1))

    def test_reject_wrong_metadata(self):
        for data in (fixture(flags=0x50001001), fixture(endian=1),
                     fixture(flags=0x100), fixture(section_flags=2), fixture()[:-1]):
            with self.subTest(data=data[:8]), self.assertRaises(ValueError):
                scan_object(data)

    def test_no_executable_words(self):
        with self.assertRaises(ValueError):
            scan_object(fixture(()))
