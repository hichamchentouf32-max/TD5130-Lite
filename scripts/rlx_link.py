"""Diagnostic partial link of the related RLX platform. Never execute output."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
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


def partial_link(tree, cc, flags, objects, run, scan, pci=False):
    warnings = []
    inputs = list(objects)
    sources = PLATFORM
    if pci:
        path = "arch/rlx/bsp/pci-single.c"
        original = tree / "arch/rlx/bsp/pci.c"
        (tree / path).write_text(single_controller(original.read_text(encoding="latin1")), encoding="latin1")
        preprocessed = run([cc, *flags, "-E", path], tree)[0]
        if (preprocessed.count("register_pci_controller(&rtl8196b_pci0_controller)") != 1
                or "rtl8196b_pci1_controller" in preprocessed or "BSP_PCIE2_IRQ" in preprocessed):
            raise ValueError("expected single controller")
        sources += (path,)
    for path in sources:
        source = tree / path
        name = source.stem + ".o"
        if pci and source.stem == "irq":
            # Same single-controller hypothesis as pcibios_map_irq.
            text = source.read_text(encoding="latin1")
            if "BSP_PCIE_IRQ," not in text or text.count("(PCI_IRQ)") != 2:
                raise ValueError("unexpected PCI suspend/resume mapping")
            path = "arch/rlx/bsp/irq-single.c"
            (tree / path).write_text(text.replace("(PCI_IRQ)", "(BSP_PCIE_IRQ)"), encoding="latin1")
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
    symbols = run(["mips-linux-gnu-nm", name], tree)[0]
    if pci and " T pcibios_map_irq" not in symbols:
        raise ValueError("missing PCI interrupt mapper")
    missing = verify_symbols(symbols)
    result.update(inputs=inputs, unresolved=missing, platform_warning_count=sum(
        line.count("warning:") for line in warnings), bootable=False)
    result["extensions"] = extend_link(tree, cc, flags, run, scan, pci, result)
    return result


def single_controller(source):
    branch = """   if (dev->bus->number < pci1_bus_number)
      return BSP_PCIE_IRQ;
   else
      return BSP_PCIE2_IRQ;"""
    registration = "#ifdef PIN_208\n   register_pci_controller(&rtl8196b_pci1_controller);\n#endif"
    if source.count(branch) != 1 or source.count(registration) != 1:
        raise ValueError("PCI controller selection changed")
    return source.replace(branch, "#ifdef PIN_208\n" + branch +
                          "\n#else\n   return BSP_PCIE_IRQ;\n#endif")

SUPPORT = ("arch/rlx/lib/delay.c", "arch/rlx/bsp/watchdog.c")
PCI_CORE = "arch/rlx/pci/pci.c"
ETHERNET = ("drivers/net/re_port.c", "drivers/net/rtl819x/rtl865xc_swNic.c",
            "drivers/net/rtl819x/rtl_ethtool.c", "drivers/net/rtl819x/rtl_nic.c")


def check_exports(symbols, required):
    defined = {line.split()[2] for line in symbols.splitlines()
               if len(line.split()) == 3 and line.split()[1] == "T"}
    if required - defined:
        raise ValueError("missing linked functions " + str(sorted(required - defined)))


def extend_link(tree, cc, flags, run, scan, pci, baseline):
    config = (tree / "include/linux/autoconf.h").read_text().splitlines()
    if "#define CONFIG_RTL_819X_SWCORE 1" not in config:
        raise ValueError("unexpected Ethernet selection")
    if any("#define CONFIG_" + key + " 1" not in config for key in
           ("RTL_8367B", "RTL_MULTI_ETH_WAN", "RTL_8676HWNAT", "RTL_LAYERED_DRIVER_L2",
            "RTL_LAYERED_DRIVER_L3", "RTL_LAYERED_DRIVER_L4", "RTL_IGMP_SNOOPING",
            "RTL_PROC_DEBUG", "RTL_HARDWARE_MULTICAST", "RTL_HW_QOS_SUPPORT")):
        raise ValueError("unexpected switch configuration")
    if any("#define CONFIG_" + key + " 1" not in config for key in
           ("SLAB", "GENERIC_HARDIRQS", "GENERIC_CLOCKEVENTS")):
        raise ValueError("unexpected allocator, IRQ or timer configuration")
    previous = set(baseline["unresolved"])
    stages = {}
    parent = "rlx-partial.o"
    for stage, sources in (("support", SUPPORT + ((PCI_CORE,) if pci else ())),
                           ("ethernet", ETHERNET), ("switch", SWITCH), ("external", EXTERNAL),
                           ("services", CORE_LIB + (PCI_SERVICES if pci else ())),
                           ("net_core", NET_CORE), ("boot", BOOT), ("runtime", RUNTIME)):
        def compile_one(path):
            stem = (tree / path).stem
            obj = stage + "-" + stem + ".o"
            extra = ['-DKBUILD_MODNAME="' + stem + '"']
            if stage in ("boot", "runtime"):
                extra.append("-Iarch/rlx")
                if path.endswith(".S"):
                    extra.append("-D__ASSEMBLY__")
            elif stage in ("services", "net_core"):
                extra.extend(["-Iarch/rlx", "-Idrivers/net", "-Idrivers/net/rtl819x",
                              "-Ivendor", "-Iinclude/net/rtl"])
                if path == "net/ethernet/eth.c":
                    original = tree / path
                    path = "net/ethernet/eth-diagnostic.c"
                    (tree / path).write_text(ethernet_comparison(
                        original.read_text(encoding="latin1"), config), encoding="latin1")
            elif stage == "external":
                extra.extend(["-Iarch/rlx", "-Idrivers/net", "-Idrivers/net/rtl819x",
                              "-Ivendor", "-Iinclude/net/rtl", "-Iinclude/linux"])
                if path.startswith("drivers/net/rtl8367b/"):
                    extra.extend(["-DCHIP_RTL8367RB", "-Idrivers/net/rtl8367b"])
            elif stage == "switch":
                extra.extend(["-Iarch/rlx", "-Idrivers/net", "-Idrivers/net/rtl819x",
                              "-Ivendor", "-Iinclude/net/rtl", "-O1", "-DRTL_TBLDRV", "-D__linux__",
                              "-mno-memcpy", "-DRTL865X_OVER_KERNEL", "-DRTL865X_OVER_LINUX"])
                if "/igmpsnooping/" in path:
                    extra.append("-DEXPORT_SYMTAB")
                if stem in ("rtl865x_netif", "rtl865x_asicL2"):
                    original = tree / path
                    adapted = original.with_name(stem + "-diagnostic.c")
                    adapted.write_text(adapt_switch(stem, original.read_text(encoding="latin1")), encoding="latin1")
                    path = str(adapted.relative_to(tree))
            elif path.startswith("drivers/net/rtl819x/"):
                extra.extend(["-Iarch/rlx", "-Idrivers/net", "-Idrivers/net/rtl819x",
                              "-Ivendor", "-DEXPORT_SYMTAB", "-DCONFIG_RTL865X_MODULE_INTERNAL",
                              "-DRTL865X_OVER_KERNEL", "-DRTL865X_OVER_LINUX"])
            count = run([cc, *flags, *extra, "-c", "-o", obj, path], tree)[1].count("warning:")
            return obj, count
        with ThreadPoolExecutor(max_workers=3) as pool:
            compiled = list(pool.map(compile_one, sources))
        additions = [item[0] for item in compiled]
        warnings = sum(item[1] for item in compiled)
        name = stage + "-partial.o"
        run(["mips-linux-gnu-ld", "-r", "-o", name, parent, *additions], tree)
        result = scan((tree / name).read_bytes())
        if result["forbidden_instruction_counts"] or result["cache_operations"] != baseline["cache_operations"]:
            raise ValueError("unexpected instruction in " + stage)
        symbols = run(["mips-linux-gnu-nm", name], tree)[0]
        required = {"__udelay", "kick_watchdog"}
        if pci:
            required.add("register_pci_controller")
        if stage in ("services", "net_core", "boot", "runtime"):
            required.update({"request_resource", "strlcpy", "memparse", "rtl865x_proc_debug_init"})
            if pci:
                required.update({"pci_bus_add_devices", "pci_bus_read_config_byte",
                                 "pci_fixup_irqs", "pci_scan_bus_parented"})
        if stage in ("boot", "runtime"):
            verify_boot(tree, run, symbols)
        if stage in ("net_core", "boot", "runtime"):
            check_network_calls(tree, run, symbols)
            required.update({"netif_rx", "dev_queue_xmit", "register_netdev", "unregister_netdev",
                             "__alloc_skb", "skb_clone", "skb_copy", "ether_setup", "eth_type_trans",
                             "rtnl_lock", "netlink_broadcast", "netlink_kernel_create",
                             "netdev_register_kobject"})
        if stage in ("external", "services", "net_core", "boot", "runtime"):
            required.update({"RL6000_read", "RL6000_write", "RL6000_RGMII", "RL6000_cpu_tag",
                             "RL6000_vlan_set", "smux_pkt_recv"})
        if stage in ("switch", "external", "services", "net_core", "boot", "runtime"):
            required.update({"rtl865x_initAsicL2", "rtl865x_initAsicL3", "rtl865x_initAsicL4",
                             "rtl865x_initVlanTable", "rtl865x_initNetifTable", "rtl865x_initRouteTable",
                             "rtl865x_initEventMgr", "rtl865x_initOutputQueue", "memcpy"})
        if stage != "support":
            required.update({"swNic_init", "swNic_send", "swNic_receive", "re865x_probe",
                             "rtl_set_ethtool_ops", "bitmap_virt2phy"})
        if stage == "runtime":
            verify_runtime(symbols)
        check_exports(symbols, required)
        current = set(verify_symbols(symbols))
        result.update(added_sources=list(sources), resolved=sorted(previous-current),
                      new_dependencies=sorted(current-previous), unresolved=sorted(current),
                      warning_count=warnings, bootable=False)
        stages[stage] = result
        previous, parent = current, name
    return stages


SWITCH = tuple("drivers/net/rtl819x/" + directory + "/" + stem + ".c"
               for directory, stems in (
    ("common", "rtl865x_vlan rtl865x_netif rtl865x_eventMgr rtl_utils"),
    ("AsicDriver", "rtl865x_asicBasic rtl865x_asicCom rtl865x_asicL2 rtl865xC_hs rtl865x_asicL3 rtl865x_asicL4"),
    ("l2Driver", "rtl865x_fdb rtl865x_outputQueue"),
    ("l3Driver", "rtl865x_multicast rtl865x_arp rtl865x_ip rtl865x_ppp rtl865x_nexthop rtl865x_route"),
    ("l4Driver", "rtl865x_nat"),
    ("igmpsnooping", "rtl865x_igmpsnooping_glue rtl865x_igmpsnooping"),
) for stem in stems.split())


def adapt_switch(stem, text):
    if stem == "rtl865x_netif":
        old = "entry->macAddr = netif->macAddr;"
        if text.count(old) != 2:
            raise ValueError("unexpected interface MAC copies")
        return text.replace(old, "memcpy(&entry->macAddr, &netif->macAddr, sizeof(entry->macAddr));")
    if stem == "rtl865x_asicL2":
        old = "cachedDA=*((ether_addr_t *)dmac);"
        start = "/* Turn on all ethernet leds */"
        end = "//MAC Control (0xBC803000)"
        if any(text.count(x) != 1 for x in (old, start, end)):
            raise ValueError("unexpected L2 source")
        block = text[text.index(start):text.index(end)]
        if "BSP_LEDS0_GPH4" not in block or block.count("BSP_MISC_PINMUX") != 2:
            raise ValueError("unrecognized LED pinmux")
        text = text.replace(block, "#ifdef CONFIG_RLE0412\n" + block + "\n#endif\n")
        return text.replace(old, "memcpy(&cachedDA, dmac, sizeof(cachedDA));")
    return text

EXTERNAL = tuple("drivers/net/rtl8367b/" + name + ".c" for name in (
    "smi", "rtl8367b_asicdrv", "rtl8367b_asicdrv_cputag", "port", "rtl8367b_asicdrv_dot1x",
    "rtl8367b_asicdrv_mib", "rtl8367b_asicdrv_vlan")) + (
    "drivers/net/rtl819x/smux/smux.c", "drivers/net/rtl819x/RTL867x_hwnat_API/rtl867x_hwnat_api.c")

CORE_LIB = ("lib/string.c", "lib/ctype.c", "lib/cmdline.c", "lib/vsprintf.c",
            "kernel/resource.c", "drivers/net/rtl819x/rtl865x_proc_debug.c")
PCI_SERVICES = tuple("drivers/pci/" + stem + ".c" for stem in
                     ("access", "bus", "irq", "probe", "setup-irq", "setup-bus"))
NET_CORE = tuple("net/core/" + stem + ".c" for stem in
                 ("dev", "skbuff", "ethtool", "link_watch", "rtnetlink", "net_namespace",
                  "net-sysfs", "utils", "datagram")) + (
    "net/ethernet/eth.c", "net/sched/sch_generic.c", "net/netlink/af_netlink.c")


def ethernet_comparison(text, config):
    if any(s.startswith("#define CONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS ") for s in config):
        raise ValueError("unexpected Ethernet comparison profile")
    old = "compare_ether_addr_64bits(eth->h_dest, dev->"
    if text.count(old) != 2 or any(text.count(old + field + ")") != 1
                                    for field in ("broadcast", "dev_addr")):
        raise ValueError("unexpected Ethernet comparison sites")
    return text.replace(old, "compare_ether_addr(eth->h_dest, dev->")


NETWORK_CALLS = {
    "ethernet-rtl_nic.o": {"swNic_send", "swNic_receive", "alloc_etherdev_mq", "register_netdev",
                          "eth_type_trans", "netif_rx", "skb_clone"},
    "net_core-eth.o": {"alloc_netdev_mq"},
    "net_core-dev.o": {"netdev_register_kobject", "dev_ethtool"},
}


def check_network_calls(tree, run, symbols):
    """Check direct MIPS jump/call references in the original objects before relocation."""
    check_direct_calls(tree, run, symbols, NETWORK_CALLS)


def check_direct_calls(tree, run, symbols, calls):
    for obj, targets in calls.items():
        relocations = run(["mips-linux-gnu-objdump", "-r", obj], tree)[0]
        seen = set(re.findall(r"^[0-9a-fA-F]+[ \t]+R_MIPS_26[ \t]+(\w+)[ \t]*$",
                              relocations, re.M))
        if targets - seen:
            raise ValueError(f"{obj} lacks expected branch references {sorted(targets - seen)}")
        check_exports(symbols, targets)


BOOT = ("arch/rlx/kernel/head.S", "arch/rlx/kernel/entry.S", "init/main.c",
        "arch/rlx/kernel/setup.c", "arch/rlx/kernel/irq.c", "arch/rlx/kernel/init_task.c",
        "mm/bootmem.c", "mm/page_alloc.c", "mm/slab.c",
        "kernel/irq/handle.c", "kernel/irq/manage.c", "kernel/irq/chip.c",
        "kernel/softirq.c", "kernel/timer.c", "kernel/time/clockevents.c",
        "kernel/time/timekeeping.c")
BOOT_CALLS = {
    "boot-head.o": {"start_kernel"},
    "boot-main.o": {"setup_arch", "init_IRQ", "init_timers", "softirq_init",
                    "timekeeping_init", "kmem_cache_init"},
}


def verify_boot(tree, run, symbols):
    check_direct_calls(tree, run, symbols, BOOT_CALLS)
    check_exports(symbols, {"kernel_entry", "ret_from_irq", "init_bootmem", "__get_free_pages",
                            "free_pages", "__kmalloc", "irq_enter", "irq_exit", "handle_level_irq",
                            "request_threaded_irq", "clockevents_register_device", "add_timer"})
    defined = {parts[2] for line in symbols.splitlines() if len(parts := line.split()) == 3
               and parts[1] in {"D", "B"}}
    needed = {"kernelsp", "init_thread_union", "init_task", "cpu_data", "fw_arg0"}
    if needed - defined:
        raise ValueError("missing boot data " + str(sorted(needed - defined)))


def final_link_diagnostic(tree, cc, flags, run, obj="boot-partial.o"):
    """Try the pinned BSP layout on a partial input. Never run or export an image."""
    import os
    import subprocess
    run([cc, *flags, "-D__ASSEMBLY__", "-DLOADADDR=0x80010000", "-DJIFFIES=jiffies_64 + 4",
         "-DDATAOFFSET=0", "-DZZ_DRAMSIZE_ZZ=16k", "-E", "-P", "-o", "board.lds",
         "arch/rlx/bsp/vmlinux.lds.S"], tree)
    script = (tree / "board.lds").read_text(encoding="latin1")
    if any(token not in script for token in ("ENTRY(kernel_entry)", "__iram_end", "__bss_stop")):
        raise ValueError("unexpected board linker script")
    target = tree / "diagnostic-vmlinux"
    try:
        result = subprocess.run(["mips-linux-gnu-ld", "-m", "elf32btsmip", "-G", "0", "-static",
                                 "-n", "-nostdlib", "-T", "board.lds", "-o", target.name, obj],
                                cwd=tree, capture_output=True, text=True, timeout=90,
                                env=dict(os.environ, LC_ALL="C"))
    finally:
        target.unlink(missing_ok=True)
    undefined = sorted(set(re.findall(r"undefined reference to [`']([^']+)'", result.stderr)))
    if result.returncode != 0 and not undefined:
        raise ValueError("unexpected final link error: " + result.stderr[-1200:])
    return {"link_exit_code": result.returncode, "undefined_references": undefined,
            "rwx_warning": "RWX permissions" in result.stderr, "image_retained": False}


RUNTIME = ("kernel/sched.c", "kernel/sched_clock.c", "kernel/wait.c", "kernel/workqueue.c",
           "kernel/mutex.c", "mm/vmalloc.c", "arch/rlx/mm/pgtable-32.c", "arch/rlx/mm/init.c",
           "arch/rlx/kernel/process.c", "kernel/cpu.c")
RUNTIME_INCLUDES = tuple("kernel/" + name for name in (
    "mutex.h", "sched_cpupri.h", "sched_debug.c", "sched_fair.c", "sched_features.h",
    "sched_idletask.c", "sched_rt.c", "sched_stats.h"))


def verify_runtime(symbols):
    check_exports(symbols, {"schedule", "sched_init", "sched_clock_init", "__wake_up",
                            "prepare_to_wait", "queue_work", "mutex_lock", "__vmalloc",
                            "paging_init", "cpu_idle", "set_cpu_online"})
    if not re.search(r"^[0-9a-fA-F]+\s+B\s+swapper_pg_dir$", symbols, re.M):
        raise ValueError("missing page directory storage")


FOUNDATION = tuple(directory + "/" + stem + ".c" for directory, names in (
    ("lib", "bitmap dec_and_lock div64 find_next_bit hexdump hweight idr kasprintf klist kobject kref radix-tree ratelimit rbtree sort"),
    ("kernel", "async hrtimer kfifo kthread notifier params semaphore srcu"),
    ("kernel/time", "clocksource jiffies"),
    ("arch/rlx/kernel", "reset"),
    ("arch/rlx/mm", "extable tlb-rlx tlbex"),
    ("mm", "util"),
) for stem in names.split())


KERNEL_SERVICES = tuple("""
kernel/rcupdate.c kernel/rcuclassic.c kernel/rwsem.c kernel/irq/resend.c
kernel/irq/spurious.c kernel/irq/proc.c kernel/time/ntp.c kernel/time/tick-common.c
lib/rwsem-spinlock.c lib/int_sqrt.c lib/prio_tree.c lib/extable.c kernel/extable.c
lib/reciprocal_div.c lib/nlattr.c fs/seq_file.c net/core/iovec.c net/core/dev_mcast.c
kernel/panic.c kernel/pid.c kernel/exec_domain.c mm/mmzone.c mm/vmstat.c mm/swap.c
kernel/time.c""".split())
SERVICE_INPUTS = KERNEL_SERVICES + ("kernel/time/tick-internal.h", "kernel/timeconst.pl")


def time_header(table, config):
    """Read the pinned kernel's precalculated 100 Hz row as data."""
    enabled = set(re.findall(r"^#define CONFIG_(\w+) 1$", config, re.M))
    required = {"CLASSIC_RCU", "RWSEM_GENERIC_SPINLOCK", "GENERIC_CLOCKEVENTS", "PROC_FS"}
    if required - enabled or not re.search(r"^#define CONFIG_HZ 100$", config, re.M):
        raise ValueError("unsupported kernel services configuration")
    rows = re.findall(r"\], 100 => \[(.*?)\]", table, re.S)
    if len(rows) != 1:
        raise ValueError("missing or ambiguous 100 Hz constants")
    values = [v.strip().strip("'") for v in rows[0].strip().rstrip(",").split(",")]
    if len(values) != 20 or any(not re.fullmatch(r"0x[0-9a-f]+|[0-9]+", v) for v in values):
        raise ValueError("invalid 100 Hz constants")
    lines = ["#include <linux/param.h>", "#include <linux/types.h>",
             "#if HZ != 100", "#error Unexpected HZ", "#endif"]
    for prefix in ("HZ_TO_MSEC", "MSEC_TO_HZ", "HZ_TO_USEC", "USEC_TO_HZ"):
        for suffix in ("MUL32", "ADJ32", "SHR32", "NUM", "DEN"):
            value = values.pop(0)
            literal = value if suffix == "SHR32" else f"U64_C({value})"
            lines.append(f"#define {prefix}_{suffix} {literal}")
    return "\n".join(lines) + "\n"


