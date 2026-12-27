# Native candidate configuration resolution — 2026-12-27

## Independent source comparison

Two D-Link vendor distributions were actually retrieved and examined:
[ME_1.09](https://dlink-gpl.s3.amazonaws.com/GPL1600007/DSL-2750U_U1_GPL_ME_1.09_ME.tar(A0).gz)
and [IN_1.08](https://dlink-gpl.s3.amazonaws.com/GPL1500227/DSL-2750%20U1%20GPL%20IN_1.08(A0).zip).
The second archive is 241,888,805 bytes. Its outer ZIP contains the
241,607,758-byte source wrapper and a nested source tarball. All hashes
and reproducible metadata are in
[RLX_NATIVE_CONFIG_PROFILE.json](../research/RLX_NATIVE_CONFIG_PROFILE.json).

The tested kernel evidence overlaps in 82 files; 81 have identical hashes.
Both saved kernel configs, BSP Kconfig, RLX I/O definitions, driver osdep
and filesystem decompressors are identical. The identity and configuration
resolution results below are also identical. This does not establish that
the entire archives are equivalent.

## Important correction to the initial source interpretation

The BSP's chipset choice is still named RTL8676 and the saved configuration
selects RLE0412 and RLX5281. However, the examined PROM contains a legacy
chip detection branch for the IC8672 family when RLE0412 is disabled.
Its get_system_type function returns the fixed string RTL8672 irrespective
of hardware detection. A /proc/cpuinfo system type of RTL8672 alone is
therefore insufficient to identify real silicon or choose a configuration.

The same code prints the CP0 PRID in hexadecimal at boot and as a decimal
CPU model in /proc/cpuinfo. The inspected header contains reference constants
for six RLX cores. These are source-specific reference matches, not board
identity. In particular 52992 (0xcf00), 56321 (0xdc01) and 56322 (0xdc02)
are distinct reference values for RLX5181, RLX5281 and RLX4281, respectively.
A different value or contradictory capture must remain unresolved.

## Configuration evaluation

The trusted Kconfiglib 14.1.0 parser evaluated the **complete RLX Kconfig
tree** (5,700 defined symbols) with the vendor saved config. Only regular
configuration files were copied into a temporary directory, with the
uncompressed archive hash checked first. Two compatibility measures were
required: Latin-1 decoding of historical comments, and removal of one stray
semicolon in drivers/hwmon/Kconfig in the temporary parser input. The
vendor archive was not modified and no vendor scripts or executables were
run. The parser reports 30 warnings, including a genuine legacy choice/select
warning. The resolution is not equivalent to a successful native build.

The tested scenarios are:

| Scenario | Strict candidate check |
| --- | --- |
| Vendor baseline (RLE0412/RLX5281, ULS enabled) | Rejected |
| Non-RLE0412 / RLX5181 / big endian / strict ISA / 4 MiB | Consistent |
| Non-RLE0412 / RLX5181 / big endian / strict ISA / 8 MiB | Consistent |
| Conflicting CPU selections / RLE0412 | Rejected |
| Strict profile with ULS re-enabled | Rejected |

Both alternatives retain the vendor's broad RTL8676 Kconfig switch. This is
a **compile hypothesis** for its older initialization branch, not evidence
that the physical TD5130 requires RLX5181 or that this SDK is its actual
board source. UART selection, calibration, RAM, flash size, bus handling and
other board assumptions are still inherited from the donor or unknown.

Both architecture- and CPU-level ULS are explicitly disabled. Source review
found ULS-guarded paths and unaligned instruction tokens in memcpy, memset,
and checksum assembly. LL/SC and SYNC are also explicitly disabled pending
verified ISA support. These flags alone do not prove that the final compiler
and linked code contain no unsupported instructions. Noncoherent DMA remains
enabled; no fake DMA addresses are supplied. The next build iteration must
compile and disassemble real native objects and inspect all relevant paths.

## Hardware evidence intake

The user can supply a saved boot log or cpuinfo text from a legitimately
available console, not an active endpoint or device node:

```sh
python3 -m scripts.inspect_boot_identity boot.txt
```

This offline parser recognizes only kernel versions, system labels and
explicit hexadecimal/decimal CPU revision fields, detects contradictory
observations, and does not echo unrecognized text. Keep actual logs private
as they may include identifiers or credentials. A match is only a reference
hint; it does not populate actual board metadata, verify the CPU, or allow
flashing. Do not apply the donor's UART pinout or flash map.

No native kernel executable was produced. No write or flash permission.
