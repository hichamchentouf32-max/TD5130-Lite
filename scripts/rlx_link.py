"""Diagnostic partial link of the related RLX platform. Never execute output."""
from collections import Counter
import re

PLATFORM = tuple("arch/rlx/" + name + ".c" for name in (
    "mm/cache", "mm/cache-rlx", "mm/dma-default", "mm/page-rlx", "mm/uasm",
    "kernel/cpu-probe", "kernel/rlx-cevt", "kernel/rlx-time",
    "bsp/prom", "bsp/setup", "bsp/irq", "bsp/serial", "bsp/timer"))


def scope_cache(assembly):
    counts = Counter()
    def replace(match):
        counts[match[1]] += 1
        return ".set push\n.set mips3\n" + match[0] + "\n.set pop"
    output = re.sub(r"^[ \t]*cache[ \t]+(16|21|25),[^\n]+$", replace, assembly, flags=re.M)
    if set(counts) != {"16", "21", "25"}:
        raise ValueError("missing expected RLX cache operation")
    return output, counts


def page_aliases(source):
    for name in ("clear_page", "copy_page"):
        pattern = rf'^void {name}\([^\n]*__attribute__\(\(alias\("{name}_array"\)\)\);$'
        alias = f'asm(".globl {name}\\n.set {name},{name}_array");'
        source, count = re.subn(pattern, lambda m: alias, source, flags=re.M)
        if count != 1:
            raise ValueError("unexpected page alias declaration")
    return source


def verify_symbols(output):
    symbols = {}
    missing = []
    for line in output.splitlines():
        parts = line.split()
        if len(parts) == 2:
            missing.append(parts[1])
        elif len(parts) == 3:
            symbols[parts[2]] = parts[:2]
    for name in ("rlx_cache_init", "dma_map_single", "cpu_probe", "bsp_irq_init",
                 "bsp_serial_init", "bsp_timer_init", "rlx_clockevent_init",
                 "uasm_resolve_relocs", "build_copy_page", "build_clear_page"):
        if symbols.get(name, [None, None])[1] != "T":
            raise ValueError("missing linked code for " + name)
    for name in ("clear_page", "copy_page"):
        if name not in symbols or symbols[name][1] != "B" or symbols.get(name+"_array") != [symbols[name][0], "b"]:
            raise ValueError("page alias does not match backing storage")
    return sorted(missing)


def partial_link(tree, cc, flags, objects, run, scan):
    warnings = []
    inputs = list(objects)
    for path in PLATFORM:
        source = tree / path
        name = source.stem + ".o"
        if source.stem == "page-rlx":
            target = source.with_name("page-diagnostic.c")
            target.write_text(page_aliases(source.read_text(encoding="latin1")), encoding="latin1")
            path = str(target.relative_to(tree))
        if source.stem == "cache-rlx":
            warnings.append(run([cc, *flags, "-S", "-o", "cache.s", path], tree)[1])
            scoped, counts = scope_cache((tree / "cache.s").read_text())
            path = "cache-scoped.s"
            (tree / path).write_text(scoped)
        warnings.append(run([cc, *flags, "-c", "-o", name, path], tree)[1])
        inputs.append(name)
    name = "rlx-partial.o"
    run(["mips-linux-gnu-ld", "-r", "-o", name, *inputs], tree)
    result = scan((tree / name).read_bytes())
    if result["forbidden_instruction_counts"] or result["cache_operations"] != dict(counts):
        raise ValueError("unexpected instructions in partial link")
    missing = verify_symbols(run(["mips-linux-gnu-nm", name], tree)[0])
    result.update(inputs=inputs, unresolved=missing, platform_warning_count=sum(
        line.count("warning:") for line in warnings), bootable=False)
    return result
