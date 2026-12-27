"""Inspect a saved /proc/mtd text capture, never a device or firmware image."""
import argparse
import hashlib
import json
import re
import stat
from pathlib import Path

from scripts.check_budget import fits

MAX_CAPTURE_BYTES = 64 * 1024
HEADER = re.compile(r'dev:\s+size\s+erasesize\s+name')
ROW = re.compile(r'mtd(0|[1-9][0-9]{0,5}):\s+([0-9a-fA-F]{1,16})\s+([0-9a-fA-F]{1,16})\s+"([^"\x00-\x1f\x7f]+)"')


def inspect_capture(raw, candidate=None, image_bytes=None):
    """Return observational geometry, not a partition map or flash permission."""
    if not 0 < len(raw) <= MAX_CAPTURE_BYTES:
        raise ValueError("empty or oversized capture")
    if (candidate is None) != (image_bytes is None):
        raise ValueError("candidate and image size must be supplied together")
    if image_bytes is not None and (type(image_bytes) is not int or image_bytes <= 0):
        raise ValueError("image size must be a positive integer")
    lines = raw.decode("ascii").splitlines()
    if not lines or not HEADER.fullmatch(lines[0].strip()):
        raise ValueError("expected /proc/mtd header")
    entries = {}
    for line_no, line in enumerate(lines[1:], 2):
        if not line.strip():
            continue
        match = ROW.fullmatch(line.strip())
        if not match:
            raise ValueError(f"invalid MTD row at line {line_no}")
        index, size, erase, name = match.groups()
        device = f"mtd{index}"
        size, erase = int(size, 16), int(erase, 16)
        if device in entries:
            raise ValueError(f"duplicate device at line {line_no}")
        if not 0 < erase <= size:
            raise ValueError(f"invalid geometry at line {line_no}")
        entries[device] = {
            "device": device,
            "name": name,
            "size_bytes": size,
            "erase_bytes": erase,
            "size_erase_aligned": size % erase == 0,
        }
    if not entries:
        raise ValueError("no MTD entries")
    comparison = None
    if candidate is not None:
        if candidate not in entries:
            raise ValueError("candidate does not exist in capture")
        info = entries[candidate]
        erase = info["erase_bytes"]
        rounded = ((image_bytes + erase - 1) // erase) * erase
        comparison = {
            "device": candidate,
            "image_bytes": image_bytes,
            "erase_rounded_bytes": rounded,
            "within_reported_size_and_project_goal": fits(image_bytes, info["size_bytes"]),
            "erase_rounded_within_reported_size": rounded <= info["size_bytes"],
        }
    return {
        "evidence_type": "unverified_saved_proc_mtd",
        "capture_sha256": hashlib.sha256(raw).hexdigest(),
        "entries": list(entries.values()),
        "candidate_size_comparison": comparison,
        "physical_flash_bytes": None,
        "partition_offsets_verified": False,
        "writable_partition_bytes": None,
        "flash_allowed": False,
        "limitations": [
            "MTD entries can overlap or span different physical chips; sizes are not summed.",
            "No partition offsets, protection flags or recovery method are established.",
            "A size comparison is not evidence of a writable or compatible partition.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="local text file, not a device")
    parser.add_argument("--candidate", help="explicit MTD identifier to compare")
    parser.add_argument("--image-bytes", type=int)
    args = parser.parse_args(argv)
    try:
        if not stat.S_ISREG(args.capture.stat().st_mode):
            raise ValueError("capture must be a regular file")
        with args.capture.open("rb") as handle:
            raw = handle.read(MAX_CAPTURE_BYTES + 1)
        report = inspect_capture(raw, args.candidate, args.image_bytes)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"MTD capture rejected: {exc}\n")
    print(json.dumps(report, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
