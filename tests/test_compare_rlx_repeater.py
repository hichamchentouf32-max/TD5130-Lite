import json
import unittest
from pathlib import Path

from scripts.rlx_link import device_sources, DEVICE_CORE, PCI_DRIVERS, time_header, byte_header, estimator_reads, BYTE_READS
from scripts.compare_rlx_repeater import PROFILES, REMOVED, compare, index, checked_stage


class RepeaterComparison(unittest.TestCase):
    root = Path(__file__).resolve().parents[1] / "research"

    def setUp(self):
        self.base = json.loads((self.root / "RLX_OBJECT_PROBE.json").read_text())

    def test_profiles(self):
        r = json.loads((self.root / "RLX_REPEATER_LINK.json").read_text())
        self.assertFalse(r["bootable"] or r["flash_allowed"])
        self.assertEqual(set(r["dsl_dependencies_removed"]), REMOVED)
        profiles = index(self.base)
        self.assertEqual(len(r["profiles"]), 4)
        self.assertEqual({(p["flash_hypothesis"], p["pci_single_controller"]) for p in r["profiles"]}, PROFILES)
        for p in r["profiles"]:
            key = p["flash_hypothesis"], p["pci_single_controller"]
            old = set(profiles[key]["extensions"]["runtime"]["final_link"]["undefined_references"])
            self.assertEqual(len(old), p["reference_missing"])
            self.assertTrue(REMOVED <= old)
            pending = old - REMOVED
            self.assertEqual(len(pending), p["without_dsl_missing"])
            self.assertTrue(set(p["resolved"]) <= pending)
            self.assertFalse(set(p["introduced"]) & old)
            self.assertEqual(len(pending - set(p["resolved"]) | set(p["introduced"])), p["final_missing"])
            self.assertLess(p["final_missing"], len(pending))
            self.assertEqual(p["objects"], 206 if key[1] else 188)
            final = pending - set(p["resolved"]) | set(p["introduced"])
            self.assertFalse(p["final_forbidden_instructions"])
            self.assertEqual(set(p["original_instructions"]), set(BYTE_READS))
            self.assertTrue({"sysfs_create_file", "sysfs_create_dir", "sysfs_create_group"} <= set(p["sysfs_resolved"]))
            self.assertTrue({"device_add", "driver_init", "get_device"} <= set(p["devices_resolved"]))
            self.assertEqual("pci_enable_device" in p["devices_resolved"], key[1])
            for stage, previous in (("sysfs", "devices"), ("devices", "io")):
                removed = set(p[stage + "_resolved"])
                introduced = set(p[stage + "_introduced"])
                self.assertFalse(final & removed)
                self.assertTrue(introduced <= final)
                final = (final - introduced) | removed
                self.assertEqual(len(final), p[previous + "_missing"])
            resolved = set(p["io_resolved"])
            added = set(p["io_introduced"])
            self.assertTrue({"sk_filter", "gen_kill_estimator", "proc_mkdir", "sk_alloc", "printk"} <= resolved)
            self.assertFalse(final & resolved)
            self.assertTrue(added <= final)
            self.assertLess(len(final), p["services_missing"])
            final = (final - added) | resolved
            self.assertEqual(len(final), p["services_missing"])
            removed = set(p["services_resolved"])
            introduced = set(p["services_introduced"])
            self.assertTrue({"panic", "tick_init", "seq_read", "call_rcu"} <= removed)
            self.assertFalse(final & removed)
            self.assertTrue(introduced <= final)
            self.assertEqual(len((final - introduced) | removed), p["foundation_missing"])
            self.assertLess(len(final), p["foundation_missing"])
            self.assertFalse(p["image_retained"])
            self.assertNotEqual(p["link_exit_code"], 0)

    def test_duplicate(self):
        self.base["scenarios"].append(self.base["scenarios"][0])
        with self.assertRaises(ValueError):
            index(self.base)

    def test_control(self):
        next(s for s in self.base["scenarios"] if s["negative_uls_control"])["strict_instruction_gate_passed"] = True
        with self.assertRaises(ValueError):
            index(self.base)

    def test_different_compiler(self):
        with self.assertRaises(ValueError):
            compare(self.base, dict(self.base, compiler="other"))


