"""Compare final-link diagnostics for the related BSP, never emit firmware."""
import argparse
import json
from pathlib import Path

from scripts.audit_rlx_objects import audit
from scripts.rlx_link import FOUNDATION, KERNEL_SERVICES, IO_SOURCES, BYTE_READS, DEVICE_CORE, PCI_DRIVERS, SYSFS

PROFILES = {(flash, pci) for flash in ("4M_FLASH", "8M_FLASH") for pci in (False, True)}
REMOVED = {"ATM_QoS_Interpolate", "Idle", "Reset_Sar", "enable_sar_fastskb",
           "private_data_pool", "pvt_data_pool_consumer", "pvt_data_pool_producer"}


def index(report):
    profiles = {}
    controls = []
    for row in report["scenarios"]:
        key = row["flash_hypothesis"], row["pci_single_controller"]
        if row["negative_uls_control"]:
            if row["strict_instruction_gate_passed"] or row["partial_link"] is not None:
                raise ValueError("invalid instruction control")
            controls.append(key)
        else:
            if key in profiles or not row["strict_instruction_gate_passed"]:
                raise ValueError("duplicate or rejected profile")
            profiles[key] = row["partial_link"]
    if set(profiles) != PROFILES or controls != [("4M_FLASH", False)]:
        raise ValueError("incomplete profile matrix")
    return profiles


def checked_stage(stage, sources):
    if stage["added_sources"] != list(sources) or stage["forbidden_instruction_counts"]:
        raise ValueError("unexpected stage inputs or instructions")
    final = stage["final_link"]
    missing = set(final["undefined_references"])
    if final["image_retained"] or bool(final["link_exit_code"]) != bool(missing):
        raise ValueError("unexpected stage link result")
    return missing


def compare(reference, repeater):
    result = {"flash_allowed": False, "bootable": False, "profiles": [],
              "dsl_dependencies_removed": sorted(REMOVED)}
    for field in ("source_sha256", "compiler", "objdump", "flags"):
        if reference[field] != repeater[field]:
            raise ValueError("different " + field)
        result[field] = reference[field]
    baseline, trial = index(reference), index(repeater)
    for key in sorted(PROFILES):
        first = baseline[key]["extensions"]["runtime"]["final_link"]
        stages = trial[key]["extensions"]
        extra = stages["foundation"]
        if extra["added_sources"] != list(FOUNDATION) or extra["forbidden_instruction_counts"]:
            raise ValueError("unexpected foundation")
        foundation = set(extra["final_link"]["undefined_references"])
        services = stages["kernel_services"]
        if services["added_sources"] != list(KERNEL_SERVICES) or services["forbidden_instruction_counts"]:
            raise ValueError("unexpected kernel services")
        prior = set(services["final_link"]["undefined_references"])
        io = stages["io"]
        io_missing = checked_stage(io, IO_SOURCES)
        devices = stages["devices"]
        device_missing = checked_stage(devices, DEVICE_CORE + (PCI_DRIVERS if key[1] else ()))
        sysfs = stages["sysfs"]
        after = checked_stage(sysfs, SYSFS)
        if (device_missing | after) & {"device_add", "driver_init", "pci_enable_device", "pci_get_device"}:
            raise ValueError("device model regression")
        if after & {"sysfs_create_dir", "sysfs_create_file", "sysfs_create_group", "sysfs_create_link"}:
            raise ValueError("sysfs regression")
        if set(io["original_instructions"]) != set(BYTE_READS):
            raise ValueError("incomplete original instruction controls")
        final = sysfs["final_link"]
        before = set(first["undefined_references"])
        middle = set(stages["runtime"]["final_link"]["undefined_references"])
        later = io_missing | device_missing | after
        if before - middle != REMOVED or middle - before or (foundation | prior | later) & REMOVED:
            raise ValueError("unexpected DSL dependency change")
        if len(prior) >= len(foundation) or (prior | later) & {"call_rcu", "seq_read", "tick_init", "panic"}:
            raise ValueError("kernel service regression")
        if len(io_missing) >= len(prior) or later & {"sk_filter", "gen_kill_estimator", "sk_alloc", "proc_mkdir"}:
            raise ValueError("I/O regression")
        count = len(trial[key]["inputs"]) + sum(len(s["added_sources"]) for s in stages.values())
        result["profiles"].append(dict(
            flash_hypothesis=key[0], pci_single_controller=key[1], objects=count,
            reference_missing=len(before), without_dsl_missing=len(middle), final_missing=len(after),
            resolved=sorted(middle-after), introduced=sorted(after-middle),
            foundation_missing=len(foundation), services_resolved=sorted(foundation-prior),
            services_introduced=sorted(prior-foundation),
            services_missing=len(prior), io_resolved=sorted(prior-io_missing),
            io_introduced=sorted(io_missing-prior), io_warnings=io["warning_count"],
            io_missing=len(io_missing), devices_resolved=sorted(io_missing-device_missing),
            devices_introduced=sorted(device_missing-io_missing), devices_warnings=devices["warning_count"],
            devices_missing=len(device_missing), sysfs_resolved=sorted(device_missing-after),
            sysfs_introduced=sorted(after-device_missing), sysfs_warnings=sysfs["warning_count"],
            original_instructions={k: io["original_instructions"][k] for k in BYTE_READS},
            final_forbidden_instructions=sysfs["forbidden_instruction_counts"],
            partial_sha256=sysfs["sha256"], executable_words=sysfs["executable_words"],
            service_warnings=services["warning_count"],
            additional_warnings=extra["warning_count"], link_exit_code=final["link_exit_code"],
            rwx_warning=final["rwx_warning"], image_retained=final["image_retained"]))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--cc", default="mips-linux-gnu-gcc")
    args = parser.parse_args()
    print(json.dumps(compare(json.loads(args.baseline.read_text()),
                             audit(args.archive, args.cc, "mips-linux-gnu-objdump", repeater=True)), indent=2))
