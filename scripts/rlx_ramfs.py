"""Stage the reviewed BusyBox candidate for a minimal offline Kbuild tree."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

from scripts import rootfs_candidate as rootfs
from scripts.rlx_kbuild import substitute

BUSYBOX_SHA256 = "06325a2e3d0aaa622ccb3845b0b7ed98ef15d0868298272bf563a6adb480b1bb"
NODES = {"console": (0o600, 5, 1), "null": (0o666, 1, 3)}
LINKS = {"sbin/init": "../bin/busybox",
         "bin/sh": "busybox", "bin/echo": "busybox", "bin/mount": "busybox",
         "bin/cat": "busybox", "bin/ls": "busybox", "bin/umount": "busybox"}


def boot_config(text):
    required = {"CONFIG_BLK_DEV_INITRD=y", "CONFIG_RD_GZIP=y", "CONFIG_BINFMT_ELF=y",
                "CONFIG_PROC_FS=y", "CONFIG_SYSFS=y", "CONFIG_SERIAL_8250_CONSOLE=y",
                "# CONFIG_NET is not set", "# CONFIG_MTD is not set", "# CONFIG_PCI is not set"}
    if not required <= set(text.splitlines()):
        raise ValueError("expected offline minimal configuration")
    text = substitute(text, 'CONFIG_INITRAMFS_SOURCE=""',
                      'CONFIG_INITRAMFS_SOURCE="ramfs.list"\nCONFIG_INITRAMFS_ROOT_UID=0\n'
                      'CONFIG_INITRAMFS_ROOT_GID=0\n# CONFIG_INITRAMFS_COMPRESSION_NONE is not set\n'
                      'CONFIG_INITRAMFS_COMPRESSION_GZIP=y')
    return substitute(text, 'CONFIG_CMDLINE="console=ttyS0,115200 mem=32M root=31:1"',
                       'CONFIG_CMDLINE="console=ttyS0,115200 rdinit=/init"')


def build_init(dest):
    subprocess.run(["mips-linux-gnu-gcc-14", "-EB", "-march=mips1", "-mabi=32",
                    "-msoft-float", "-mno-abicalls", "-G0", "-fno-pic", "-no-pie",
                    "-nostdlib", "-static", "-Wl,-e,_start,--build-id=none", "-s",
                    str(Path(__file__).with_name("rlx_init.S")), "-o", str(dest)], check=True)
    rootfs.audit_elf(dest.read_bytes())


def stage(tree, evidence):
    config = tree / ".config"
    updated = boot_config(config.read_text())
    binary = (evidence / "busybox-candidate").read_bytes()
    if hashlib.sha256(binary).hexdigest() != BUSYBOX_SHA256:
        raise ValueError("unreviewed BusyBox")
    dest = tree / "ramfs-stage"
    manifest = rootfs.stage(dest, binary, (evidence / "busybox.config").read_text(),
                            (evidence / "applets.txt").read_text())
    if manifest != json.loads((evidence / "stage.json").read_text())["manifest"]:
        raise ValueError("candidate does not match reviewed stage")
    build_init(dest / "init")
    lines = [f"dir /{name} {mode:o} 0 0" for name, mode in rootfs.DIR_MODES.items()]
    for name, mode in (("bin/busybox", "755"), ("etc/inittab", "644"), ("etc/rcS", "755"), ("init", "755")):
        lines.append(f"file /{name} ramfs-stage/{name} {mode} 0 0")
    lines.extend(f"slink /{name} {target} 777 0 0" for name, target in LINKS.items())
    lines.extend(f"nod /dev/{name} {mode:o} 0 0 c {major} {minor}"
                 for name, (mode, major, minor) in NODES.items())
    with (tree / "ramfs.list").open("x") as out:
        out.write("\n".join(lines) + "\n")
    config.write_text(updated)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tree", type=Path)
    parser.add_argument("evidence", type=Path)
    args = parser.parse_args()
    stage(args.tree, args.evidence)