class TimeConstants(unittest.TestCase):
    config = "#define CONFIG_HZ 100\n" + "".join(
        f"#define CONFIG_{name} 1\n" for name in
        ("CLASSIC_RCU", "RWSEM_GENERIC_SPINLOCK", "GENERIC_CLOCKEVENTS", "PROC_FS"))
    table = "], 100 => [" + ",".join(str(n) for n in range(1, 21)) + ",]"

    def test_order_and_types(self):
        header = time_header(self.table, self.config)
        self.assertEqual(header.count("#define "), 20)
        self.assertIn("#define HZ_TO_MSEC_MUL32 U64_C(1)\n", header)
        self.assertIn("#define MSEC_TO_HZ_SHR32 8\n", header)
        self.assertIn("#define USEC_TO_HZ_DEN U64_C(20)\n", header)

    def test_bad_rows(self):
        for bad in ("", self.table * 2, self.table.replace("20,", ""), self.table.replace("20,", "expr,")):
            with self.assertRaises(ValueError):
                time_header(bad, self.config)

    def test_config_mismatch(self):
        for name in ("100", "CLASSIC_RCU", "PROC_FS", "GENERIC_CLOCKEVENTS", "RWSEM_GENERIC_SPINLOCK"):
            with self.assertRaises(ValueError):
                time_header(self.table, self.config.replace(name, "OTHER"))


class ByteReads(unittest.TestCase):
    source = "\n".join(f"x = {base}->{field};" for base in ("e->bstats", "bstats")
                       for field in ("bytes", "packets"))

    def test_packed_counters(self):
        adapted = estimator_reads(self.source)
        for base in ("e->bstats", "bstats"):
            self.assertIn(f"get_unaligned_be64(&{base}->bytes);", adapted)
            self.assertIn(f"get_unaligned_be32(&{base}->packets);", adapted)

    def test_unexpected_counter_layout(self):
        for source in (self.source * 2, self.source.replace("packets", "other")):
            with self.assertRaises(ValueError):
                estimator_reads(source)

    def test_load_width(self):
        original = "const u8 *p\n" * 3 + "return p[0] << 24;"
        adapted = byte_header(original)
        self.assertEqual(adapted.count("const volatile u8 *p"), 3)
        self.assertIn("(u32)p[0] << 24", adapted)
        with self.assertRaises(ValueError):
            byte_header(adapted)


class DeviceStages(unittest.TestCase):
    config = "#define CONFIG_MMU 1\n#define CONFIG_SYSFS 1\n#define CONFIG_PROC_FS 1\n"
    pci = "#define CONFIG_PCI 1\n"

    def test_selection(self):
        self.assertEqual(device_sources(self.config, False), DEVICE_CORE)
        self.assertEqual(device_sources(self.config + self.pci, True), DEVICE_CORE + PCI_DRIVERS)

    def test_mismatched_config(self):
        for config, pci in ((self.config, True), (self.config + self.pci, False),
                            (self.config.replace("SYSFS", "OTHER"), False)):
            with self.assertRaises(ValueError):
                device_sources(config, pci)

    def test_stage_guards(self):
        final = dict(undefined_references=["device_add"], image_retained=False, link_exit_code=1)
        stage = dict(added_sources=list(DEVICE_CORE), forbidden_instruction_counts={}, final_link=final)
        self.assertEqual(checked_stage(stage, DEVICE_CORE), {"device_add"})
        for change in (dict(added_sources=list(PCI_DRIVERS)),
                       dict(forbidden_instruction_counts={"lwl": 1}),
                       dict(final_link=dict(final, image_retained=True)),
                       dict(final_link=dict(final, link_exit_code=0))):
            with self.assertRaises(ValueError):
                checked_stage(dict(stage, **change), DEVICE_CORE)
