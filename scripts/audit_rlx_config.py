"""Resolve the related vendor kernel's Kconfig without running vendor code.

Only two already inspected, hash-pinned uncompressed source archives are
accepted. All extraction is of selected regular configuration/text files to a
temporary directory. The resulting profiles are compile hypotheses, not
TD5130 board configurations or flashable images.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import tarfile
import tempfile

PINNED = {
    "8fd507adc8345bd7056192e1687eb47a707229f6158ce936b71cd08bb9cfa1f1":
        "DSL2750U_U1_GPL_ME_1.09_ME/RTL8676xx/src/kernel/linux-2.6.30.9",
    "86722417d33ca4de82432795bf300bdaf75ad0b22329db9d448da8533aae8cfa":
        "DSL2750U_U1_GPL_IN_1.08_IN/RTL8676xx/src/kernel/linux-2.6.30.9",
}
TEXTS = (
    "arch/rlx/bsp/prom.c", "arch/rlx/include/asm/cpu.h",
    "arch/rlx/kernel/cpu-probe.c", "arch/rlx/kernel/proc.c",
    "arch/rlx/lib/memcpy.S", "arch/rlx/lib/memset.S",
    "arch/rlx/lib/csum_partial.S",
)
CPUS = tuple("CPU_RLX" + suffix for suffix in ("4181", "4281", "5181", "5280", "5281"))
FLASH = ("2M_FLASH", "4M_FLASH", "8M_FLASH", "16M_FLASH")
KEYS = ("RTL8676", "RLE0412", "ARCH_CPU_RLX5181", "ARCH_CPU_RLX5281",
        *CPUS, "ARCH_CPU_EB", "ARCH_CPU_EL", "CPU_BIG_ENDIAN", "CPU_LITTLE_ENDIAN",
        "ARCH_CPU_ULS", "CPU_HAS_ULS", "ARCH_CPU_SYNC", "CPU_HAS_SYNC",
        "ARCH_CPU_LLSC", "CPU_HAS_LLSC", "DMA_NONCOHERENT",
        *FLASH, "USE_UART0", "USE_UART1", "SQUASHFS", "SQUASHFS_LZMA", "RTL8192CD")
STRICT_CHANGES = {"RLE0412": "n", "ARCH_CPU_RLX5281": "n",
                  "ARCH_CPU_RLX5181": "y", **{x: "y" if x == "CPU_RLX5181" else "n" for x in CPUS},
                  "ARCH_CPU_ULS": "n", "CPU_HAS_ULS": "n",
                  "ARCH_CPU_SYNC": "n", "CPU_HAS_SYNC": "n",
                  "ARCH_CPU_LLSC": "n", "CPU_HAS_LLSC": "n"}
CORE_REQUIRED = {"RTL8676": "y", "RLE0412": "n", "ARCH_CPU_RLX5181": "y",
                 "ARCH_CPU_RLX5281": "n", "ARCH_CPU_EB": "y", "ARCH_CPU_EL": "n",
                 "CPU_BIG_ENDIAN": "y", "CPU_LITTLE_ENDIAN": "n",
                 "ARCH_CPU_ULS": "n", "CPU_HAS_ULS": "n",
                 "ARCH_CPU_SYNC": "n", "CPU_HAS_SYNC": "n",
                 "ARCH_CPU_LLSC": "n", "CPU_HAS_LLSC": "n",
                 "DMA_NONCOHERENT": "y", "SQUASHFS": "y", "RTL8192CD": "y",
                 **{x: "y" if x == "CPU_RLX5181" else "n" for x in CPUS}}


def strict_issues(values, expected_flash):
    if expected_flash not in ("4M_FLASH", "8M_FLASH"):
        raise ValueError("unknown experimental flash alternative")
    expected = dict(CORE_REQUIRED,
                    **{x: "y" if x == expected_flash else "n" for x in FLASH})
    return [key for key, want in expected.items() if values.get(key) != want]


def normalize_kconfig(path, raw):
    # Kconfiglib supports shell macros. The known old tree contains only
    # one literal macro-like expression in help text. Reject all others.
    remainder = raw
    if path == "lib/Kconfig.debug":
        remainder = remainder.replace(b"$(INSTALL_HDR_PATH)", b"", 1)
    if b"$(" in remainder:
        raise ValueError(f"unexpected Kconfig macro in {path}")
    if path == "drivers/hwmon/Kconfig":
        old = b'tristate "Fintek F75375S/SP and F75373";'
        if raw.count(old) != 1:
            raise ValueError("legacy parser normalization did not match")
        # Parser-only normalization: remove single stray semicolon.
        return raw.replace(old, old[:-1]), True
    return raw, False


def identify_source(texts):
    prom = texts[TEXTS[0]].decode("latin-1")
    cpu = texts[TEXTS[1]].decode("latin-1")
    probe = texts[TEXTS[2]].decode("latin-1")
    proc = texts[TEXTS[3]].decode("latin-1")
    m = re.search(r'get_system_type\s*\(\s*void\s*\)\s*\{\s*return\s+"([A-Z0-9_]+)"\s*;\s*\}', prom)
    if not m:
        raise ValueError("expected fixed system-type function absent")
    constants = {name: int(value, 16) for name, value in re.findall(
        r"^#define\s+PRID_IMP_(RLX\d+)\s+(0x[0-9a-fA-F]+)\s*$", cpu, re.M)}
    if len(constants) != 6:
        raise ValueError("unexpected PRID reference table")
    # The old chip detection source is conditional; report the reference
    # branch, not a real reading of its hardware registers.
    branch = re.search(r"static void chip_detect\s*\(void\)\s*\{\s*#ifdef CONFIG_RLE0412(.*?)#else(.*?)#endif", prom, re.S)
    if not branch:
        raise ValueError("expected chip-detection branch absent")
    names = {}
    for path in TEXTS[4:]:
        source = texts[path].decode("latin-1")
        tokens = sorted(set(re.findall(r"\b(?:lwl|lwr|swl|swr|ulw|usw)\b", source)))
        names[path] = {"uls_guard_mentioned": "CONFIG_CPU_HAS_ULS" in source,
                       "instruction_tokens": tokens}
    return {"constant_system_type": m[1],
            "system_type_is_physical_chip_proof": False,
            "prid_constants": constants,
            "prid_read_in_cpu_probe": "read_c0_prid()" in probe,
            "cpu_revision_reported_hex": bool(re.search(r"CPU revision is:\s*%08x", probe)),
            "cpu_model_reported_decimal": bool(re.search(r"cpu model.*?%d", proc)),
            "non_rle0412_branch_mentions_ic8672": "IC8672" in branch[2],
            "uls_source_observations": names,
            "source_hashes": {name: hashlib.sha256(data).hexdigest() for name, data in texts.items()}}


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def read_tree(archive, out, root):
    selected = set()
    texts = {}
    normalizations = []
    total = 0
    with tarfile.open(archive, "r:") as tar:
        for member in tar:
            if not member.name.startswith(root + "/") or not member.isfile():
                continue
            rel = PurePosixPath(member.name[len(root) + 1:])
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError("unsafe configuration path")
            name = str(rel)
            config = rel.name.startswith("Kconfig") or rel.name == "Config.in" or name == ".config"
            if not config and name not in TEXTS:
                continue
            if name in selected or not 0 <= member.size <= 1024 * 1024:
                raise ValueError("duplicate or oversized selected source member")
            selected.add(name)
            total += member.size
            if len(selected) > 1000 or total > 16 * 1024 * 1024:
                raise ValueError("configuration extraction bound exceeded")
            data = tar.extractfile(member).read()
            if len(data) != member.size:
                raise ValueError("truncated source member")
            if name in TEXTS:
                texts[name] = data
                continue
            data, modified = normalize_kconfig(name, data)
            if modified:
                normalizations.append(name)
            dest = out.joinpath(*rel.parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
    if set(texts) != set(TEXTS) or normalizations != ["drivers/hwmon/Kconfig"]:
        raise ValueError("incomplete reference input")
    return len(selected) - len(texts), texts, normalizations


@contextmanager
def config_environment(directory):
    before = Path.cwd()
    keys = {"ARCH": "rlx", "SRCARCH": "rlx", "KERNELVERSION": "2.6.30.9",
            "srctree": str(directory), "CONFIG_": "CONFIG_"}
    saved = {key: os.environ.get(key) for key in keys}
    try:
        os.chdir(directory)
        os.environ.update(keys)
        yield
    finally:
        os.chdir(before)
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def resolve(directory):
    import kconfiglib
    if tuple(kconfiglib.VERSION) != (14, 1, 0):
        raise ValueError("expected Kconfiglib 14.1.0")
    with config_environment(directory):
        def scenario(name, changes, expected_flash):
            k = kconfiglib.Kconfig("arch/rlx/Kconfig", warn_to_stderr=False, encoding="latin-1")
            k.load_config(".config")
            for key, value in changes.items():
                if not k.syms[key].set_value(value):
                    raise ValueError(f"Kconfig rejected {key}")
            actual = {key: k.syms[key].str_value for key in KEYS}
            issues = strict_issues(actual, expected_flash)
            return {"name": name, "values": actual, "strict_profile_consistent": not issues,
                    "strict_mismatch_symbols": issues, "warning_count": len(k.warnings),
                    "choice_select_warning": any("select/imply has no effect on choice symbols" in w for w in k.warnings),
                    "defined_symbols": len(k.unique_defined_syms)}
        result = [scenario("vendor_baseline", {}, "4M_FLASH")]
        for flash in ("4M_FLASH", "8M_FLASH"):
            changes = dict(STRICT_CHANGES, **{key: "y" if key == flash else "n" for key in FLASH})
            result.append(scenario("rlx5181_strict_" + flash[:2].lower(), changes, flash))
        result.append(scenario("conflicting_cpu_negative", {"ARCH_CPU_RLX5181": "y",
                                                               "CPU_RLX5181": "y"}, "4M_FLASH"))
        result.append(scenario("uls_enabled_negative", dict(STRICT_CHANGES, ARCH_CPU_ULS="y",
                                                            CPU_HAS_ULS="y"), "4M_FLASH"))
    if [r["strict_profile_consistent"] for r in result] != [False, True, True, False, False]:
        raise ValueError("unexpected strict-profile result")
    return result


def audit(archive):
    archive = archive.resolve()
    sha = digest(archive)
    if sha not in PINNED:
        raise ValueError("unrecognized archive hash")
    with tempfile.TemporaryDirectory(prefix="td5130-kcfg-") as tmp:
        out = Path(tmp)
        count, texts, normalizations = read_tree(archive, out, PINNED[sha])
        identity = identify_source(texts)
        scenarios = resolve(out)
    return {"uncompressed_archive_sha256": sha, "selected_config_files": count,
            "parser_only_normalization_paths": normalizations,
            "identity_source": identity, "scenarios": scenarios,
            "actual_board_verified": False, "native_kernel_compiled": False,
            "native_kernel_boot_verified": False, "flash_allowed": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args(argv)
    try:
        report = audit(args.archive)
    except (OSError, ValueError, tarfile.TarError, ImportError) as exc:
        parser.exit(2, f"RLX configuration audit rejected: {exc}\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