BYTE_READS = ("net/core/filter.c", "net/core/gen_estimator.c")
IO_SOURCES = tuple("""
net/core/sock.c net/core/dst.c net/wireless/wext.c drivers/net/loopback.c
fs/proc/proc_net.c fs/proc/generic.c fs/file.c mm/oom_kill.c
lib/debug_locks.c lib/bust_spinlocks.c lib/show_mem.c kernel/printk.c
kernel/softlockup.c init/calibrate.c drivers/base/devres.c drivers/base/sys.c
drivers/base/class.c""".split()) + BYTE_READS
IO_INPUTS = IO_SOURCES + ("fs/proc/internal.h", "drivers/base/base.h")


def byte_header(source):
    """Keep separate byte loads even when GCC can combine ordinary shifts."""
    if source.count("const u8 *p") != 3 or source.count("return p[0] << 24") != 1:
        raise ValueError("unexpected byte access helpers")
    return source.replace("const u8 *p", "const volatile u8 *p").replace(
        "return p[0] << 24", "return (u32)p[0] << 24")


def estimator_reads(source):
    for base in ("e->bstats", "bstats"):
        for field, width in (("bytes", 64), ("packets", 32)):
            expr = base + "->" + field
            target = "= " + expr + ";"
            if source.count(target) != 1:
                raise ValueError("unexpected estimator read")
            source = source.replace(target, f"= get_unaligned_be{width}(&{expr});")
    return "#include <asm/unaligned.h>\n" + source


