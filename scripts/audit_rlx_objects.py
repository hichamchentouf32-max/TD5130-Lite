"""Compile and statically audit related RLX kernel assembly, never boot or flash.

The generic MIPS compiler is a diagnostic tool, not a validated Lexra SDK.
Only hash-pinned reference source is extracted; no vendor tools are executed.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import struct
import subprocess
import tarfile
import tempfile

from scripts import audit_rlx_config as cfg

from scripts.rlx_link import PLATFORM, partial_link, SUPPORT, PCI_CORE, ETHERNET, SWITCH, EXTERNAL, CORE_LIB, NET_CORE, PCI_SERVICES, BOOT, RUNTIME, RUNTIME_INCLUDES, final_link_diagnostic, FOUNDATION, SERVICE_INPUTS, IO_INPUTS, DEVICE_INPUTS, add_foundation

PROBE_FLAGS = ["-D__KERNEL__", "-include", "include/linux/autoconf.h", "-Idiagnostic-include",
                 "-Iarch/rlx/include", "-Iinclude", "-Iarch/rlx/include/asm/mach-generic",
                 "-Iarch/rlx/bsp", "-EB", "-mabi=32", "-march=mips1", "-msoft-float",
                 "-mno-abicalls", "-fno-pic", "-G0", "-ffreestanding", "-fno-builtin",
                 "-fno-strict-aliasing", "-std=gnu89", "-O2"]

ROUTINES = ("memcpy", "memset", "csum_partial", "memcpy-inatomic")
SOURCES = {*RUNTIME, *RUNTIME_INCLUDES, "arch/rlx/bsp/vmlinux.lds.S", *BOOT, "kernel/irq/internals.h", "mm/internal.h", *CORE_LIB, *NET_CORE, *PCI_SERVICES, "net/bridge/br_private.h", "net/core/kmap_skb.h",
           "net/core/net-sysfs.h", "drivers/net/brg_shortcut.h", "drivers/867x_sar/fastskb.h",
           "drivers/pci/pci.h", *EXTERNAL, *SWITCH, *SUPPORT, PCI_CORE, *ETHERNET, *PLATFORM, "arch/rlx/bsp/pci.c", "kernel/bounds.c", "arch/rlx/kernel/asm-offsets.c",
           *("arch/rlx/lib/" + name + ".S" for name in ROUTINES)}
ME_SHA = "8fd507adc8345bd7056192e1687eb47a707229f6158ce936b71cd08bb9cfa1f1"
FORBIDDEN = {0x22: "lwl", 0x26: "lwr", 0x2a: "swl", 0x2e: "swr",
             0x30: "ll", 0x38: "sc", 0x34: "lld", 0x3c: "scd"}
ULS = {"lwl", "lwr", "swl", "swr"}


def parse_offsets(source, required):
    values = {}
    for line in source.splitlines():
        line = line.strip()
        if not line.startswith("->") or line == "->" or line.startswith("->#"):
            continue
        m = re.fullmatch(r"->([A-Za-z_]\w*)\s+[$#]?([0-9]+)\s+.+", line)
        if not m or m[1] in values:
            raise ValueError("malformed or duplicate compiler offset: " + line)
        values[m[1]] = int(m[2])
    if not required <= values.keys():
        raise ValueError("required compiler-generated offsets missing")
    return values


def write_offsets(path, values):
    guard = "__LINUX_BOUNDS_H__" if path.name == "bounds.h" else "__ASM_OFFSETS_H__"
    path.write_text("#ifndef " + guard + "\n#define " + guard + "\n" +
                    "".join(f"#define {name} {value}\n" for name, value in values.items()) +
                    "#endif\n")


def scan_object(data):
    """Inspect every word of executable sections in a big-endian MIPS REL ELF."""
    if not 52 <= len(data) <= 2 * 1024 * 1024 or data[:7] != b"\x7fELF\x01\x02\x01":
        raise ValueError("invalid ELF32 big-endian object")
    kind, machine, ver, entry, phoff, shoff, flags, ehsize, _, phnum, shsize, shnum, _ = (
        struct.unpack_from(">HHIIIIIHHHHHH", data, 16))
    if (kind, machine, ver, entry, phoff, ehsize, phnum, shsize) != (1, 8, 1, 0, 0, 52, 0, 40):
        raise ValueError("expected MIPS relocatable object")
    if flags & 0xfffff020 != 0x1000:
        raise ValueError("expected MIPS I O32 without architecture extensions")
    if not 1 <= shnum <= 256 or shoff < 52 or shoff + shnum * shsize > len(data):
        raise ValueError("invalid section table")
    cache_ops = {}
    words, hits, executable_sections = 0, {}, 0
    for i in range(shnum):
        _, stype, sflags, _, offset, size, *_ = struct.unpack_from(">10I", data, shoff+i*40)
        if not sflags & 4 or not size:
            continue
        if stype != 1 or not sflags & 2 or offset < 52 or size % 4 or offset % 4 or offset + size > len(data):
            raise ValueError("invalid executable section")
        executable_sections += 1
        for (word,) in struct.iter_unpack(">I", data[offset:offset+size]):
            words += 1
            if word >> 26 == 0x2f:
                op = str((word >> 16) & 31)
                cache_ops[op] = cache_ops.get(op, 0) + 1
            name = FORBIDDEN.get(word >> 26)
            if word & 0xfc00003f == 0x0000000f:
                name = "sync"
            if name:
                hits[name] = hits.get(name, 0) + 1
    if not words:
        raise ValueError("no executable words")
    return {"cache_operations": cache_ops, "sha256": hashlib.sha256(data).hexdigest(), "file_bytes": len(data),
            "elf_flags": hex(flags), "executable_sections": executable_sections,
            "executable_words": words, "forbidden_instruction_counts": hits}


def extract_sources(archive, destination, extra=()):
    selected_sources = SOURCES | set(extra)
    root = cfg.PINNED[ME_SHA] + "/"
    seen, size = set(), 0
    with tarfile.open(archive, "r:") as tar:
        for member in tar:
            if not member.isfile():
                continue
            if member.name == root.split("/kernel/")[0] + "/include/led.h":
                path = PurePosixPath("vendor/led.h")
            elif member.name.startswith(root):
                path = PurePosixPath(member.name[len(root):])
            else:
                continue
            name = str(path)
            if (name not in selected_sources and name != "vendor/led.h"
                    and not (path.suffix == ".h" and (name in ("drivers/net/re830x.h", "drivers/net/ethctl_implement.h")
                             or name.startswith(("drivers/net/rtl819x/", "drivers/net/rtl8367b/"))))
                    and not name.startswith(("include/", "arch/rlx/include/"))
                    and not (name.startswith("arch/rlx/bsp/") and path.suffix == ".h")):
                continue
            if path.is_absolute() or ".." in path.parts or name in seen or not 0 <= member.size <= 2**20:
                raise ValueError("unsafe or oversized kernel source member")
            seen.add(name)
            size += member.size
            if len(seen) > 4000 or size > 64*2**20:
                raise ValueError("kernel source extraction limit exceeded")
            data = tar.extractfile(member).read()
            if len(data) != member.size:
                raise ValueError("truncated kernel source")
            out = destination.joinpath(*path.parts)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
    if not selected_sources | {"vendor/led.h"} <= seen:
        raise ValueError("missing kernel assembly input")
    return len(seen)


def run(args, directory):
    result = subprocess.run(args, cwd=directory, capture_output=True, text=True,
                            timeout=90, check=False)
    if result.returncode:
        raise ValueError(f"compiler/tool failed: {args[-1]}\n{result.stderr[-5000:]}")
    return result.stdout, result.stderr


def configure(config_dir, tree, flash, negative, pci=False, no_dsl=False):
    import kconfiglib
    if tuple(kconfiglib.VERSION) != (14, 1, 0):
        raise ValueError("expected Kconfiglib 14.1.0")
    with cfg.config_environment(config_dir):
        k = kconfiglib.Kconfig("arch/rlx/Kconfig", warn_to_stderr=False, encoding="latin-1")
        k.load_config(".config")
        changes = dict(cfg.STRICT_CHANGES, **{key: "y" if key == flash else "n" for key in cfg.FLASH})
        if no_dsl:
            changes.update(DEV_xDSL="n", ATM="n")
        if pci:
            changes["PCI"] = "y"
        if negative:
            changes.update(ARCH_CPU_ULS="y", CPU_HAS_ULS="y")
        for key, value in changes.items():
            if not k.syms[key].set_value(value):
                raise ValueError("invalid Kconfig setting " + key)
        if k.syms["PCI"].str_value != ("y" if pci else "n"):
            raise ValueError("unexpected PCI configuration")
        actual = {key: k.syms[key].str_value for key in cfg.KEYS}
        issues = set(cfg.strict_issues(actual, flash))
        if issues != ({"ARCH_CPU_ULS", "CPU_HAS_ULS"} if negative else set()):
            raise ValueError("unexpected config mismatches " + str(issues))
        k.write_autoconf(str(tree / "include/linux/autoconf.h"))
        return len(k.warnings)


MATRIX = (("4M_FLASH", False, False), ("8M_FLASH", False, False),
          ("4M_FLASH", True, False), ("4M_FLASH", False, True),
          ("8M_FLASH", False, True))


def audit(archive, cc, objdump, repeater=False, *, pilot=None, pilot_inputs=()):
    if (pilot is not None and not repeater) or (pilot_inputs and pilot is None):
        raise ValueError("pilot inputs require a repeater pilot")
    archive = archive.resolve()
    if cfg.digest(archive) != ME_SHA:
        raise ValueError("unrecognized ME reference source hash")
    with tempfile.TemporaryDirectory(prefix="rlx-objects-") as temp:
        root = Path(temp)
        config_dir, tree = root / "kconfig", root / "source"
        config_dir.mkdir()
        tree.mkdir()
        cfg.read_tree(archive, config_dir, cfg.PINNED[ME_SHA])
        members = extract_sources(archive, tree, FOUNDATION + SERVICE_INPUTS + IO_INPUTS + DEVICE_INPUTS + pilot_inputs if repeater else ())
        if repeater:
            from scripts.rlx_repeater import guard_watchdog, validate_config
            watchdog = tree / "arch/rlx/bsp/watchdog.c"
            watchdog.write_text(guard_watchdog(watchdog.read_text(encoding="latin1")), encoding="latin1")
        version = run([cc, "--version"], tree)[0].splitlines()[0]
        major = int(run([cc, "-dumpversion"], tree)[0].strip().split(".")[0])
        if major < 5 or major > 20:
            raise ValueError("unexpected diagnostic compiler generation")
        if run([cc, "-dumpmachine"], tree)[0].strip() != "mips-linux-gnu":
            raise ValueError("diagnostic compiler target must be mips-linux-gnu")
        # Narrow scratch-only legacy header bridge, not a general kernel port.
        shim = tree / f"diagnostic-include/linux/compiler-gcc{major}.h"
        shim.parent.mkdir(parents=True)
        shim.write_text("#include <linux/compiler-gcc4.h>\n")
        flags = PROBE_FLAGS
        scenarios = []
        profiles = MATRIX if pilot is None else (MATRIX[3], MATRIX[2])
        for flash, negative, pci in profiles:
            warnings = configure(config_dir, tree, flash, negative, pci, no_dsl=repeater)
            if repeater:
                validate_config((tree / "include/linux/autoconf.h").read_text(), pci)
            diagnostics = []
            for src, asm, header, required in (
                    ("kernel/bounds.c", "bounds.s", "include/linux/bounds.h", {"NR_PAGEFLAGS", "MAX_NR_ZONES"}),
                    ("arch/rlx/kernel/asm-offsets.c", "asm-offsets.s", "arch/rlx/include/asm/asm-offsets.h",
                     {"TI_TASK", "THREAD_BUADDR"})):
                diagnostics.append(run([cc, *flags, "-S", "-o", asm, src], tree)[1])
                values = parse_offsets((tree / asm).read_text(), required)
                write_offsets(tree / header, values)
                if asm == "bounds.s":
                    bounds = values
                else:
                    offsets = {"count": len(values), **{key: values[key] for key in sorted(required)}}
            objects = {}
            for name in ROUTINES:
                obj = name + ".o"
                src = "arch/rlx/lib/" + name + ".S"
                diagnostics.append(run([cc, *flags, "-D__ASSEMBLY__", "-c", "-o", obj, src], tree)[1])
                result = scan_object((tree / obj).read_bytes())
                dis, _ = run([objdump, "-drz", obj], tree)
                hits = {}
                for mnemonic in re.findall(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(\w+)", dis, re.M):
                    if mnemonic in {*FORBIDDEN.values(), "sync"}:
                        hits[mnemonic] = hits.get(mnemonic, 0) + 1
                if hits != result["forbidden_instruction_counts"]:
                    raise ValueError("machine word and objdump disagreement: " + name)
                result["objdump_crosscheck"] = True
                result["source_sha256"] = cfg.digest(tree / src)
                objects[name] = result
            found = set().union(*(o["forbidden_instruction_counts"] for o in objects.values()))
            if (not negative and found) or (negative and found != ULS):
                raise ValueError("unexpected strict/ULS control result: " + str(found))
            linked = None if negative else partial_link(
                tree, cc, flags, [n + ".o" for n in ROUTINES], run, scan_object, pci)
            if linked is not None:
                for stage in ("boot", "runtime"):
                    linked["extensions"][stage]["final_link"] = final_link_diagnostic(
                        tree, cc, flags, run, stage + "-partial.o")
                if repeater:
                    for stage in ("foundation", "kernel_services", "io", "devices", "sysfs"):
                        linked["extensions"][stage] = add_foundation(
                            tree, cc, flags, run, scan_object, linked, stage, pci)
                    if pilot is not None:
                        pilot(tree, linked)
            scenarios.append({"pci_single_controller": pci, "partial_link": linked, "flash_hypothesis": flash, "negative_uls_control": negative,
                              "kconfig_warnings": warnings, "bounds": bounds, "offsets": offsets,
                              "compiler_warning_lines": sum(d.count("warning:") for d in diagnostics),
                              "objects": objects, "strict_instruction_gate_passed": not found})
        return {"source_sha256": ME_SHA, "extracted_source_members": members,
                "compiler": version, "objdump": run([objdump, "--version"], tree)[0].splitlines()[0],
                "diagnostic_compiler_header_bridge": shim.name, "flags": flags, "scenarios": scenarios,
                "related_kernel_objects_compiled": True, "full_native_kernel_compiled": False,
                "target_execution_verified": False, "actual_board_verified": False, "flash_allowed": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--cc", default="mips-linux-gnu-gcc")
    parser.add_argument("--objdump", default="mips-linux-gnu-objdump")
    args = parser.parse_args()
    try:
        print(json.dumps(audit(args.archive, args.cc, args.objdump), indent=2))
    except (OSError, ValueError, tarfile.TarError, subprocess.TimeoutExpired, ImportError) as exc:
        parser.exit(2, "RLX object probe rejected: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
