"""Verify the archive embedded in vmlinux without extracting paths or running MIPS."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from scripts.inspect_rlx_kernel import inspect, scan_sections
from scripts.rlx_ramfs import LINKS, NODES, BUSYBOX_SHA256, rootfs


def parse_newc(data):
    files = {}
    i = 0
    while True:
        if data[i:i+6] != b"070701" or i + 110 > len(data):
            raise ValueError("bad newc header")
        fields = [int(data[i+j:i+j+8], 16) for j in range(6, 110, 8)]
        _, mode, uid, gid, _, _, size, _, _, major, minor, n, _ = fields
        name = data[i+110:i+110+n]
        start = (i + 110 + n + 3) & ~3
        if uid or gid or not name.endswith(b"\0") or start + size > len(data):
            raise ValueError("invalid owner, name or length")
        i = (start + size + 3) & ~3
        if name == b"TRAILER!!!\0":
            if size or any(data[i:]):
                raise ValueError("unexpected archive suffix")
            return files
        path = name[:-1].decode("ascii")
        if not path.startswith("/") or path in files or ".." in path.split("/"):
            raise ValueError("bad or duplicate member")
        files[path] = (mode, major, minor, data[start:start+size])


def verify(tree):
    report = inspect(tree)
    with tempfile.TemporaryDirectory() as temp:
        archive = Path(temp) / "embedded.gz"
        subprocess.run(["mips-linux-gnu-objcopy", "--dump-section", ".init.ramfs=" + str(archive),
                        str(tree / "vmlinux"), str(Path(temp) / "copy")], check=True)
        packed = archive.read_bytes()
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("archive exceeds diagnostic limit")
    files = parse_newc(raw)
    expected = {"/"+p: (0o40000 | mode, 0, 0, b"") for p, mode in rootfs.DIR_MODES.items()}
    for path, target in LINKS.items():
        expected["/"+path] = (0o120777, 0, 0, target.encode() + b"\0")
    for name, (mode, major, minor) in NODES.items():
        expected["/dev/"+name] = (0o20000 | mode, major, minor, b"")
    init = (tree / "ramfs-stage/init").read_bytes()
    busy = files["/bin/busybox"][3]
    if hashlib.sha256(busy).hexdigest() != BUSYBOX_SHA256:
        raise ValueError("unexpected BusyBox")
    expected.update({"/init": (0o100755, 0, 0, init), "/bin/busybox": (0o100755, 0, 0, busy),
                     "/etc/inittab": (0o100644, 0, 0, rootfs.INITTAB),
                     "/etc/rcS": (0o100755, 0, 0, rootfs.RCS)})
    if files != expected:
        raise ValueError("unexpected archive entries: " + str(sorted(
            p for p in set(files) | set(expected) if files.get(p) != expected.get(p))))
    applets = {}
    for key, binary in (("init", init), ("busybox", busy)):
        meta = rootfs.audit_elf(binary)
        words, hits = scan_sections(binary)
        applets[key] = dict(sha256=meta["sha256"], bytes=len(binary),
                            executable_words=words, flagged_instructions=dict(hits))
    if applets["init"]["flagged_instructions"] or report["undefined"]:
        raise ValueError("launcher or link regression")
    report.update(embedded_gzip_bytes=len(packed), newc_bytes=len(raw), entries=sorted(files),
                  userspace=applets, mounts_verified=False, busybox_execution_verified=False)
    return report


if __name__ == "__main__":
    print(json.dumps(verify(Path(sys.argv[1])), indent=2))
