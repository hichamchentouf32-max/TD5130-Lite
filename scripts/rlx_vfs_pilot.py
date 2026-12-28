"""Screen cumulative VFS subsets on one temporary PCI build. No firmware output."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from scripts import audit_rlx_objects as probe
from scripts.rlx_link import check_exports, final_link_diagnostic

GROUPS = (
    ("caches", "dcache inode libfs", {"vfs_caches_init", "inode_init", "simple_read_from_buffer"}),
    ("mounts", "super namespace pnode fs_struct filesystems bad_inode fs-writeback",
     {"mnt_init", "sys_mount", "register_filesystem", "sync_inodes"}),
    ("files", "attr stat readdir read_write file_table open namei fcntl proc/inode proc/root",
     {"proc_root_init", "sys_open", "sys_dup", "sys_access", "vfs_read"}),
)
HEADERS = ("fs/internal.h", "fs/read_write.h", "fs/pnode.h", "fs/proc/internal.h")


def sources(names):
    return tuple(f"fs/{name}.c" for name in names.split())


INPUTS = HEADERS + tuple(path for _, names, _ in GROUPS for path in sources(names))


def screen(tree, linked, cc):
    flags = probe.PROBE_FLAGS
    base = linked["extensions"]["sysfs"]
    previous = set(base["final_link"]["undefined_references"])
    results = []
    current = "sysfs-partial.o"
    required = set()
    total = 0

    def compile_one(path):
        obj = "vfs-" + path.replace("/", "_") + ".o"
        name = Path(path).stem.replace("-", "_")
        _, log = probe.run([cc, *flags, "-Iarch/rlx", f'-DKBUILD_MODNAME="{name}"',
                            "-c", "-o", obj, path], tree)
        return obj, log.count("warning:")

    with ThreadPoolExecutor(max_workers=3) as pool:
        for stage, names, exports in GROUPS:
            compiled = list(pool.map(compile_one, sources(names)))
            total += len(compiled)
            output = f"vfs-{stage}.o"
            probe.run(["mips-linux-gnu-ld", "-r", "-o", output, current,
                       *(obj for obj, _ in compiled)], tree)
            scan = probe.scan_object((tree / output).read_bytes())
            if scan["forbidden_instruction_counts"] or scan["cache_operations"] != base["cache_operations"]:
                raise ValueError("VFS instruction regression in " + stage)
            required.update(exports)
            check_exports(probe.run(["mips-linux-gnu-nm", output], tree)[0], required)
            final = final_link_diagnostic(tree, cc, flags, probe.run, output)
            missing = set(final["undefined_references"])
            if final["image_retained"] or bool(final["link_exit_code"]) != bool(missing):
                raise ValueError("inconsistent link status")
            results.append(dict(stage=stage, cumulative_sources=total, missing=len(missing),
                                resolved=sorted(previous - missing), introduced=sorted(missing - previous),
                                warnings=sum(w for _, w in compiled), link_exit=final["link_exit_code"],
                                rwx=final["rwx_warning"], partial_sha256=scan["sha256"]))
            current, previous = output, missing
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--cc", default="mips-linux-gnu-gcc")
    args = parser.parse_args()
    stages = []

    def pilot(tree, linked):
        stages.extend(screen(tree, linked, args.cc))

    report = probe.audit(args.archive, args.cc, "mips-linux-gnu-objdump", True,
                         pilot=pilot, pilot_inputs=INPUTS)
    profile, control = report["scenarios"]
    if not control["negative_uls_control"] or control["strict_instruction_gate_passed"]:
        raise ValueError("invalid negative control")
    base = profile["partial_link"]["extensions"]["sysfs"]
    print(json.dumps(dict(source_sha256=report["source_sha256"], compiler=report["compiler"],
                          flash_hypothesis=profile["flash_hypothesis"], pci=profile["pci_single_controller"],
                          sysfs_missing=len(base["final_link"]["undefined_references"]), stages=stages,
                          full_matrix=False, flash_allowed=False, bootable=False), indent=2))


if __name__ == "__main__":
    main()