def prepare_io(tree):
    config = (tree / "include/linux/autoconf.h").read_text()
    enabled = set(re.findall(r"^#define CONFIG_(\w+) 1$", config, re.M))
    if {"CPU_BIG_ENDIAN", "WIRELESS_EXT", "PROC_FS", "NET", "PRINTK", "DETECT_SOFTLOCKUP"} - enabled:
        raise ValueError("unverified I/O configuration")
    asm = (tree / "arch/rlx/include/asm/unaligned.h").read_text()
    if asm.count("be_struct.h") != 1:
        raise ValueError("unexpected alignment header")
    for path, text in (
        ("asm/unaligned.h", asm.replace("be_struct.h", "be_byteshift.h")),
        ("linux/unaligned/be_byteshift.h", byte_header((tree / "include/linux/unaligned/be_byteshift.h").read_text())),
        ("gen_estimator.c", estimator_reads((tree / BYTE_READS[1]).read_text()))):
        dest = tree / "io-compat" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text)


DEVICE_CORE = ("arch/rlx/mm/ioremap.c",) + tuple(
    f"drivers/base/{name}.c" for name in "core init dd bus driver platform map cpu firmware".split())
PCI_DRIVERS = tuple(f"drivers/pci/{name}.c" for name in
                    "pci pci-driver pci-sysfs search setup-res quirks proc slot rom remove".split())
