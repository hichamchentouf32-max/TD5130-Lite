"""Isolated DSL-free configuration and dependency check on the related BSP."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import tarfile
import tempfile

from scripts import audit_rlx_objects as probe

BLOB = "a99802a5421f7a41f5909f8ee5380082c4c07ebc672e5c98e50013bc10466c3b"
OFF = "DEV_xDSL EOC ATM ATM_DRIVERS RTL8676_SAR RTL8676_ATM_QoS SAR_FASTSKB PPPOATM".split()
ON = "RTL_819X_SWCORE RTL8192CD RTL_8367B PCI".split()
SOURCES = ("arch/rlx/kernel/rlx-cevt.c", "arch/rlx/bsp/watchdog.c", "net/core/skbuff.c")


def validate_config(text, pci=True):
    enabled = set(re.findall(r"^#define CONFIG_(\w+) 1$", text, re.M))
    required = set(ON) if pci else set(ON) - {"PCI"}
    if ("PCI" in enabled) != pci or required - enabled or any(re.search(r"^#define CONFIG_" + key + r"(?:_MODULE)?\s", text, re.M)
                                for key in OFF):
        raise ValueError("unexpected DSL-free configuration")


def inspect_blob(archive, directory):
    # Read only the exact pinned object. Never pass it to the linker.
    member = probe.cfg.PINNED[probe.ME_SHA] + "/arch/rlx/bsp/adsl.o"
    with tarfile.open(archive, "r:") as t:
        entry = t.getmember(member)
        if not entry.isfile() or entry.size != 1742404:
            raise ValueError("unexpected DSL member")
        data = t.extractfile(entry).read()
    if hashlib.sha256(data).hexdigest() != BLOB:
        raise ValueError("unexpected DSL object")
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        (Path(tmp) / "reference.o").write_bytes(data)
        output = probe.run(["mips-linux-gnu-objdump", "-dz", "reference.o"], tmp)[0]
    counts = Counter(re.findall(r"^\s*[0-9a-f]+:\s+[0-9a-f]{8}\s+(lwl|lwr|swl|swr)\b", output, re.M))
    if counts != {"lwl": 68, "lwr": 68, "swl": 3, "swr": 3}:
        raise ValueError("DSL instruction count changed")
    return {"sha256": BLOB, "unaligned_instructions": dict(counts), "linked": False}


def guard_watchdog(text):
    match = re.compile(r"(?m)^[ \t]*Reset_Sar\(\);\s*Idle\(200000\);[ \t]*$")
    if len(match.findall(text)) != 1 or text.count("REG32(BSP_WDTCNR) = WDTKICK;") < 1:
        raise ValueError("unexpected watchdog implementation")
    return match.sub(lambda m: "#ifdef CONFIG_RTL8676_SAR\n" + m[0] + "\n#endif", text)


def audit(archive, cc):
    archive = archive.resolve()
    if probe.cfg.digest(archive) != probe.ME_SHA:
        raise ValueError("unrecognized source")
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp)
        cfg = tree / "config-tree"
        cfg.mkdir()
        blob = inspect_blob(archive, tree)
        probe.cfg.read_tree(archive, cfg, probe.cfg.PINNED[probe.ME_SHA])
        probe.extract_sources(archive, tree)
        major = int(probe.run([cc, "-dumpversion"], tree)[0].strip().split(".")[0])
        include = tree / "diagnostic-include/linux"
        include.mkdir(parents=True)
        (include / f"compiler-gcc{major}.h").write_text("#include <linux/compiler-gcc4.h>\n")
        results = []
        for flash in ("4M_FLASH", "8M_FLASH"):
            probe.configure(cfg, tree, flash, False, pci=True, no_dsl=True)
            validate_config((tree / "include/linux/autoconf.h").read_text())
            flags = probe.PROBE_FLAGS
            for source, header, required in (
                ("kernel/bounds.c", "include/linux/bounds.h", {"NR_PAGEFLAGS", "MAX_NR_ZONES"}),
                ("arch/rlx/kernel/asm-offsets.c", "arch/rlx/include/asm/asm-offsets.h", {"TI_TASK", "THREAD_BUADDR"})):
                probe.run([cc, *flags, "-S", "-o", "offsets.s", source], tree)
                probe.write_offsets(tree / header, probe.parse_offsets((tree / "offsets.s").read_text(), required))
            objects = {}
            for source in SOURCES:
                obj = Path(source).stem + ".o"
                _, log = probe.run([cc, *flags, "-Iarch/rlx", "-c", "-o", obj, source], tree)
                result = probe.scan_object((tree / obj).read_bytes())
                if result["forbidden_instruction_counts"]:
                    raise ValueError("instruction exclusion failure")
                undefined = probe.run(["mips-linux-gnu-nm", "-u", obj], tree)[0]
                result["dsl_references"] = sorted(set(undefined.split()) & {
                    "ATM_QoS_Interpolate", "enable_sar_fastskb", "Reset_Sar", "Idle"})
                result["warnings"] = log.count("warning:")
                objects[source] = result
            watchdog = tree / "arch/rlx/bsp/watchdog.c"
            original = watchdog.read_text(encoding="latin1")
            guarded = guard_watchdog(original)
            if objects[SOURCES[1]]["dsl_references"] != ["Idle", "Reset_Sar"]:
                raise ValueError("unexpected baseline watchdog dependencies")
            watchdog.write_text(guarded, encoding="latin1")
            try:
                _, log = probe.run([cc, *flags, "-Iarch/rlx", "-c", "-o", "guarded.o", SOURCES[1]], tree)
                symbols = probe.run(["mips-linux-gnu-nm", "guarded.o"], tree)[0]
                if any(key in symbols.split() for key in ("Reset_Sar", "Idle")) or " T kick_watchdog" not in symbols:
                    raise ValueError("unexpected guarded watchdog")
                guarded_object = probe.scan_object((tree / "guarded.o").read_bytes())
                if guarded_object["forbidden_instruction_counts"]:
                    raise ValueError("guarded watchdog instruction failure")
                guarded_object.update(dsl_references=[], warnings=log.count("warning:"))
            finally:
                watchdog.write_text(original, encoding="latin1")
            results.append({"flash": flash, "objects": objects, "guarded_watchdog": guarded_object})
    return {"archive_sha256": probe.ME_SHA, "prebuilt_adsl": blob, "disabled": OFF, "selected": ON,
            "profiles": results, "full_link_attempted": False, "flash_allowed": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--cc", default="mips-linux-gnu-gcc")
    args = parser.parse_args()
    print(json.dumps(audit(args.archive, args.cc), indent=2))
