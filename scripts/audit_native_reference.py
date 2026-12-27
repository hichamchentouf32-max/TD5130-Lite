"""Compare a pinned historical reference and experimental SquashFS 4 images."""
import argparse
import json
import re
import struct
from pathlib import Path

SUPERBLOCK = struct.Struct("<5I6H8Q")
SQUASHFS_MAGIC = 0x73717368
COMPRESSION = {1: "gzip", 2: "lzma", 3: "lzo", 4: "xz", 5: "lz4", 6: "zstd"}
CPU_FLAGS = ("CONFIG_CPU_RLX4181", "CONFIG_CPU_RLX5181", "CONFIG_CPU_LX5280")


def unique_value(text, pattern, label):
    values = re.findall(pattern, text, re.MULTILINE)
    if len(values) != 1:
        raise ValueError(f"expected exactly one {label}")
    return values[0]


def reference_profile(makefile, config, squashfs_header):
    version = [unique_value(makefile, rf"^{key}\s*[:]?=\s*(\d+)[ \t]*$", key)
               for key in ("VERSION", "PATCHLEVEL", "SUBLEVEL")]
    suffix = unique_value(makefile, r"^EXTRAVERSION\s*[:]?=[ \t]*([^\r\n]*)$", "EXTRAVERSION")
    # Do not infer a board identity from a reference config.
    relevant = set(CPU_FLAGS) | {"CONFIG_RTL8672", "CONFIG_RTL8671", "CONFIG_CPU_LITTLE_ENDIAN",
                                 "CONFIG_RTL8672_SPI_FLASH", "CONFIG_SQUASHFS", "CONFIG_SQUASHFS_LZMA"}
    flags = {}
    for line in config.splitlines():
        match = re.fullmatch(r"(CONFIG_[A-Z0-9_]+)=(.*)", line)
        if match:
            key, value = match.groups()
        else:
            match = re.fullmatch(r"# (CONFIG_[A-Z0-9_]+) is not set", line)
            if not match:
                continue
            key, value = match.group(1), "n"
        if key not in relevant:
            continue
        if key in flags:
            raise ValueError(f"duplicate configuration: {key}")
        flags[key] = value
    active_cpus = [flag for flag in CPU_FLAGS if flags.get(flag) == "y"]
    if flags.get("CONFIG_RTL8672") != "y" or len(active_cpus) != 1:
        raise ValueError("reference does not explicitly select RTL8672 and one listed CPU")
    if flags.get("CONFIG_SQUASHFS") != "y":
        raise ValueError("reference configuration does not enable SquashFS")
    major = int(unique_value(squashfs_header, r"^\s*#define\s+SQUASHFS_MAJOR\s+(\d+)\s*$", "SQUASHFS_MAJOR"))
    minor = int(unique_value(squashfs_header, r"^\s*#define\s+SQUASHFS_MINOR\s+(\d+)\s*$", "SQUASHFS_MINOR"))
    return {
        "kernel_version": ".".join(version) + suffix.strip(),
        "cpu_selection": active_cpus[0].removeprefix("CONFIG_CPU_"),
        "rtl8671_also_enabled": flags.get("CONFIG_RTL8671") == "y",
        "little_endian_enabled": flags.get("CONFIG_CPU_LITTLE_ENDIAN") == "y",
        "spi_flash_enabled": flags.get("CONFIG_RTL8672_SPI_FLASH") == "y",
        "squashfs_major": major,
        "squashfs_minor": minor,
        "legacy_lzma_enabled": flags.get("CONFIG_SQUASHFS_LZMA") == "y",
    }


def inspect_superblock(header, file_bytes):
    if len(header) != SUPERBLOCK.size or file_bytes < SUPERBLOCK.size:
        raise ValueError("truncated SquashFS superblock")
    (magic, inodes, _, block, _, compression, block_log, _, _, major, minor,
     _, used, *_tables) = SUPERBLOCK.unpack(header)
    if magic != SQUASHFS_MAGIC or (major, minor) != (4, 0):
        raise ValueError("expected standard little-endian SquashFS 4.0")
    if not 12 <= block_log <= 20 or block != 1 << block_log:
        raise ValueError("invalid SquashFS block size")
    if not inodes or not SUPERBLOCK.size <= used <= file_bytes:
        raise ValueError("invalid SquashFS inode count or used extent")
    if compression not in COMPRESSION:
        raise ValueError("unknown SquashFS compression")
    return {"major": major, "minor": minor, "compressor": COMPRESSION[compression],
            "block_bytes": block, "bytes_used": used, "file_bytes": file_bytes}


def assess(profile, images):
    if not images:
        raise ValueError("at least one experimental image is required")
    checks = []
    for image in images:
        # Different major versions are rejected. A matching major is only a
        # version observation, not proof of compression or mount compatibility.
        checks.append(dict(image, same_major_as_reference=image["major"] == profile["squashfs_major"],
                           reference_mount_verified=False))
    return {"historical_reference": profile, "image_checks": checks,
            "actual_board_verified": False, "native_kernel_boot_verified": False,
            "flash_allowed": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--makefile", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--squashfs-header", type=Path, required=True)
    parser.add_argument("images", nargs="+", type=Path)
    args = parser.parse_args(argv)
    try:
        profile = reference_profile(args.makefile.read_text(), args.config.read_text(),
                                    args.squashfs_header.read_text())
        items = []
        for path in args.images:
            if not path.is_file():
                raise ValueError("image must be a regular file")
            with path.open("rb") as handle:
                info = inspect_superblock(handle.read(SUPERBLOCK.size), path.stat().st_size)
            items.append(dict(info, name=path.name))
        report = assess(profile, items)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Reference audit rejected: {exc}\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
