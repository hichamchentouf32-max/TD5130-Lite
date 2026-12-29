"""Offline whitelist-based identification of a saved boot log or cpuinfo.

A fixed kernel system label is not an observed chip marking. Numeric PRID
matches are reference hints only; never infer actual SoC or permit flash.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
from scripts.boot_transport import hints

MAX_CAPTURE = 512 * 1024
ROOT = Path(__file__).resolve().parents[1]
PREFIX = r"(?:\[\s*\d+(?:\.\d+)?\]\s*)?"
SYSTEM = re.compile(PREFIX + r"system type\s*:\s*(RTL867[0-9])\s*", re.I)
CPU_HEX = re.compile(PREFIX + r"CPU revision is:\s*(?:0x)?([0-9a-f]{8})\s*", re.I)
CPU_DEC = re.compile(PREFIX + r"cpu model\s*:\s*(\d{1,10})\s*", re.I)
KERNEL = re.compile(PREFIX + r"Linux version\s+(\d+\.\d+\.\d+(?:\.[0-9]+)?(?:[-._][A-Za-z0-9.-]{1,48})?)(?:\s.*)?", re.I)


def inspect(raw, reference):
    if not 0 < len(raw) <= MAX_CAPTURE:
        raise ValueError("empty or oversized capture")
    # UART may contain damaged/non-UTF8 bytes. Never echo unmatched content.
    text = raw.decode("utf-8", errors="replace")
    systems, hexa, decimal, kernels = set(), set(), set(), set()
    for line in text.splitlines():
        line = line.strip()
        for regex, target, convert in ((SYSTEM, systems, str.upper),
                                       (CPU_HEX, hexa, lambda x: int(x, 16)),
                                       (CPU_DEC, decimal, int),
                                       (KERNEL, kernels, str)):
            match = regex.fullmatch(line)
            if match:
                value = convert(match[1])
                if isinstance(value, int) and not 0 <= value <= 0xffffffff:
                    raise ValueError("CPU revision outside 32-bit range")
                target.add(value)
    prid_values = hexa | decimal
    conflict = len(prid_values) > 1 or len(kernels) > 1 or len(systems) > 1
    prid = next(iter(prid_values)) if len(prid_values) == 1 and not conflict else None
    candidates = [name for name, value in reference["prid_constants"].items() if value == prid]
    return {"evidence_type": "unverified_saved_boot_capture",
            "capture_sha256": hashlib.sha256(raw).hexdigest(),
            "pre_kernel_hints": hints(text, KERNEL),
            "system_labels": sorted(systems), "kernel_versions": sorted(kernels),
            "prid_hex_observations": [f"0x{x:08x}" for x in sorted(hexa)],
            "prid_decimal_observations": sorted(decimal),
            "conflicting_observations": conflict,
            "reference_prid_matches": candidates,
            "system_label_is_chip_proof": False,
            "actual_soc": None, "physical_cpu_verified": False,
            "flash_allowed": False}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("capture", type=Path)
    args = p.parse_args(argv)
    try:
        if not stat.S_ISREG(args.capture.stat().st_mode):
            raise ValueError("capture must be a text file, not a device")
        with args.capture.open("rb") as handle:
            raw = handle.read(MAX_CAPTURE + 1)
        profile = json.loads((ROOT / "research/RLX_NATIVE_CONFIG_PROFILE.json").read_text())
        result = inspect(raw, profile["me_reference"]["identity_source"])
    except (OSError, ValueError, KeyError) as exc:
        p.exit(2, f"Boot capture rejected: {exc}\n")
    print(json.dumps(result, indent=2))
    return 1 if result["conflicting_observations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
