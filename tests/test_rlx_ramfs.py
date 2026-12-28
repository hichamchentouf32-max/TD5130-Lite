import json
from pathlib import Path
import unittest

from scripts.inspect_rlx_ramfs import parse_newc
from scripts.rlx_ramfs import boot_config, BUSYBOX_SHA256, LINKS, NODES


def member(name, body=b"", uid=0):
    name = name.encode() + b"\0"
    fields = [1, 0o100755, uid, 0, 1, 0, len(body), 0, 0, 0, 0, len(name), 0]
    start = b"070701" + b"".join(b"%08x" % f for f in fields) + name
    return start + b"\0" * (-len(start) % 4) + body + b"\0" * (-len(body) % 4)


class RamBoot(unittest.TestCase):
    def test_archive(self):
        init = member("/init", b"abc")
        end = member("TRAILER!!!")
        self.assertEqual(parse_newc(init + end)["/init"], (0o100755, 0, 0, b"abc"))
        for bad in (init + init + end, init[:111], member("/../bad") + end, init + end + b"x",
                    member("/init", uid=1) + end, init, b""):
            with self.assertRaises(ValueError):
                parse_newc(bad)

    def test_config(self):
        text = '\n'.join("CONFIG_" + k + "=y" for k in
                         "BLK_DEV_INITRD RD_GZIP BINFMT_ELF PROC_FS SYSFS SERIAL_8250_CONSOLE".split())
        text += '\n# CONFIG_NET is not set\n# CONFIG_MTD is not set\n# CONFIG_PCI is not set\n'
        text += 'CONFIG_INITRAMFS_SOURCE=""\nCONFIG_CMDLINE="console=ttyS0,115200 mem=32M root=31:1"'
        self.assertIn("rdinit=/init", boot_config(text))
        self.assertNotIn("root=31:1", boot_config(text))
        for bad in (text.replace("# CONFIG_NET is not set", "CONFIG_NET=y"), boot_config(text)):
            with self.assertRaises(ValueError):
                boot_config(bad)

    def test_report(self):
        r = json.loads((Path(__file__).resolve().parents[1] / "research/RLX_RAMFS.json").read_text())
        self.assertFalse(r["undefined"] or r["flash_allowed"] or r["boot_verified"])
        self.assertFalse(r["mounts_verified"] or r["busybox_execution_verified"])
        self.assertFalse(r["userspace"]["init"]["flagged_instructions"])
        self.assertEqual(r["userspace"]["busybox"]["sha256"], BUSYBOX_SHA256)
        self.assertTrue({"ll", "sc", "sync"} <= set(r["userspace"]["busybox"]["flagged_instructions"]))
        for path in ["/init", "/etc/inittab", "/etc/rcS", "/bin/busybox",
                     *("/"+n for n in LINKS), *("/dev/"+n for n in NODES)]:
            self.assertIn(path, r["entries"])
