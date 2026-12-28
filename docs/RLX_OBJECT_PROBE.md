# Related RLX assembly object probe (2026-12-27)

This is a direct compilation of four original assembly inputs from the
hash-pinned Linux 2.6.30.9 D-Link ME reference BSP, not a TD5130 kernel build.
The toolchain is Debian GCC 14.2.0 / GNU binutils 2.44 targeting MIPS I,
O32, big-endian, soft-float. It is intentionally **not** claimed to be a
validated Lexra toolchain. No vendor executable or resulting target code ran.

The complete Kconfig was resolved independently for the two experimental
flash capacities. Actual `kernel/bounds.c` and `arch/rlx/kernel/asm-offsets.c`
were compiled to compiler-generated assembly markers: 2 bounds, 132 offsets
including TI_TASK=0 and THREAD_BUADDR=564 in this build. No placeholder offsets.
A separate scratch header maps the modern GCC major-specific include to the
legacy GCC 4 attribute header; this is sufficient for this limited diagnostic,
not a compatibility patch for the full kernel. One conflicting attribute
warning remains in asm-offsets.c for each scenario.

| Routine | Strict executable words (per profile) | ULS control hits |
|---|---:|---:|
| memcpy | 144 | 14 |
| memset | 96 | 2 |
| csum_partial | 552 | 16 |
| memcpy-inatomic | 88 | 14 |
| Total | 880 | 46 |

Both strict 4 MiB and 8 MiB profiles build all four ELF32 MIPS I/O32
relocatable objects. Zero LWL/LWR/SWL/SWR/LL/SC/LLD/SCD/SYNC words were
found in their executable sections. Enabling ULS in the resolved Kconfig
produces 46 forbidden words and fails the strict gate as intended.
The executable-section decoder is independently cross-checked with objdump.
This is a narrow instruction exclusion test, not proof of correct CPU behavior,
complete opcode compatibility, runtime correctness, or correct exception handling.

Reproduce using the pinned ME inner source tar and Kconfiglib 14.1.0:

```sh
python3 -m scripts.audit_rlx_objects reference/me-inner.tar > results/rlx-objects.json
```

The checked-in [local evidence](../research/RLX_OBJECT_PROBE.json) records
compiler, per-source and per-object hashes, memory-profile results and gate status.
CI re-runs the experiment using its own distribution compiler and verifies the
invariants rather than assuming byte-identical output across toolchain versions.

Next: expand the compile gate to cache/DMA and platform initialization, and
identify obstacles to a complete target-native build. The real board CPU,
radio, flash map, recovery and target runtime remain unverified. No kernel
image or firmware is produced, and Ethernet installation/flash remains blocked.

## Partial platform link

The two strict scenarios now also compile 13 C objects and use GNU ld -r
to combine them with the four assembly objects. The resulting relocatable
files have identical hashes in the recorded GCC 14 run. Each contains 4,064
executable words across five sections. The exclusion scan above reports zero
hits. The separate cache opcode count is 62 (9 operation 16, 44 operation 21,
9 operation 25). The MIPS I ELF flag alone does not describe these extensions.

Two diagnostic adaptations are confined to temporary files. The assembler
temporarily accepts MIPS III syntax around each explicit cache instruction.
The scanner compares emitted operation counts against compiler assembly.
The two legacy function-to-array aliases use assembler symbol assignments.
The symbol check verifies that both aliases refer to their respective BSS
arrays. This does not validate dynamically generated page code or its execution.
The probe checks strong definitions for cache initialization, DMA mapping,
CPU probing, IRQ, timer, serial, clock event and page builder functions.

Direct C compilation records 13 warnings per profile in this run. It omits
the memory subsystem Makefile's -Werror. See [the separate Kbuild experiment](RLX_KBUILD.md) for later build results.
The JSON lists 35 unresolved symbols, including general kernel services,
watchdog, ATM and WLAN dependencies. No stubs were supplied. PCI is outside
this link. CONFIG_PCI was absent from the experimental autoconf header and
a separate forced compile of bsp/pci.c failed on BSP_PCIE2_IRQ. Verify the
actual radio bus and interrupt mapping before choosing a PCI configuration.

