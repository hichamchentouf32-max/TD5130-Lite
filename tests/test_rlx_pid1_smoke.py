import tempfile
import unittest
from pathlib import Path
from scripts.rlx_pid1_smoke import prepare
from scripts.rlx_ramfs import LINKS
from scripts import rootfs_candidate as rootfs


class PID1Smoke(unittest.TestCase):
    def test_unreviewed_candidate_rejected_before_staging(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            candidate = Path(tmp) / "candidate"
            candidate.write_bytes(b"unexpected data")
            with self.assertRaisesRegex(ValueError, "hash"):
                prepare(root, candidate, None, None)
            self.assertFalse(root.exists())

    def test_startup_chain(self):
        self.assertEqual(LINKS["sbin/init"], "../bin/busybox")
        self.assertEqual(LINKS["bin/sh"], "busybox")
        self.assertEqual(rootfs.INITTAB, b"::sysinit:/bin/sh /etc/rcS\n")
        self.assertNotIn("init", LINKS)
        script = rootfs.RCS.decode().splitlines()
        self.assertEqual(script[1], "set -eu")
        self.assertEqual(script[-3:], ["/bin/mount -t proc proc /proc",
                                      "/bin/mount -t sysfs sysfs /sys",
                                      "/bin/echo 'TD5130 experimental offline userspace baseline'"])
