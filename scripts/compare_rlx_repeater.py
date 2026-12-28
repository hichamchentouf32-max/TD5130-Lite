"""Compare final-link diagnostics for the related BSP, never emit firmware."""
import argparse
import json
from pathlib import Path

from scripts.audit_rlx_objects import audit
from scripts.rlx_link import FOUNDATION, KERNEL_SERVICES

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
        final = services["final_link"]
        before, middle, after = [set(stage["undefined_references"]) for stage in
                                 (first, stages["runtime"]["final_link"], final)]
        if before - middle != REMOVED or middle - before or (foundation | after) & REMOVED:
            raise ValueError("unexpected DSL dependency change")
        if final["image_retained"] or bool(final["link_exit_code"]) != bool(after):
            raise ValueError("unexpected final link result")
        if len(after) >= len(foundation) or after & {"call_rcu", "seq_read", "tick_init", "panic"}:
            raise ValueError("kernel service regression")
        count = len(trial[key]["inputs"]) + sum(len(s["added_sources"]) for s in stages.values())
        result["profiles"].append(dict(
            flash_hypothesis=key[0], pci_single_controller=key[1], objects=count,
            reference_missing=len(before), without_dsl_missing=len(middle), final_missing=len(after),
            resolved=sorted(middle-after), introduced=sorted(after-middle),
            foundation_missing=len(foundation), services_resolved=sorted(foundation-after),
            services_introduced=sorted(after-foundation),
            partial_sha256=services["sha256"], executable_words=services["executable_words"],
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