## Additional single-controller PCI experiment

Two additional profiles explicitly enable PCI via Kconfig and rebuild all
objects for 4 and 8 MiB. With PIN_208 absent only controller zero registers.
The original PCI mapper still references undefined BSP_PCIE2_IRQ. In scratch
sources the second IRQ path now uses the same PIN_208 guard as registration.
For the single controller the mapper returns BSP_PCIE_IRQ and the two
suspend/resume calls use that existing BSP interrupt table entry in place of
undefined PCI_IRQ. This is an experimental mapping for the related BSP.
Verify wiring and bus enumeration on the actual board before any use.

Both local partial links contain 18 inputs, 4,489 executable words, 62 cache
operations and 37 unresolved symbols. The additional dependencies are
register_pci_controller and __udelay. The 15 platform warnings include a
PCIE0_MDIO redefinition with matching numeric bases. The two PCI outputs
have identical hashes. These tests do not exercise hardware, establish
wireless driver binding, or generate an installable image.

## Ethernet and platform support

The pinned profile selects RTL_819X_SWCORE. The additional partial links
follow this selection for re_port, rtl865xc_swNic, rtl_ethtool and rtl_nic.
The probe reads the SDK include/led.h from the same pinned archive. It
supplies KBUILD_MODNAME and the internal Linux switch driver defines.
The four Ethernet inputs produced four compiler warnings in each local run.
The diagnostic compiler still omits the vendor -Werror option.

The support stage links delay and watchdog code, plus the RLX PCI core
when selected. This resolves kick_watchdog and watchdog_enable, and in
PCI profiles also __udelay and register_pci_controller. The report records
every new dependency separately. The Ethernet stage checks global code
definitions for probe, send, receive, initialization, ethtool and port mapping.
It adds 125 dependencies, including generic kernel services and switch logic.

| Both flash sizes | Input objects | Executable words | Unresolved |
|---|---:|---:|---:|
| Platform with support | 19 | 4280 | 36 |
| Platform with support and Ethernet | 23 | 13242 | 161 |
| PCI platform with support | 21 | 5240 | 56 |
| PCI platform with support and Ethernet | 25 | 14202 | 181 |

All four Ethernet links retain the 62 cache operations. The targeted opcode
exclusion scan passes. The full switch stack, PHY detection, interrupts,
DMA operation and packet transfers remain unverified. No image is emitted.

## Switch integration and board-specific assumptions

The four strict profiles now link two further stages after Ethernet.
The first contains 21 objects for VLAN and interface tables, events, ASIC
access, forwarding, queues, routing, multicast, NAT and IGMP. The second
adds the seven RTL8367B inputs selected by the reference Makefile, the
SMUX interface and the vendor hardware NAT API. The reference configuration
selects this external switch. The TD5130 switch model is still unknown.

Two changes are made only in temporary copies of the pinned inputs:

* The LED pinmux block in rtl865x_asicL2 uses five symbols defined only
  for CONFIG_RLE0412. Apply that same condition to the LED block, leaving
  the following MAC controller logic in place. No GPIO values are supplied.
* GCC 14.2 emitted eight excluded unaligned operations for two interface
  MAC assignments and two more for the cached destination MAC. Use memcpy
  with the destination field size at the three sites. The linked object
  must include the memory implementation and pass the opcode scan.

The additional builds run with a maximum of three concurrent compilers.
Each stage has its own inventory of source paths, global definitions
required for the link, and dependency changes. The build checks symbol
presence and instruction encodings. Only board tests can establish PHY
negotiation, port ordering, packet transfer, interrupts and cache behavior.

| Stage across both flash sizes | Objects | Executable words | Unresolved |
|---|---:|---:|---:|
| Switch without PCI | 44 | 54,719 | 103 |
| External without PCI | 53 | 59,145 | 112 |
| Switch with PCI | 46 | 55,679 | 123 |
| External with PCI | 55 | 60,105 | 132 |

