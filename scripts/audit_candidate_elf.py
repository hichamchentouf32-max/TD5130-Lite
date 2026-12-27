"""Static ELF32/MIPS userspace candidate audit, not a hardware validation."""
import argparse
import hashlib
import json
import struct
from pathlib import Path

MAX_BYTES = 16 * 1024 * 1024
PT_LOAD = 1
PT_DYNAMIC = 2
PT_INTERP = 3
PT_MIPS_ABIFLAGS = 0x70000003
PF_X = 1
UINT32_LIMIT = 1 << 32


def audit_elf(data):
    """Require the declared big-endian MIPS I/O32 soft-float static profile."""
    if not 52 <= len(data) <= MAX_BYTES:
        raise ValueError("ELF file is truncated or exceeds the audit limit")
    if data[:7] != b"\x7fELF\x01\x02\x01":
        raise ValueError("expected ELF32, big-endian, current ELF version")
    (kind, machine, version, entry, phoff, _shoff, flags, ehsize, phsize,
     phnum, _shsize, _shnum, _shstr) = struct.unpack_from(">HHIIIIIHHHHHH", data, 16)
    if (kind, machine, version, ehsize, phsize) != (2, 8, 1, 52, 32):
        raise ValueError("expected executable MIPS ELF with standard headers")
    if flags & 0xf0000000:
        raise ValueError("ELF machine flags do not identify MIPS I")
    if flags & 0x0f000000:
        raise ValueError("ELF declares architecture extensions outside the candidate profile")
    if flags & 0x0000f000 != 0x00001000 or flags & 0x20:
        raise ValueError("ELF does not explicitly identify O32 ABI")
    if not 1 <= phnum <= 256 or phoff < ehsize or phoff + phnum * phsize > len(data):
        raise ValueError("invalid program header table")
    if entry % 4:
        raise ValueError("entry is not aligned for classic MIPS instructions")
    loads = []
    abi = None
    for i in range(phnum):
        ptype, offset, vaddr, _paddr, filesz, memsz, perms, align = struct.unpack_from(
            ">IIIIIIII", data, phoff + i * phsize
        )
        if ptype in (PT_DYNAMIC, PT_INTERP):
            raise ValueError("dynamic linking or interpreter present")
        if ptype not in (PT_LOAD, PT_MIPS_ABIFLAGS):
            continue
        if offset + filesz > len(data):
            raise ValueError("segment exceeds file bounds")
        if ptype == PT_MIPS_ABIFLAGS:
            if abi is not None or filesz != 24:
                raise ValueError("duplicate or malformed MIPS ABI flags")
            abi = struct.unpack_from(">HBBBBBBIIII", data, offset)
            continue
        if filesz > memsz or vaddr + memsz > UINT32_LIMIT:
            raise ValueError("invalid load segment extent")
        if align > 1 and (align & (align - 1) or (vaddr - offset) % align):
            raise ValueError("inconsistent load segment alignment")
        loads.append((vaddr, filesz, memsz, perms))
    if not loads or not any(perms & PF_X and start <= entry and entry + 4 <= start + length
                            for start, length, _, perms in loads):
        raise ValueError("entry is not in a file-backed executable load segment")
    if abi is None:
        raise ValueError("no explicit MIPS ABI flags segment")
    version, isa_level, isa_rev, gpr, cpr1, cpr2, fp, isa_ext, ases, _, _ = abi
    if (version, isa_level, isa_rev, gpr, cpr1, cpr2, fp, isa_ext, ases) != (0, 1, 0, 1, 0, 0, 3, 0, 0):
        raise ValueError("MIPS ABI flags are outside MIPS I/O32 soft-float profile")
    return {
        "profile": "experimental-big-endian-mips1-o32-soft-float",
        "candidate_metadata_ok": True,
        "sha256": hashlib.sha256(data).hexdigest(),
        "file_bytes": len(data),
        "entry": hex(entry),
        "elf_flags": hex(flags),
        "load_segments": len(loads),
        "static_executable_profile": True,
        "native_rlx_execution_verified": False,
        "flash_allowed": False,
        "limitations": [
            "ELF metadata alone cannot establish actual instruction or kernel compatibility.",
            "This profile is an existing userspace experiment; actual board ABI is unverified.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("elf", type=Path, help="local candidate executable")
    args = parser.parse_args(argv)
    try:
        if not args.elf.is_file():
            raise ValueError("candidate must be a regular file")
        with args.elf.open("rb") as stream:
            report = audit_elf(stream.read(MAX_BYTES + 1))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Candidate ELF rejected: {exc}\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
