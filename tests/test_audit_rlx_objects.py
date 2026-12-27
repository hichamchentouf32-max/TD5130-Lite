import struct
import unittest

from scripts.audit_rlx_objects import parse_offsets, scan_object


def fixture(words=(0, 0x8c880000), flags=0x1001, endian=2, section_flags=6):
    code = struct.pack(">" + "I"*len(words), *words)
    shoff = 52+len(code)
    ident = b"\x7fELF" + bytes((1, endian, 1)) + bytes(9)
    header = struct.pack(">HHIIIIIHHHHHH", 1, 8, 1, 0, 0, shoff, flags, 52, 0, 0, 40, 2, 0)
    section = struct.pack(">10I", 0, 1, section_flags, 0, 52, len(code), 0, 0, 4, 0)
    return ident+header+code+bytes(40)+section


class ProbeTests(unittest.TestCase):
    def test_real_marker_format(self):
        self.assertEqual(parse_offsets("->#comment\n->A 0 offsetof(x,y)\n->B $564 offsetof(z,w)\n->", {"A","B"}),
                         {"A":0,"B":564})

    def test_missing_offset(self):
        with self.assertRaises(ValueError):
            parse_offsets("->A 4 expr", {"B"})

    def test_reject_duplicate_or_malformed(self):
        for s in ("->A 4 x\n->A 8 y", "->A x expr", "->A -1 expr"):
            with self.subTest(s=s), self.assertRaises(ValueError):
                parse_offsets(s, {"A"})

    def test_strict_clean(self):
        r = scan_object(fixture())
        self.assertEqual(r["executable_words"], 2)
        self.assertEqual(r["forbidden_instruction_counts"], {})

    def test_every_forbidden_opcode_and_sync(self):
        ops = (0x22, 0x26, 0x2a, 0x2e, 0x30, 0x38, 0x34, 0x3c)
        r = scan_object(fixture(tuple(x << 26 for x in ops)+(0xf,)))
        self.assertEqual(r["forbidden_instruction_counts"], dict.fromkeys(
            ("lwl","lwr","swl","swr","ll","sc","lld","scd","sync"), 1))

    def test_reject_wrong_metadata(self):
        for data in (fixture(flags=0x50001001), fixture(endian=1),
                     fixture(flags=0x100), fixture(section_flags=2), fixture()[:-1]):
            with self.subTest(data=data[:8]), self.assertRaises(ValueError):
                scan_object(data)

    def test_no_executable_words(self):
        with self.assertRaises(ValueError):
            scan_object(fixture(()))


class IntegrationTests(unittest.TestCase):
    def test_cache_subcodes(self):
        words = tuple((0x2f << 26) | (op << 16) for op in (16, 21, 21, 25))
        self.assertEqual(scan_object(fixture(words))["cache_operations"], {"16":1, "21":2, "25":1})

    def test_scoped_assembler_mode(self):
        from scripts.rlx_link import scope_cache
        source = "nop\ncache 16, 0($4)\ncache 21, 0($5)\ncache 25, 0($6)\nnop"
        scoped, counts = scope_cache(source)
        self.assertEqual(sum(counts.values()), 3)
        self.assertEqual(scoped.replace(".set push\n.set mips3\n", "").replace("\n.set pop", ""), source)
        self.assertEqual(scoped.count(".set pop"), 3)

    def test_missing_cache_op(self):
        from scripts.rlx_link import scope_cache
        with self.assertRaises(ValueError):
            scope_cache("cache 16, 0($4)")

    def test_alias_drift(self):
        from scripts.rlx_link import page_aliases
        with self.assertRaises(ValueError):
            page_aliases('void clear_page(void *p) __attribute__((alias("wrong")));')

    def test_weak_cache_init_insufficient(self):
        from scripts.rlx_link import verify_symbols
        with self.assertRaisesRegex(ValueError, "rlx_cache_init"):
            verify_symbols("         w rlx_cache_init")

    def test_pci_guard_requires_matching_registration(self):
        from scripts.rlx_link import single_controller
        with self.assertRaises(ValueError):
            single_controller("return BSP_PCIE2_IRQ;")