In each run the switch resolved 75 references and introduced 17, then
the external stage resolved eight and introduced 17. Both stages kept
the same 62 cache operations. The local build logged 21 and four warnings
respectively. The flash alternatives produced identical hashes per bus
configuration. This does not identify the physical flash capacity.

## Linux services and network core

The services stage adds string, character, command-line, formatting and
resource helpers plus the selected switch debug implementation. Only the
PCI profiles add generic PCI configuration, bus, IRQ, bridge resource and
probe objects. The net_core stage adds 12 Linux objects for packet buffers,
device registration, interface management, Ethernet, queueing and netlink.

The reference header declares eight-byte arguments for compare_ether_addr_64bits.
With CONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS absent the inline function delegates
to compare_ether_addr. The diagnostic copy of eth.c calls that same six-byte
helper directly at the two destination address comparisons. The adaptation
rejects a different feature profile or changed call sites. This addresses
the argument size diagnostics for this profile. It does not establish runtime
correctness of the Ethernet stack.

In addition to checking global function definitions, the build checks ten
R_MIPS_26 branch references in three original objects before relocation.
These cover the NIC's send, receive, allocation, registration, protocol,
receive queue and clone paths, Ethernet device allocation, and the core's
device model and ethtool calls. This is static evidence of connections
between objects. No packet has been transmitted or received on a board.

| Profile for both flash sizes | Objects | Executable words | Unresolved |
|---|---:|---:|---:|
| Services without PCI | 59 | 73,592 | 117 |
| Network core without PCI | 71 | 102,981 | 225 |
| Services with PCI | 67 | 79,045 | 174 |
| Network core with PCI | 79 | 108,434 | 269 |

Compared with the external stage, the PCI network link resolves 62 of
132 symbols and adds 199 dependencies. The non-PCI link resolves 47 of
112 and adds 160. The two new stages log 12 and 13 warnings with PCI,
or six and 13 without PCI. All profiles retain 62 cache operations and
zero hits on the targeted exclusion scan. The network link still depends
on memory allocation, IRQ handlers, device model services, timers and
vendor hooks. No runtime or board validation is implied.

## Early boot and executable link diagnostic

The boot stage adds 16 objects to each network link. These cover entry,
init/main, architecture setup, the initial task, boot memory, page and
SLAB allocation, interrupt handling, softirqs, timers and timekeeping.
Seven MIPS branch relocations are checked in head.o and main.o alongside
global code and data definitions. Generated page routines and target code
are never executed. Each local profile logged 16 additional warnings,
including the legacy void-address arithmetic in init/main.c.

| Both flash sizes | Objects | Executable words | Partial undefined | Final undefined |
|---|---:|---:|---:|---:|
| Without PCI | 87 | 123,140 | 343 | 327 |
| With PCI | 95 | 128,569 | 385 | 369 |

The PCI stage resolved 45 previous dependencies and introduced 161.
Without PCI the counts are 44 and 162. The full-link trial uses the
related BSP layout selected by the pinned kernel Makefile, with its own
reference load address and big-endian jiffies offset. These values have
not been validated for TD5130. The script supplies 16 layout symbols,
including BSS and IRAM boundaries. GNU ld still fails on undefined
references such as __vmalloc, __wake_up, swapper_pg_dir and vendor hooks.
It also reports an RWX segment in the reference layout. This diagnostic
uses a partial object instead of a complete Kbuild input list. The report
counts unique undefined names reported by ld. The provisional output is
removed on every attempt. A passed CI diagnostic means the experiment
ran and reported a consistent result. See final_link.link_exit_code for
the executable link outcome. No image was retained or flashed.

## Scheduler and virtual memory

The runtime stage adds ten objects, covering scheduling, the scheduler
clock, wait queues, workqueues, mutexes, virtual memory, page tables,
architecture memory initialization, process support and CPU state.
The fair, idle and real-time scheduler sources are included by sched.c.
The test checks code definitions and storage for swapper_pg_dir, then
repeats the BSP link without suppressing undefined references.

