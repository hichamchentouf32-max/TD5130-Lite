"""Read-only source inventory for a related Realtek vendor tar archive.

Inspect regular text members in-place; never extract paths or execute vendor tools.
Evidence is lexical, not a verified build, driver binding, or hardware identity.
"""
import argparse
import hashlib
import json
import re
import tarfile
from pathlib import Path, PurePosixPath

from scripts.audit_native_reference import SUPERBLOCK, inspect_superblock

MAX_MEMBER_BYTES = 2 * 1024 * 1024
MAX_MEMBERS = 250_000
MAX_SELECTED_BYTES = 128 * 1024 * 1024
PARTS = {"rtl8672": r"\bRTL[ _-]?8672(?:[A-Z0-9_-]*)\b",
         "rtl8676": r"\bRTL[ _-]?8676(?:[A-Z0-9_-]*)\b",
         "rtl8188re": r"\bRTL[ _-]?8188RE(?:[A-Z0-9_-]*)\b",
         "rtl8192ce": r"\bRTL[ _-]?8192CE(?:[A-Z0-9_-]*)\b"}
DMA = re.compile(r"\b(?:virt_to_bus|KSEG1ADDR|dma_map_single|dma_sync_single_for_device|dma_alloc_coherent|pci_alloc_consistent)\b")
PLATFORM = re.compile(r"\bCONFIG_(?:CPU_(?:RLX|LX)[A-Z0-9_]+|RTL_?867[0-9][A-Z0-9_]*|RTL_?8188RE[A-Z0-9_]*|RTL_?8192CE[A-Z0-9_]*|CPU_BIG_ENDIAN|CPU_LITTLE_ENDIAN|SQUASHFS(?:_[A-Z0-9_]+)?)\b")
CONFIG_LINE = re.compile(r"^(?:((?:CONFIG_)?[A-Z0-9_]+)=(y|m|n)|# ((?:CONFIG_)?[A-Z0-9_]+) is not set)\s*$", re.MULTILINE)


def category(name):
    """Select kernel metadata, platform config and targeted wireless files."""
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts:
        return None
    parts = p.parts
    # Exclude archive wrapper from product-name checks.
    low = tuple(x.lower() for x in parts[1:])
    if not low:
        return None
    leaf = low[-1]
    # A version-bearing Linux Makefile is checked below rather than assumed.
    if leaf == "makefile" and len(low) > 1 and re.fullmatch(r"linux(?:[-_.][\w.-]+)?", low[-2]):
        return "kernel_makefile"
    if leaf == "squashfs_fs.h":
        return "filesystem_header"
    if leaf == "decompressor.c" and "squashfs" in low:
        return "filesystem_decompressors"
    if leaf == "buildimage.sh":
        return "image_builder"
    if leaf in {"8192cd_cfg.h", "8192cd_osdep.c", "8192cd.h", "8192cd_hw.h", "8192cd_rx.c", "8192cd_tx.c", "rtl8672_port.c", "rtl8672_port.h"}:
        return "wireless_driver"
    if ("rtl8192cd" in low or "8192cd" in low) and leaf in {"makefile", "kconfig"}:
        return "wireless_driver"
    if "arch" in low and any(a in low for a in ("mips", "rlx")) and leaf in {"makefile", "kconfig", "addrspace.h", "io.h", "dma-mapping.h"}:
        return "platform"
    if "include" in low and any(a.startswith(("asm-mips", "asm-rlx")) for a in low) and leaf in {"addrspace.h", "io.h", "dma-mapping.h"}:
        return "platform"
    if leaf in {".config", "defconfig", "config.in", "kconfig"} or leaf.endswith((".config", "_defconfig")) or leaf.startswith("config-"):
        return "configuration"
    if any("dsl2750u" in a for a in low[:-1]) and leaf.endswith((".h", ".mk", ".cfg", ".config")):
        return "configuration"
    return None


def kernel_version(text):
    vals = []
    for key in ("VERSION", "PATCHLEVEL", "SUBLEVEL"):
        matches = re.findall(rf"^{key}[ \t]*[:]?=[ \t]*(\d+)[ \t]*$", text, re.M)
        if len(matches) != 1:
            return None
        vals.append(matches[0])
    suffix = re.findall(r"^EXTRAVERSION[ \t]*[:]?=[ \t]*([^\r\n]*)$", text, re.M)
    if len(suffix) > 1:
        return None
    return ".".join(vals) + (suffix[0].strip() if suffix else "")