class EthernetTests(unittest.TestCase):
    def test_only_global_text_definitions_satisfy_link(self):
        from scripts.rlx_link import check_exports
        check_exports("00000000 T swNic_send\n00001000 T swNic_receive",
                      {"swNic_send", "swNic_receive"})

    def test_missing_weak_local_and_data_symbols_rejected(self):
        from scripts.rlx_link import check_exports
        for symbol in ("", " U swNic_send", "0000 W swNic_send", "0000 t swNic_send",
                       "0000 B swNic_send", "0000 T _swNic_send"):
            with self.subTest(symbol=symbol), self.assertRaises(ValueError):
                check_exports(symbol, {"swNic_send"})

    def test_recorded_links(self):
        import json
        from pathlib import Path
        path = Path(__file__).resolve().parents[1] / "research/RLX_OBJECT_PROBE.json"
        scenarios = json.loads(path.read_text())["scenarios"]
        self.assertEqual(len(scenarios), 5)
        for s in scenarios:
            link = s["partial_link"]
            if s["negative_uls_control"]:
                self.assertIsNone(link)
                continue
            previous = set(link["unresolved"])
            for stage in ("support", "ethernet", "switch", "external", "services", "net_core", "boot", "runtime"):
                result = link["extensions"][stage]
                current = set(result["unresolved"])
                self.assertEqual(sorted(previous-current), result["resolved"])
                self.assertEqual(sorted(current-previous), result["new_dependencies"])
                self.assertFalse(result["bootable"])
                self.assertFalse(result["forbidden_instruction_counts"])
                previous = current
            self.assertTrue({"kick_watchdog", "watchdog_enable"}.issubset(
                link["extensions"]["support"]["resolved"]))
            if s["pci_single_controller"]:
                self.assertTrue({"register_pci_controller", "__udelay"}.issubset(
                    link["extensions"]["support"]["resolved"]))


class SwitchTests(unittest.TestCase):
    def test_mac_copy_replacements_are_scoped(self):
        from scripts.rlx_link import adapt_switch
        source = "entry->macAddr = netif->macAddr;\n" * 2
        self.assertEqual(adapt_switch("rtl865x_netif", source).count("sizeof(entry->macAddr)"), 2)
        self.assertEqual(adapt_switch("unrelated", source), source)
        with self.assertRaises(ValueError):
            adapt_switch("rtl865x_netif", source * 2)

    def test_pinmux_only_for_matching_board(self):
        from scripts.rlx_link import adapt_switch
        text = ("cachedDA=*((ether_addr_t *)dmac);\n/* Turn on all ethernet leds */\n"
                "BSP_LEDS0_GPH4 BSP_MISC_PINMUX BSP_MISC_PINMUX\n//MAC Control (0xBC803000)\n")
        fixed = adapt_switch("rtl865x_asicL2", text)
        self.assertIn("memcpy(&cachedDA, dmac, sizeof(cachedDA));", fixed)
        self.assertIn("#ifdef CONFIG_RLE0412", fixed)
        self.assertIn("#endif\n//MAC Control", fixed)
        with self.assertRaises(ValueError):
            adapt_switch("rtl865x_asicL2", text.replace("BSP_LEDS0_GPH4", "unknown"))

    def test_switch_manifest(self):
        from scripts.rlx_link import SWITCH
        from pathlib import Path
        self.assertEqual(len(SWITCH), 21)
        self.assertEqual(len({Path(f).stem for f in SWITCH}), 21)

    def test_recorded_switch_coverage(self):
        import json
        from pathlib import Path
        from scripts.rlx_link import SWITCH, EXTERNAL
        report = json.loads((Path(__file__).resolve().parents[1] / "research/RLX_OBJECT_PROBE.json").read_text())
        profiles = set()
        for s in report["scenarios"]:
            if s["negative_uls_control"]:
                continue
            profiles.add((s["flash_hypothesis"], s["pci_single_controller"]))
            steps = s["partial_link"]["extensions"]
            self.assertEqual(steps["switch"]["added_sources"], list(SWITCH))
            self.assertEqual(steps["external"]["added_sources"], list(EXTERNAL))
            self.assertTrue({"rtl865x_initAsicL2", "rtl865x_initNetifTable", "rtl865x_initVlanTable"}
                            <= set(steps["switch"]["resolved"]))
            self.assertTrue({"RL6000_read", "RL6000_write", "RL6000_vlan_set"}
                            <= set(steps["external"]["resolved"]))
            self.assertEqual(steps["external"]["cache_operations"], s["partial_link"]["cache_operations"])
        self.assertEqual(profiles, {(f, pci) for f in ("4M_FLASH", "8M_FLASH") for pci in (False, True)})


