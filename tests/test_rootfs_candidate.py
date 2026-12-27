import tempfile
import unittest
from pathlib import Path

from scripts.rootfs_candidate import (
    BIN_APPLETS, SBIN_APPLETS, REQUIRED_CONFIG, stage, tree_manifest,
    validate_applets, validate_config,
)
from test_audit_candidate_elf import fixture

CONFIG = "\n".join(f"CONFIG_{name}=y" for name in REQUIRED_CONFIG)
APPLETS = "\n".join(BIN_APPLETS + SBIN_APPLETS)


class RootfsTests(unittest.TestCase):
    def test_stage_and_repeat_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            a = stage(base / "a", fixture(), CONFIG, APPLETS)
            b = stage(base / "b", fixture(), CONFIG, APPLETS)
            self.assertEqual(a, b)
            self.assertEqual(a, tree_manifest(base / "a"))
            self.assertEqual((base / "a/sbin/init").resolve(), base / "a/bin/busybox")

    def test_no_automatic_shell_or_network(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rootfs"
            stage(root, fixture(), CONFIG, APPLETS)
            self.assertEqual((root / "etc/inittab").read_text(), "::sysinit:/bin/sh /etc/rcS\n")
            script = (root / "etc/rcS").read_text()
            self.assertIn("set -eu", script)
            for forbidden in ("udhcpc", "ifconfig", "telnet", "dropbear", "hostapd"):
                self.assertNotIn(forbidden, script)

    def test_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rootfs"
            entries = {row["path"]: row for row in stage(root, fixture(), CONFIG, APPLETS)}
            self.assertEqual(entries["bin/busybox"]["mode"], "0755")
            self.assertEqual(entries["etc/rcS"]["mode"], "0755")
            self.assertEqual(entries["etc/inittab"]["mode"], "0644")
            self.assertEqual(entries["tmp"]["mode"], "1777")

    def test_every_required_option(self):
        for name in REQUIRED_CONFIG:
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_config(CONFIG.replace(f"CONFIG_{name}=y", f"# CONFIG_{name} is not set"))

    def test_conflicting_option(self):
        with self.assertRaises(ValueError):
            validate_config(CONFIG + "\n# CONFIG_INIT is not set")

    def test_every_required_applet(self):
        for name in BIN_APPLETS + SBIN_APPLETS:
            with self.subTest(name=name), self.assertRaises(ValueError):
                validate_applets("\n".join(x for x in APPLETS.splitlines() if x != name))

    def test_invalid_input_creates_no_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            for c, cfg, app in ((b"invalid", CONFIG, APPLETS),
                                (fixture(), "", APPLETS), (fixture(), CONFIG, "")):
                root = Path(tmp) / "root"
                with self.assertRaises(ValueError):
                    stage(root, c, cfg, app)
                self.assertFalse(root.exists())

    def test_existing_output_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "keep"
            marker.write_text("untouched")
            with self.assertRaises(FileExistsError):
                stage(root, fixture(), CONFIG, APPLETS)
            self.assertEqual(marker.read_text(), "untouched")


if __name__ == "__main__":
    unittest.main()