def findings(kind, source):
    text = source.decode("utf-8", errors="replace")
    chips = [key for key, regex in PARTS.items() if re.search(regex, text, re.I)]
    flags = sorted(set(PLATFORM.findall(text)))
    settings = {}
    for enabled, value, disabled in CONFIG_LINE.findall(text):
        name = enabled or disabled
        if PLATFORM.fullmatch(name):
            value = value if enabled else "n"
            if name in settings and settings[name] != value:
                settings[name] = "conflicting"
            else:
                settings[name] = value
    entry = {"category": kind, "sha256": hashlib.sha256(source).hexdigest()}
    if chips:
        entry["chip_tokens"] = chips
    if flags:
        entry["platform_symbols"] = flags
    if settings:
        entry["config_settings"] = settings
    if kind == "kernel_makefile":
        version = kernel_version(text)
        if not version:
            return None
        entry["kernel_version"] = version
    elif kind == "filesystem_header":
        versions = {}
        for name in ("MAJOR", "MINOR"):
            values = re.findall(rf"^\s*#define\s+SQUASHFS_{name}\s+(\d+)\b", text, re.M)
            if len(values) == 1:
                versions[name.lower()] = int(values[0])
        if versions:
            entry["squashfs_version"] = versions
    elif kind == "filesystem_decompressors":
        table = re.search(r"\bdecompressor\s*\[\s*\]\s*=\s*\{(.*?)\};", text, re.S)
        if table:
            entry["registered_decompressor_tokens"] = sorted(set(
                re.findall(r"&squashfs_([a-z0-9]+)_comp_ops\b", table[1])))
            entry["lzma_config_guard"] = bool(re.search(
                r"#ifdef\s+CONFIG_SQUASHFS_LZMA\s+&squashfs_lzma_comp_ops", table[1]))
    elif kind in {"wireless_driver", "platform"}:
        declarations = sorted(set(re.findall(r"^\s*config\s+(RTL867[0-9]|CPU_RLX[0-9]+|ARCH_CPU_RLX[0-9]+)\b", text, re.M)))
        if declarations:
            entry["kconfig_declarations"] = declarations
        table = re.search(r"\brtl8192cd_pci_tbl\s*\[\s*\]\s*=\s*\{(.*?)\n\s*\};", text, re.S)
        if table:
            entry["realtek_pci_device_id_tokens"] = sorted(set(
                ident.lower() for ident in re.findall(r"\{\s*PCI_VENDOR_ID_REALTEK\s*,\s*(0x[\da-fA-F]+)\b", table[1])))
        ops = sorted(set(DMA.findall(text)))
        if ops:
            entry["dma_symbols"] = ops
    elif kind == "image_builder":
        entry["lzma_token"] = bool(re.search(r"\blzma\b", text, re.I))
        entry["squashfs_token"] = bool(re.search(r"mksquashfs", text, re.I))
    if kind in {"configuration", "platform"} and len(entry) == 2:
        return None
    return entry


def inventory(archive):
    selected_bytes = 0
    examined = 0
    seen = set()
    entries = []
    with tarfile.open(archive, "r|*") as tar:
        for member in tar:
            examined += 1
            if examined > MAX_MEMBERS:
                raise ValueError("archive member limit exceeded")
            kind = category(member.name)
            if not kind or not member.isfile():
                continue
            if member.name in seen:
                raise ValueError("duplicate selected member")
            seen.add(member.name)
            if member.size > MAX_MEMBER_BYTES:
                # Large selected text is not silently treated as absent.
                entries.append({"path": member.name, "category": kind, "skipped": "size_limit"})
                continue
            selected_bytes += member.size
            if selected_bytes > MAX_SELECTED_BYTES:
                raise ValueError("selected text byte limit exceeded")
            handle = tar.extractfile(member)
            if handle is None:
                raise ValueError("unreadable selected member")
            source = handle.read(MAX_MEMBER_BYTES + 1)
            if len(source) != member.size:
                raise ValueError("truncated selected member")
            entry = findings(kind, source)
            if entry is not None:
                entries.append(dict(entry, path=member.name))
    entries.sort(key=lambda x: x["path"])
    return {"members_examined": examined, "selected_text_bytes": selected_bytes,
            "evidence": entries, "actual_board_verified": False,
            "native_kernel_boot_verified": False, "wifi_binding_verified": False,
            "flash_allowed": False}


