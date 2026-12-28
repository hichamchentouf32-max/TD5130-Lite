"""Read a linked RLX kernel and source configuration without running target code."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

from scripts.audit_rlx_objects import FORBIDDEN, ME_SHA


def scan_sections(data):
    offset = struct.unpack_from(">I", data, 32)[0]
    size, count = struct.unpack_from(">HH", data, 46)
    if size != 40 or not 0 < count <= 256 or offset + size * count > len(data):
        raise ValueError("invalid section table")
    hits = Counter()
    words = 0
    for i in range(count):
        _, kind, flags, _, start, length, *_ = struct.unpack_from(">10I", data, offset + i * size)
        if not flags & 4 or not length:
            continue
        if kind != 1 or not flags & 2 or start % 4 or length % 4 or start + length > len(data):
            raise ValueError("invalid executable section")
        for (word,) in struct.iter_unpack(">I", data[start:start+length]):
            words += 1
            opcode = word >> 26
            if opcode in FORBIDDEN:
                hits[FORBIDDEN[opcode]] += 1
            elif opcode == 0x2f:
                hits["cache"] += 1
            elif word & 0xfc00003f == 0x0f:
                hits["sync"] += 1
    if not words:
        raise ValueError("missing executable code")
    return words, hits


def inspect(tree):
    kernel = tree / "vmlinux"
    data = kernel.read_bytes()
    if len(data) < 52 or data[:7] != b"\x7fELF\x01\x02\x01":
        raise ValueError("not big-endian ELF32")
    kind, machine, version, entry, phoff, _, flags, _, size, count = struct.unpack_from(
        ">HHIIIIIHHH", data, 16)
    if (kind, machine, version, size) != (2, 8, 1, 32) or not 0 < count <= 32:
        raise ValueError("not MIPS executable")
    loads = []
    for i in range(count):
        typ, off, addr, _, filesz, memsz, mode, _ = struct.unpack_from(">8I", data, phoff + i * size)
        if typ == 1:
            if off + filesz > len(data) or memsz < filesz:
                raise ValueError("bad segment")
            loads.append(dict(address=hex(addr), file_bytes=filesz, memory_bytes=memsz, flags=mode))
    if not any(s["flags"] & 1 and 0 <= entry - int(s["address"], 16) < s["file_bytes"] for s in loads):
        raise ValueError("entry outside executable file data")

    def tool(name, *options):
        return subprocess.check_output(["mips-linux-gnu-" + name, *options, str(kernel)],
                                       text=True, timeout=60)

    symbols = {parts[2]: parts[0] for line in tool("nm", "-n").splitlines()
               if len(parts := line.split()) == 3}
    if int(symbols["kernel_entry"], 16) != entry or "start_kernel" not in symbols:
        raise ValueError("missing kernel entry points")
    undefined = tool("nm", "-u").splitlines()
    counts = Counter(re.findall(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(\w+)", tool("objdump", "-d", "-m", "mips:4000"), re.M))
    if not counts:
        raise ValueError("empty disassembly")
    words, raw = scan_sections(data)
    if any(raw[name] != counts[name] for name in {*FORBIDDEN.values(), "sync", "cache"}):
        raise ValueError("objdump and executable word counts disagree")
    config = (tree / ".config").read_bytes()
    enabled = set(re.findall(r"^CONFIG_(\w+)=y$", config.decode(), re.M))
    return dict(expected_reference_sha256=ME_SHA, executable_words=words, config_sha256=hashlib.sha256(config).hexdigest(),
                vmlinux_sha256=hashlib.sha256(data).hexdigest(), file_bytes=len(data),
                entry=hex(entry), elf_flags=hex(flags), loads=loads, undefined=undefined,
                selected_options={k: k in enabled for k in ("CPU_RLX5181", "SERIAL_8250_CONSOLE",
                                  "IRQ_CPU", "IRQ_VEC", "MTD", "NET", "PCI", "BLOCK", "BLK_DEV_INITRD", "RD_GZIP", "RD_BZIP2", "RD_LZMA")},
                disassembly_counts={name: counts[name] for name in sorted({*FORBIDDEN.values(), "sync", "cache"})},
                boot_verified=False, flash_allowed=False)


if __name__ == "__main__":
    print(json.dumps(inspect(Path(sys.argv[1])), indent=2))