| Both flash sizes | Objects | Executable words | Final undefined before | Final undefined after |
|---|---:|---:|---:|---:|
| Without PCI | 97 | 137793 | 327 | 321 |
| With PCI | 105 | 143222 | 369 | 361 |

With PCI 49 previous dependencies resolved and 41 appeared. Without PCI
the corresponding figures are 48 and 42. There were ten new compiler
warnings per profile. The final link still fails and reports the RWX segment.

## Separate DSL-free repeater probe

Run python3 -m scripts.rlx_repeater reference/me-inner.tar with the same
compiler and Kconfiglib setup. The related BSP Makefile selects a prebuilt
adsl.o when DEV_xDSL is enabled. Read-only objdump inspection of the
hash-checked object finds 68 LWL, 68 LWR, three SWL and three SWR.
The diagnostic never links or executes that object. It was absent from
the earlier partial links too, so these findings do not explain all their
missing symbols.

For 4 and 8 MiB with PCI, the separate experiment disables DEV_xDSL and
ATM, checks eight disabled options and checks the retained switch, PCI
and wireless selections. It compiles the clock event, packet buffer and
watchdog sources. The original watchdog still requires Reset_Sar and Idle.
A temporary guard confines those two calls to CONFIG_RTL8676_SAR.
The watchdog register write stays outside the guard and kick_watchdog
remains defined. No timing, reset or hardware behavior has been tested.
See [the repeater evidence](../research/RLX_REPEATER_PROBE.json).
These focused results do not represent a complete DSL-free link.

## Integrated DSL-free diagnostic

With the same pinned source, toolchain and Kconfiglib setup, run both
commands from the repository root. Use the same compiler for both runs.

```sh
python3 -m scripts.audit_rlx_objects reference/me-inner.tar > baseline.json
python3 -m scripts.compare_rlx_repeater reference/me-inner.tar baseline.json > integrated.json
```

The comparison pairs each flash hypothesis with each PCI setting and
rejects a missing or duplicate profile. It also requires the separate
unaligned-instruction control to fail its instruction check before linking.
The temporary watchdog change and the DSL-free configuration remove seven
references. The next link adds 30 sources for timers, TLB handling, kernel
threads and common libraries. A further 25 sources supply classic RCU,
interrupt handling, time conversions, PID lookup, sequence files, memory
statistics and network helpers. Both exception table implementations are
retained under distinct object names.

The timing header reads only the precomputed 100 Hz values from the
pinned source. A different clock configuration, RCU implementation or
semaphore configuration requires separate validation. No timing on
physical hardware has been measured.

[Local comparison](../research/RLX_REPEATER_LINK.json) records distinct
undefined symbol names reported by the final linker. The resolved and
introduced lists compare the cumulative link with the DSL-free runtime.
The services_resolved and services_introduced lists isolate the
25 sources. A net decrease can hide new dependencies. The diagnostic
does not estimate completion percentage, usable flash space or bootability.

| Both flash hypotheses | Objects | Before last stage | Resolved | Introduced | Still missing |
|---|---:|---:|---:|---:|---:|
| PCI off | 152 | 275 | 76 | 14 | 213 |
| PCI on | 160 | 307 | 76 | 14 | 245 |

The 25 added sources produced 24 compiler warnings in each local run.
The final link failed in all four runs and warned about a load segment
with read, write and execute permissions. No image was retained.

## Network, file and memory diagnostics

The I/O stage adds 19 sources including socket handling, loopback,
wireless extensions, packet filtering, rate estimation, procfs, file
descriptors, low-memory handling, device resources and kernel logging.
Wireless extensions alone do not establish that the radio works.
The io_resolved and io_introduced fields compare this stage with the
preceding kernel services stage.

The local GCC 14 build of filter.c emitted one LWL/LWR pair. The
gen_estimator.c build emitted six pairs when reading packed counters.
Those original objects are measured separately and excluded from the link.
Only these two translation units get a temporary big-endian header overlay.
It uses the kernel's byte-shift helpers with volatile byte loads to prevent
GCC from combining the accesses. The high byte is cast to u32 before
shifting. Four counter reads in the scratch estimator use the 32-bit and
64-bit helpers. The packed data layout is unchanged. The full partial
object must pass the instruction scan after linking.

