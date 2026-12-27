"""Stage a non-networking, non-flashable experimental userspace rootfs."""
import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path

from scripts.audit_candidate_elf import MAX_BYTES, audit_elf

BIN_APPLETS = ("sh", "echo", "cat", "ls", "mount", "umount")
SBIN_APPLETS = ("init", "ifconfig", "ip", "udhcpc")
REQUIRED_CONFIG = (
    "BUSYBOX", "STATIC", "LFS", "ASH", "SH_IS_ASH", "INIT", "FEATURE_USE_INITTAB",
    "ECHO", "CAT", "LS", "MOUNT", "UMOUNT", "IFCONFIG", "IP", "UDHCPC",
)
DIR_MODES = {"bin": 0o755, "sbin": 0o755, "etc": 0o755, "proc": 0o755,
             "sys": 0o755, "dev": 0o755, "tmp": 0o1777}
INITTAB = b"::sysinit:/bin/sh /etc/rcS\n"
RCS = b"""#!/bin/sh
set -eu
PATH=/bin:/sbin
export PATH
/bin/mount -t proc proc /proc
/bin/mount -t sysfs sysfs /sys
/bin/echo 'TD5130 experimental offline userspace baseline'
"""


def validate_config(text):
    observed = {}
    for line in text.splitlines():
        match = re.fullmatch(r"CONFIG_([A-Z0-9_]+)=(.*)", line)
        if match:
            name, value = match.groups()
        else:
            match = re.fullmatch(r"# CONFIG_([A-Z0-9_]+) is not set", line)
            if not match:
                continue
            name, value = match.group(1), "n"
        if name in REQUIRED_CONFIG:
            if name in observed:
                raise ValueError(f"duplicate required CONFIG_{name}")
            observed[name] = value
    missing = [f"CONFIG_{name}" for name in REQUIRED_CONFIG if observed.get(name) != "y"]
    if missing:
        raise ValueError("required BusyBox options missing or disabled: " + ", ".join(missing))


def validate_applets(text):
    available = set(text.splitlines())
    missing = sorted(set(BIN_APPLETS + SBIN_APPLETS) - available)
    if missing:
        raise ValueError("required BusyBox applets not listed: " + ", ".join(missing))


def tree_manifest(root):
    """Content and mode manifest; no symlink traversal and no device nodes."""
    result = []
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        row = {"path": path.relative_to(root).as_posix(),
               "mode": f"{stat.S_IMODE(mode):04o}"}
        if stat.S_ISLNK(mode):
            row.update(type="symlink", target=os.readlink(path))
        elif stat.S_ISDIR(mode):
            row.update(type="directory")
        elif stat.S_ISREG(mode):
            row.update(type="file", sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        else:
            raise ValueError(f"unsupported rootfs entry: {row['path']}")
        result.append(row)
    return result


def stage(root, candidate, config, applets):
    """Reject incomplete inputs before creating a new staging directory."""
    audit_elf(candidate)
    validate_config(config)
    validate_applets(applets)
    root.mkdir(mode=0o755)
    root.chmod(0o755)
    for name, mode in DIR_MODES.items():
        path = root / name
        path.mkdir()
        path.chmod(mode)
    for relative, data, mode in (("bin/busybox", candidate, 0o755),
                                  ("etc/inittab", INITTAB, 0o644),
                                  ("etc/rcS", RCS, 0o755)):
        path = root / relative
        path.write_bytes(data)
        path.chmod(mode)
    for name in BIN_APPLETS:
        (root / "bin" / name).symlink_to("busybox")
    for name in SBIN_APPLETS:
        (root / "sbin" / name).symlink_to("../bin/busybox")
    return tree_manifest(root)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--applets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new stage directory")
    args = parser.parse_args(argv)
    try:
        if not args.candidate.is_file():
            raise ValueError("candidate must be a regular file")
        with args.candidate.open("rb") as handle:
            data = handle.read(MAX_BYTES + 1)
        manifest = stage(args.output, data, args.config.read_text(), args.applets.read_text())
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Rootfs staging rejected: {exc}\n")
    print(json.dumps({"manifest": manifest, "flash_allowed": False,
                      "native_boot_verified": False}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
