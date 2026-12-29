"""Build a disposable process tree for a generic qemu-mips userspace test."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
from scripts import rootfs_candidate as rootfs
from scripts.rlx_ramfs import BUSYBOX_SHA256, LINKS
from scripts.inspect_rlx_kernel import scan_sections


def prepare(root, candidate, cc, qemu):
    binary = candidate.read_bytes()
    if hashlib.sha256(binary).hexdigest() != BUSYBOX_SHA256:
        raise ValueError("unexpected BusyBox hash")
    rootfs.audit_elf(binary)
    root.mkdir()
    for name, mode in rootfs.DIR_MODES.items():
        (root / name).mkdir(mode=mode)
    (root / "bin/busybox").write_bytes(binary)
    (root / "bin/busybox").chmod(0o755)
    for path, target in LINKS.items():
        (root / path).symlink_to(target)
    (root / "etc/inittab").write_bytes(rootfs.INITTAB)
    (root / "etc/rcS").write_bytes(rootfs.RCS)
    (root / "etc/rcS").chmod(0o755)
    shutil.copyfile(qemu, root / "qemu-mips-static")
    (root / "qemu-mips-static").chmod(0o755)
    # A regular console log, never a physical device.
    (root / "dev/console").touch()
    (root / "dev/null").touch()
    for path in ("dev/console", "dev/null"):
        (root / path).chmod(0o666)
    subprocess.run([cc, "-EB", "-march=mips1", "-mabi=32", "-msoft-float",
                    "-mno-abicalls", "-G0", "-fno-pic", "-no-pie", "-nostdlib",
                    "-static", "-Wl,-e,_start,--build-id=none", "-s",
                    str(Path(__file__).with_name("rlx_init.S")), "-o", str(root / "init")], check=True)
    data = (root / "init").read_bytes()
    rootfs.audit_elf(data)
    if scan_sections(data)[1]:
        raise ValueError("unexpected instructions in launcher")
    print("launcher SHA256", hashlib.sha256(data).hexdigest(), flush=True)


if __name__ == "__main__":
    prepare(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4])