A local host check compared the adapted helpers against Python big-endian
integer conversion at byte offsets 0 through 7 for 16, 32 and 64 bits.
Four fixed inputs and 1,000 pseudorandom buffers (seed 8672) gave 24,096
matching values under GCC -O2 with undefined behavior checks. This covers
value decoding only. Concurrency, target execution and throughput remain
untested.

| Both flash hypotheses | Objects | Previous | Resolved | Introduced | Still missing |
|---|---:|---:|---:|---:|---:|
| PCI off | 171 | 213 | 61 | 29 | 181 |
| PCI on | 179 | 245 | 61 | 28 | 212 |

Each local profile reported 19 additional compiler warnings and the RWX
segment warning. All four final links failed. No executable was retained.

## Device model and sysfs

The device stage adds RLX I/O mapping and nine driver core sources.
Only profiles with PCI enabled link the ten additional PCI sources.
The diagnostic verifies the resolved configuration and checks for
PCI driver symbols leaking into the non-PCI profile. It also checks for
device registration, bus enumeration and mapping functions. A separate
stage adds the seven sources listed in the reference fs/sysfs/Makefile.

The device and sysfs stages each run the instruction scan, cache checks,
export checks and actual linker diagnostic. The GitHub Actions job
summary displays the counts from that run. A passing workflow means the
probe ran as expected. Check the link exit status separately.

The pinned arch/rlx/bsp/vmlinux.lds.S explicitly assigns FLAGS(7) to the
text PT_LOAD segment. The generated script retains this request for read,
write and execute access. The warning remains visible pending layout
validation. No device, flash or memory permissions were changed.

| Both flash hypotheses | Objects | After I/O | After devices | After sysfs | Net change from I/O |
|---|---:|---:|---:|---:|---:|
| PCI off | 188 | 181 | 178 | 191 | +10 |
| PCI on | 206 | 212 | 179 | 192 | -20 |

Driver core and mapping resolved 10 references without PCI. With PCI,
40 were resolved. Both configurations added seven references. Sysfs
resolved 14 and introduced 27 in each profile. The two added stages
produced 17 compiler warnings without PCI and 27 with PCI. All four
final links exited with status 1 and retained no image.

In a separate 4 MiB PCI pilot, adding fs/dcache.c left 192 unresolved
names, adding fs/inode.c next raised this to 198 and adding fs/libfs.c
raised it to 201. These three sources remain outside the matrix. A
future VFS integration needs to account for superblock management,
writeback and mount dependencies together.

## Single-profile VFS pilot

Run the following command with the same pinned archive, Kconfiglib and
cross compiler used above.

```sh
python3 -m scripts.rlx_vfs_pilot reference/me-inner.tar > vfs-pilot.json
```

The pilot builds the 4 MiB PCI hypothesis once and shares that temporary
sysfs object across three cumulative VFS trials. Each added source compiles
once. Each stage links against the previous partial object, checks required
exports, instructions and cache operations, and repeats the executable link
diagnostic. The negative instruction control still runs. No prior workspace
objects are loaded. The regular audit still runs all four profiles.

[Local pilot results](../research/RLX_VFS_PILOT.json) measure changes from
the preceding stage. With the sysfs base already built, the three stages
together took approximately 10 seconds locally. This excludes archive
processing, configuration and the initial 206 objects. The clean pilot
completed in 66 seconds and reproduced all three partial object hashes.

| Trial | Cumulative new sources | Resolved | Introduced | Remaining |
|---|---:|---:|---:|---:|
| Directory cache, inodes and libfs | 3 | 25 | 34 | 201 |
| Mounts, superblocks and writeback | 10 | 20 | 21 | 202 |
| File operations and procfs | 20 | 26 | 38 | 214 |

These are partial links on the related BSP. The 20-source trial exposes
additional dependencies including locking, page cache and block device
support. It has not been promoted to the full matrix. A successful pilot
process indicates that the diagnostics ran, even if the linker failed.