class NetworkTests(unittest.TestCase):
    def test_ethernet_fallback(self):
        from scripts.rlx_link import ethernet_comparison
        source = "\n".join("compare_ether_addr_64bits(eth->h_dest, dev->" + field + ")"
                           for field in ("broadcast", "dev_addr"))
        self.assertEqual(ethernet_comparison(source, []), source.replace("_64bits", ""))
        with self.assertRaises(ValueError):
            ethernet_comparison(source, ["#define CONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS 1"])
        with self.assertRaises(ValueError):
            ethernet_comparison(source.replace("broadcast", "unknown"), [])

    def test_direct_calls_and_definitions_required(self):
        from scripts.rlx_link import NETWORK_CALLS, check_network_calls
        def dump(args, tree):
            return "\n".join("00000004 R_MIPS_26 " + name for name in NETWORK_CALLS[args[-1]]), ""
        functions = set.union(*NETWORK_CALLS.values())
        symbols = "\n".join("00000000 T " + name for name in functions)
        check_network_calls(None, dump, symbols)
        with self.assertRaises(ValueError):
            check_network_calls(None, dump, symbols.replace(" T netif_rx", " B netif_rx"))
        for bad in ("R_MIPS_32 netif_rx", "R_MIPS_26 netif_rx_extra", "R_MIPS_26 netif_rx+4"):
            def changed(args, tree):
                return dump(args, tree)[0].replace("R_MIPS_26 netif_rx", bad), ""
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                check_network_calls(None, changed, symbols)

    def test_profile_specific_services(self):
        import json
        from pathlib import Path
        from scripts.rlx_link import CORE_LIB, PCI_SERVICES, NET_CORE
        report = json.loads((Path(__file__).resolve().parents[1] / "research/RLX_OBJECT_PROBE.json").read_text())
        for profile in report["scenarios"]:
            if profile["negative_uls_control"]:
                continue
            stages = profile["partial_link"]["extensions"]
            services = stages["services"]
            core = stages["net_core"]
            pci = profile["pci_single_controller"]
            self.assertEqual(services["added_sources"], list(CORE_LIB + (PCI_SERVICES if pci else ())))
            self.assertEqual(core["added_sources"], list(NET_CORE))
            self.assertTrue({"register_netdev", "netif_rx", "dev_queue_xmit", "eth_type_trans", "__alloc_skb"}
                            <= set(core["resolved"]))
            self.assertEqual("pci_scan_bus_parented" in services["resolved"], pci)


class BootTests(unittest.TestCase):
    def test_startup_branches(self):
        from scripts.rlx_link import BOOT_CALLS, check_direct_calls
        functions = set.union(*BOOT_CALLS.values())
        symbols = "\n".join("00000000 T " + name for name in functions)
        def dump(args, tree):
            return "\n".join("00000000 R_MIPS_26 " + name for name in BOOT_CALLS[args[-1]]), ""
        check_direct_calls(None, dump, symbols, BOOT_CALLS)
        for target in functions:
            def broken(args, tree):
                return dump(args, tree)[0].replace(" " + target, " missing"), ""
            with self.subTest(target=target), self.assertRaises(ValueError):
                check_direct_calls(None, broken, symbols, BOOT_CALLS)

    def test_boot_data_are_defined(self):
        from scripts.rlx_link import verify_boot, BOOT_CALLS
        def dump(args, tree):
            return "\n".join("00000000 R_MIPS_26 " + name for name in BOOT_CALLS[args[-1]]), ""
        functions = set.union(*BOOT_CALLS.values()) | set(
            "kernel_entry ret_from_irq init_bootmem __get_free_pages free_pages __kmalloc irq_enter "
            "irq_exit handle_level_irq request_threaded_irq clockevents_register_device add_timer".split())
        symbols = "\n".join("00000000 T " + name for name in functions)
        data = "kernelsp init_thread_union init_task cpu_data fw_arg0".split()
        symbols += "".join("\n00000000 D " + name for name in data)
        verify_boot(None, dump, symbols)
        for name in data:
            with self.subTest(name=name), self.assertRaises(ValueError):
                verify_boot(None, dump, symbols.replace(" D " + name, " T " + name))

    def test_integrated_boot_profiles(self):
        import json
        from pathlib import Path
        from scripts.rlx_link import BOOT
        report = json.loads((Path(__file__).resolve().parents[1] / "research/RLX_OBJECT_PROBE.json").read_text())
        for profile in report["scenarios"]:
            if profile["negative_uls_control"]:
                continue
            stages = profile["partial_link"]["extensions"]
            boot = stages["boot"]
            self.assertEqual(list(BOOT), boot["added_sources"])
            self.assertTrue({"__kmalloc", "free_pages", "irq_enter", "irq_exit", "add_timer"}
                            <= set(boot["resolved"]))
            self.assertNotIn("start_kernel", boot["unresolved"])
            self.assertEqual(boot["cache_operations"], stages["net_core"]["cache_operations"])
            self.assertGreater(boot["executable_words"], stages["net_core"]["executable_words"])

    def test_executable_report_is_distinct_from_partial_link(self):
        import json
        from pathlib import Path
        data = json.loads((Path(__file__).resolve().parents[1] / "research/RLX_OBJECT_PROBE.json").read_text())
        for s in data["scenarios"]:
            if s["negative_uls_control"]:
                continue
            boot = s["partial_link"]["extensions"]["boot"]
            final = boot["final_link"]
            self.assertFalse(final["image_retained"])
            self.assertEqual(bool(final["link_exit_code"]), bool(final["undefined_references"]))
            layout = {"__bss_start", "__bss_stop", "__iram", "__iram_end"}
            self.assertTrue(layout <= set(boot["unresolved"]))
            self.assertFalse(layout.intersection(final["undefined_references"]))