def summarize_related_kernel(report):
    """Reduce the exact kernel tree to a conservative comparison contract."""
    entries = report["evidence"]
    kernels = [e for e in entries if e.get("kernel_version") == "2.6.30.9"]
    if len(kernels) != 1:
        raise ValueError("expected one Linux 2.6.30.9 kernel Makefile")
    root = kernels[0]["path"].rsplit("/", 1)[0]

    def exact(relative):
        items = [e for e in entries if e["path"] == root + "/" + relative and "skipped" not in e]
        if len(items) != 1:
            raise ValueError(f"missing or ambiguous kernel evidence: {relative}")
        return items[0]

    config = exact(".config")["config_settings"]
    bsp = exact("arch/rlx/bsp/Kconfig")["kconfig_declarations"]
    fs = exact("fs/squashfs/squashfs_fs.h")["squashfs_version"]
    decompression = exact("fs/squashfs/decompressor.c")
    registered = decompression["registered_decompressor_tokens"]
    compressors = []
    if config.get("CONFIG_SQUASHFS") == "y":
        if "zlib" in registered:
            compressors.append("gzip")
        if ("lzma" in registered and decompression.get("lzma_config_guard")
                and config.get("CONFIG_SQUASHFS_LZMA") == "y"):
            compressors.append("lzma")
        # Do not promote unknown or unsupported entries by lexical similarity.
    driver = exact("drivers/net/wireless/rtl8192cd/8192cd_osdep.c")
    io = exact("arch/rlx/include/asm/io.h")
    addrspace = exact("arch/rlx/include/asm/addrspace.h")
    exact("drivers/net/wireless/rtl8192cd/rtl8672_port.c")
    exact("drivers/net/wireless/rtl8192cd/rtl8672_port.h")
    return {
        "kernel_version": kernels[0]["kernel_version"],
        "kernel_root": root,
        "selected_soc_flags": sorted(k for k, v in config.items()
                                     if v == "y" and re.fullmatch(r"CONFIG_RTL867[0-9]", k)),
        "selected_cpu_flags": sorted(k for k, v in config.items()
                                     if v == "y" and k.startswith("CONFIG_CPU_RLX")),
        "bsp_chip_declarations": [x for x in bsp if re.fullmatch(r"RTL867[0-9]", x)],
        "squashfs_version": fs,
        "configured_compressor_tokens": compressors,
        "driver_pci_device_id_tokens": driver.get("realtek_pci_device_id_tokens", []),
        "driver_dma_symbols": driver.get("dma_symbols", []),
        "rlx_io_dma_symbols": io.get("dma_symbols", []),
        "rlx_addrspace_dma_symbols": addrspace.get("dma_symbols", []),
        "rtl8672_port_files_present": True,
        "actual_board_verified": False,
        "native_kernel_boot_verified": False,
        "wifi_binding_verified": False,
        "flash_allowed": False,
    }


def compare_images(profile, images):
    checks = []
    for image in images:
        version_match = (image["major"], image["minor"]) == (
            profile["squashfs_version"]["major"], profile["squashfs_version"]["minor"])
        compressor_match = image["compressor"] in profile["configured_compressor_tokens"]
        checks.append(dict(image, same_squashfs_version=version_match,
                           compressor_configured=compressor_match,
                           reference_metadata_match=version_match and compressor_match,
                           reference_mount_verified=False))
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--compare", nargs="*", type=Path, help="Summarize exact related kernel; optionally compare v4 images")
    args = parser.parse_args(argv)
    try:
        report = inventory(args.archive)
        if args.compare is not None:
            profile = summarize_related_kernel(report)
            images = []
            for path in args.compare:
                with path.open("rb") as handle:
                    image = inspect_superblock(handle.read(SUPERBLOCK.size), path.stat().st_size)
                images.append(dict(image, name=path.name))
            report["related_kernel"] = profile
            report["image_checks"] = compare_images(profile, images)
    except (OSError, ValueError, tarfile.TarError) as exc:
        parser.exit(2, f"Vendor source audit rejected: {exc}\n")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
