# Related D-Link Realtek source audit — 2026-12-27

The vendor-distributed [DSL-2750U U1 GPL ME_1.09 archive](https://dlink-gpl.s3.amazonaws.com/GPL1600007/DSL-2750U_U1_GPL_ME_1.09_ME.tar(A0).gz)
was successfully downloaded (242,367,292 bytes). The nominal .gz file actually
contains bzip2-compressed tar data. The nested source archive is 198,567,401
bytes. Both SHA-256 digests are recorded in
[DLINK_REFERENCE_PROFILE.json](../research/DLINK_REFERENCE_PROFILE.json).
The inner archive contains 46,924 members. No vendor code or binaries were
executed, built, incorporated or distributed. Licensing must be checked
per component before any later reuse. The URL was identified in the
[drodin/DSL2750U build notes](https://github.com/drodin/DSL2750U).
The vendor's [GPL source portal](https://tsd.dlink.com.tw/gpl) states the
general licensing conditions.

## Confirmed source metadata

| Evidence | Result |
| --- | --- |
| Kernel Makefile | Linux 2.6.30.9 |
| Saved kernel .config | RTL8676, RLX5281, big-endian, SPI flash |
| Customer DSL2750U defconfig | RTL8676_BOARD enabled, RTL8672_BOARD disabled |
| arch/rlx/bsp/Kconfig | Active chipset declaration RTL8676 only; architecture alternatives RLX5181 and RLX5281 |
| arch/rlx/include/asm/io.h | Legacy virt_to_bus defined as virt_to_phys |
| arch/rlx/include/asm/addrspace.h | Legacy KSEG1ADDR alias exists |
| drivers/net/wireless/rtl8192cd | Driver Makefile, osdep source, rtl8672_port.c/h are present |
| rtl8672_port.c | Tiny logging adapter, not a board-support package |
| 8192cd_osdep.c | PCI table contains 0x8176 among other Realtek IDs; device identity and binding on our board are unverified |
| fs/squashfs/squashfs_fs.h, decompressor.c and .config | SquashFS 4.0; zlib/gzip and LZMA enabled in reference. XZ not registered. |

The older RTL8672 tree selected RLX5181 and SquashFS 2.1. This related
reference is a significant advance in source availability but selects a
**different SoC**. Neither the product family nor the legacy port filename
establishes a working RTL8672 BSP. In the source tree no arch platform path
named RTL8672 was found; the driver retains historical conditional branches,
some of which refer to other board support. The old kernel is not a secure
internet-facing release candidate.

The two unresolved diagnostic operations have real reference definitions on
the RLX architecture. They must **not** be copied as generic x86 substitutes
or assumed to describe our actual bus. We still need the real DMA/cache
contract: address spaces, ownership, cache synchronization and device binding.
No changes to the host diagnostic unresolved symbols are made.

## Reproducible comparison

`python3 -m scripts.audit_vendor_reference inner.tar --compare` inventories
only chosen regular text files, hashes the evidence, and calculates the related
kernel metadata. It cannot choose a deployment board or authorize flash.
The workflow pins the outer and inner source hashes, then compares newly
built standard v4 gzip and xz images from the same corrected BusyBox candidate.
The gzip image is expected to match the reference **version and compressor
metadata only**; XZ is expected to be incompatible. Neither proves a successful
mount on a real device, nor addresses old kernel/userspace ABI compatibility.

Native decision: retain the RTL8672-specific historical source as one
platform reference and this later RTL8676 tree as a separate RLX/driver/FS
reference. Perform exact board evidence intake and platform dependency
comparison before considering any port. No flashable output.

Official source request for the exact Technicolor TD5130:
[Vantiva open-source information](https://www.vantiva.com/regulatory-information/),
contact-ch.opensource@vantiva.com. This is a source request route, not
confirmation that the old model's source is currently available.

## Follow-up: legacy initialization branch

See [RLX configuration resolution](RLX_CONFIG_RESOLUTION.md). The later
audit found an older IC8672 detection branch beneath the non-RLE0412 path
and showed that get_system_type returns RTL8672 as a fixed label. The
vendor baseline remains RTL8676/RLX5281, while strict RLX5181 alternatives
are now being evaluated as hypotheses. A printed system label alone is
not evidence of physical silicon.