class RuntimeTests(unittest.TestCase):
    def test_runtime_definitions(self):
        from scripts.rlx_link import verify_runtime
        symbols = "\n".join("00000004 T " + name for name in (
            "schedule sched_init sched_clock_init __wake_up prepare_to_wait queue_work "
            "mutex_lock __vmalloc paging_init cpu_idle set_cpu_online").split())
        symbols += "\n00001000 B swapper_pg_dir"
        verify_runtime(symbols)
        for bad in (symbols.replace(" B ", " U "), symbols.replace(" T schedule", " W schedule")):
            with self.assertRaises(ValueError):
                verify_runtime(bad)

    def test_runtime_profile(self):
        from pathlib import Path
        import json
        from scripts.rlx_link import RUNTIME
        root = Path(__file__).resolve().parents[1] / "research"
        for s in json.loads((root / "RLX_OBJECT_PROBE.json").read_text())["scenarios"]:
            if s["negative_uls_control"]:
                continue
            stage = s["partial_link"]["extensions"]["runtime"]
            self.assertEqual(stage["added_sources"], list(RUNTIME))
            self.assertTrue({"schedule", "swapper_pg_dir", "__vmalloc", "cpu_idle", "mutex_lock"}
                            <= set(stage["resolved"]))
            final = stage["final_link"]
            self.assertFalse(final["image_retained"])
            self.assertEqual(bool(final["link_exit_code"]), bool(final["undefined_references"]))

    def test_no_dsl_configuration(self):
        from scripts.rlx_repeater import validate_config, ON
        enabled = "".join("#define CONFIG_" + key + " 1\n" for key in ON)
        validate_config(enabled)
        for bad in (enabled + "#define CONFIG_ATM_MODULE 1\n",
                    enabled + "#define CONFIG_DEV_xDSL 1\n", enabled.replace("RTL8192CD", "UNKNOWN")):
            with self.assertRaises(ValueError):
                validate_config(bad)

    def test_watchdog_guard_is_local(self):
        from scripts.rlx_repeater import guard_watchdog
        text = "Reset_Sar();\n Idle(200000);\nREG32(BSP_WDTCNR) = WDTKICK;\n"
        fixed = guard_watchdog(text)
        self.assertEqual(fixed, "#ifdef CONFIG_RTL8676_SAR\nReset_Sar();\n Idle(200000);\n#endif\nREG32(BSP_WDTCNR) = WDTKICK;\n")
        for bad in (text * 2, text.replace("Idle", "Other"), text.replace("WDTKICK", "OTHER")):
            with self.assertRaises(ValueError):
                guard_watchdog(bad)

    def test_repeater_reference(self):
        import json
        from pathlib import Path
        from scripts.rlx_repeater import BLOB, SOURCES
        root = Path(__file__).resolve().parents[1] / "research"
        report = json.loads((root / "RLX_REPEATER_PROBE.json").read_text())
        self.assertEqual(report["prebuilt_adsl"]["sha256"], BLOB)
        self.assertFalse(report["prebuilt_adsl"]["linked"])
        self.assertFalse(report["flash_allowed"])
        self.assertEqual(len(report["profiles"]), 2)
        for profile in report["profiles"]:
            self.assertEqual(profile["objects"][SOURCES[1]]["dsl_references"], ["Idle", "Reset_Sar"])
            self.assertFalse(profile["guarded_watchdog"]["dsl_references"])
            self.assertFalse(profile["guarded_watchdog"]["forbidden_instruction_counts"])
