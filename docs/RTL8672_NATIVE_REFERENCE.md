# RTL8672 historical native reference (2026-12-27)

Exact SoC reference found: [vido89/RTL8672, pinned revision](https://github.com/vido89/RTL8672/tree/58aa37a414738515b7c7c4caf7a75d549a7c9503/Wive-DSL/linux-2.4.x).
This is a historical source tree, not a verified TD5130 board source. Its
package-wide licensing/provenance is not established; do not copy or distribute
vendor components. We inspect only source metadata and do not execute it.

| Evidence | Observation |
| --- | --- |
| Kernel Makefile | Linux 2.4.19-uc1 |
| config-100, config-110, config-110_v3, config-410, config-USB | RTL8671 and RTL8672 both enabled; RLX5181 selected; little-endian option disabled; SPI flash enabled |
| arch/mips/Makefile and arch/mips/realtek/rtl8670/Makefile | Shared legacy platform build wiring; RTL8671 selects directory, RTL8672 selects additional board/LED code |
| include/asm-mips/mach-realtek/rtl8672 | Historical PROM, platform and early-entry headers exist |
| include/linux/squashfs_fs.h and fs/squashfs/inode.c | Native filesystem reader is based on SquashFS 2.1 (and historical version handling); v4 not accepted |
| drivers/mtd/maps/rtl865x_flash.c | Conditional RTL8672 SPI flash support exists |
| drivers/net/wireless | RTL8185_AP tree present; no verified RTL8188RE binding established |

The corrected modern BusyBox build 52105198935 and host rootfs contract
52108533126 passed. The 128 KiB XZ and 156 KiB gzip SquashFS images are
experimental v4 candidates. The focused compatibility workflow reproduces
these and checks their on-disk superblocks against the legacy metadata.
Changing only the compressor must not be treated as an ABI/format fix.

## Native decision

- Use this tree as a historical reference to identify CPU, interrupt, timer,
  UART, flash and platform dependencies, not as an internet-facing kernel.
- Do not assume RLX5181 is installed on the physical TD5130. Confirm the chip
  and actual boot log. The same is true of all clock rates and register values.
- A maintainable target kernel with the real platform port and filesystem
  support is still required; the version mismatch is a separate blocker.
- The previous unresolved RLX driver operations, original image format,
  flash map and recovery remain unresolved. No flash permission.

This reference is not copied into our repository; the audit downloads three
pinned text files, hashes them and records only metadata and test results.