SYSFS = tuple(f"fs/sysfs/{name}.c" for name in "inode file dir symlink mount bin group".split())
DEVICE_INPUTS = DEVICE_CORE + PCI_DRIVERS + SYSFS + ("drivers/base/power/power.h", "fs/sysfs/sysfs.h")
PCI_EXPORTS = {"pci_enable_device", "pci_find_bus", "pci_get_device", "pci_assign_resource",
               "pci_remove_bus_device"}


def device_sources(config, pci):
    enabled = set(re.findall(r"^#define CONFIG_(\w+) 1$", config, re.M))
    if ("PCI" in enabled) != pci or {"SYSFS", "PROC_FS", "MMU"} - enabled:
        raise ValueError("unexpected device configuration")
    return DEVICE_CORE + (PCI_DRIVERS if pci else ())


def check_devices(symbols, pci):
    check_exports(symbols, {"__ioremap", "__iounmap", "driver_init", "device_add",
                            "bus_find_device", "platform_device_register"})
    if pci:
        check_exports(symbols, PCI_EXPORTS)
    elif any(line.split()[-1] in PCI_EXPORTS for line in symbols.splitlines() if line.strip()):
        raise ValueError("unexpected PCI dependencies or definitions")


def add_foundation(tree, cc, flags, run, scan, linked, stage="foundation", pci=False):
    """Compile one cumulative diagnostic stage in the temporary tree."""
    previous, sources = {
        "foundation": ("runtime", FOUNDATION),
        "kernel_services": ("foundation", KERNEL_SERVICES),
        "io": ("kernel_services", IO_SOURCES),
        "devices": ("io", DEVICE_CORE),
        "sysfs": ("devices", SYSFS),
    }[stage]
    if stage == "devices":
        sources = device_sources((tree / "include/linux/autoconf.h").read_text(), pci)
    controls = {}
    if stage == "io":
        prepare_io(tree)
    if stage == "kernel_services":
        header = time_header((tree / "kernel/timeconst.pl").read_text(),
                             (tree / "include/linux/autoconf.h").read_text())
        (tree / "kernel/timeconst.h").write_text(header)
    def build(path):
        obj = stage + "-" + path.replace("/", "_") + ".o"
        name = (tree / path).stem.replace("-", "_")
        opts = [*flags, "-Iarch/rlx", '-DKBUILD_MODNAME="' + name + '"', "-c", "-o"]
        if path in BYTE_READS:
            control = "original-" + obj
            run([cc, *opts, control, path], tree)
            controls[path] = scan((tree / control).read_bytes())["forbidden_instruction_counts"]
            opts.insert(0, "-Iio-compat")
            if path == BYTE_READS[1]:
                path = "io-compat/gen_estimator.c"
        _, log = run([cc, *opts, obj, path], tree)
        return obj, log.count("warning:")
    with ThreadPoolExecutor(max_workers=3) as pool:
        compiled = list(pool.map(build, sources))
    output = stage + "-partial.o"
    run(["mips-linux-gnu-ld", "-r", "-o", output, previous + "-partial.o",
         *(obj for obj, _ in compiled)], tree)
    result = scan((tree / output).read_bytes())
    if result["forbidden_instruction_counts"] or result["cache_operations"] != linked["cache_operations"]:
        raise ValueError("unexpected foundation instructions")
    symbols = run(["mips-linux-gnu-nm", output], tree)[0]
    verify_boot(tree, run, symbols)
    verify_runtime(symbols)
    check_network_calls(tree, run, symbols)
    check_exports(symbols, {"build_tlb_refill_handler", "local_flush_tlb_all", "kobject_get",
                            "hrtimers_init", "kthread_create", "init_srcu_struct", "kstrdup",
                            "kvasprintf", "radix_tree_init", "parse_args", "kick_watchdog"})
    if stage == "io":
        result["original_instructions"] = {path: controls[path] for path in BYTE_READS}
        check_exports(symbols, {"sk_run_filter", "gen_kill_estimator", "wext_handle_ioctl",
                                "sk_alloc", "proc_mkdir", "show_mem", "out_of_memory", "printk",
                                "devres_alloc", "softlockup_tick", "seq_open_net", "dst_init"})
    if stage != "foundation":
        check_exports(symbols, {"rcu_init", "call_rcu", "down_read", "tick_init", "seq_read",
                                "panic", "pidmap_init", "jiffies_to_msecs", "note_interrupt",
                                "search_exception_tables", "sort_main_extable", "put_page"})
    result.update(unresolved=verify_symbols(symbols), warning_count=sum(n for _, n in compiled),
                  added_sources=list(sources), bootable=False,
                  final_link=final_link_diagnostic(tree, cc, flags, run, output))
    return result
