# RLX Kbuild diagnostic

The pinned D-Link Linux 2.6.30.9 source is a related BSP. A link result
alone cannot establish TD5130 compatibility. Keep all products offline.
No target programs are run by these commands.

## Reproduction

Use an isolated disposable build environment with the pinned source
archive and Kconfiglib 14.1.0 described in RLX_CONFIG_RESOLUTION.md.
Local tools were GNU Make 4.4.1, Perl, a host C compiler, Debian
mips-linux-gnu-gcc-14 and cross binutils. Kbuild executes make recipes
and host tools compiled from source. Review those inputs first.

From the repository root, with a fresh destination, run

```sh
python3 -m scripts.rlx_kbuild reference/me-inner.tar work-rlx --minimal
cd work-rlx/linux
make -j4 -k ARCH=rlx CROSS_COMPILE=mips-linux-gnu- CC=mips-linux-gnu-gcc-14 \
  BUILDDIR="$PWD/.." KCFLAGS="-march=mips1 -std=gnu89 -fno-pie -Wno-error=attributes" \
  KAFLAGS="-march=mips1" vmlinux </dev/null
```

The source preparation command checks the archive hash and skips binary
objects and libraries. The full diagnostic profile is available by
omitting --minimal and using a different, fresh destination. Kbuild
uses the parent directory for shared headers. Leaving BUILDDIR empty
created a dangling -I option that consumed -D__KERNEL__.

The scratch adaptations use the legacy GCC 4 compatibility header,
the previously tested page aliases, explicit assembly mode around cache
operations, generated Linux configuration headers, the single PCI controller
hypothesis, the guarded watchdog and a Perl-compatible time constant check.
Unused-but-set warnings in RLX memory code stay visible without stopping
the build. None of these changes establishes hardware compatibility.

## Scope

The initial network-enabled build produced fs/built-in.o and mm/built-in.o
but stopped before final link. The source-only tree lacks 16 requested
MTD library inputs because precompiled libraries are excluded. The archive's
drivers/product directory contains its Makefile but lacks product.o and
product.c. Generic binutils also rejected mflxc0 and mtlxc0 in irq_vec.
The original network drivers have additional compilation errors.

The minimal experiment uses the CPU interrupt path with vector interrupts
off, serial console support and the 4 MiB configuration hypothesis. It
excludes PCI, DSL, networking, wireless, block devices, MTD, USB and the
unavailable product object. The board GPIO and USB PHY sources are
conditional on the corresponding hardware features. No dummy functions
are used to satisfy missing symbols. These choices affect hardware
initialization and need physical validation.

## Static checks and limits

Run from the repository root after a successful build.

```sh
python3 -m scripts.inspect_rlx_kernel work-rlx/linux
```

The inspector checks the ELF32 executable type, byte order, entry point,
load segment bounds and symbols. It compares executable section word counts
for selected instructions with objdump. The mips:4000 decoder recognizes
the cache operations that the default MIPS I decoder prints as data.
This decoder setting does not change the compilation target.

The first minimal link attempt had six distinct unresolved names. Kbuild
selected the vector dispatch assembly without CONFIG_IRQ_VEC, and the
Ethernet control object without CONFIG_NET. Gating each on its feature
removed these dependencies without suppressing linker checks. The first
successful executable had ten excluded instructions in unlzma. The current
minimal profile selects gzip for the initial RAM disk and disables the
LZMA and bzip2 decompressors. The original linked trial is preserved in
[the comparison report](../research/RLX_KBUILD_MINIMAL.json).

The executable has no usable root filesystem. CONFIG_INITRAMFS_SOURCE is
empty and the inherited command line names root=31:1 despite MTD being
disabled. The kernel also reads boot arguments supplied by the platform.
The load segment still requests RWX. The compiler, actual CPU, interrupt
mapping, cache operations, RAM layout and console settings are unverified
on the physical board. Never use a diagnostic ELF as a router update.
These reports are local measurements. Host unit tests do not build or
boot this kernel. Build metadata can change file hashes.

## Separate RAM userspace experiment

The [embedded archive report](../research/RLX_RAMFS.json) describes a
later minimal build with a gzip initramfs. The empty filesystem limitation
above applies to the earlier baseline.

Use the reviewed busybox-candidate and busybox.config from successful
[run 52105198935](https://github.com/hichamchentouf32-max/TD5130-Lite/actions/runs/52105198935)
and applets.txt and stage.json from [run 52108533126](https://github.com/hichamchentouf32-max/TD5130-Lite/actions/runs/52108533126).
Place these four files directly in evidence/. Before running make in
a fresh --minimal tree, run from the repository root

```sh
python3 -m scripts.rlx_ramfs work-rlx/linux evidence
```

Run the Kbuild command above, then return to the repository root and run

```sh
python3 -m scripts.inspect_rlx_ramfs work-rlx/linux
```

Use a fresh build for manifest changes. An incremental build retained the
old archive after a symlink changed to an executable. The verifier reads
.init.ramfs directly from the linked ELF, checks 20 newc entries including
modes and device numbers and compares the executable and script contents.

The diagnostic /init uses Linux MIPS O32 write, execve and pause. It
requests a console message before replacing itself with /sbin/init.
An execve error requests a second message and waits. There is no automatic
shell. BusyBox init should read /etc/inittab and run /etc/rcS. The script
requests proc and sysfs mounts before printing its final marker.
For observed output in generic userspace emulation, see below.

The BusyBox ELF contains 22 LL, 22 SC and 54 SYNC instructions. The
related kernel contains exception handlers for those operations in
arch/rlx/kernel/traps.c. Their behavior on this board remains unknown.
The launcher itself has none of these instructions. CONFIG_CMDLINE now
requests rdinit=/init without a flash root. The platform can replace
the command line in prom.c. No target execution, physical boot,
mount, radio or network behavior was verified.

## Generic MIPS userspace check

The workflow [rlx-pid1.yml](../.github/workflows/rlx-pid1.yml) runs on
a disposable Ubuntu runner. It requires the reviewed BusyBox artifact
from run 52105198935. If that artifact expires, supply a reviewed rebuild
and verify its digest before updating the run reference.

The local GCC 14 build of /init matched the file extracted from the
linked kernel in [RLX_RAMFS.json](../research/RLX_RAMFS.json) byte for
byte. The Ubuntu cross compiler produced a different ELF digest. Compare
the combined .text and .rodata payload against the embedded copy using
the following commands on the extracted launcher.

```sh
mips-linux-gnu-objcopy -O binary -j .text -j .rodata init init.code
echo '95c17f212744e9ba48158563069efcfd52f759d887422b2e685a1250096028f8  init.code' | sha256sum -c -
```

The negative control removes /sbin/init for three seconds. The launcher
must report the attempted handoff and the execve error, then remain alive.
The second test restores the link and gives BusyBox eight seconds to
reach the final rcS marker with set -eu enabled. Both checks reject early
exit. The namespace supervisor is killed at the deadline and unshare
terminates its child. Console and null are ordinary files here.

QEMU translates MIPS userspace instructions and uses the runner kernel
for system calls. This leaves the router bootloader, memory layout,
serial port and RLX exception handling untested. No flash image is produced.

[Run 52480187306](https://github.com/hichamchentouf32-max/TD5130-Lite/actions/runs/52480187306)
passed both controls on 2026-12-29. The normal path ran as root inside
the disposable VM with isolated mount, PID and network namespaces and
a chroot. It did not use a separate user namespace. The log included

```text
TD5130 RAM: PID 1 before BusyBox
init started: BusyBox v1.37.0 (2026-12-27 12:28:05 UTC)
starting pid 4, tty '': '/bin/sh /etc/rcS'
TD5130 experimental offline userspace baseline
```

Reaching this marker implies the mount commands returned success under
the host kernel. No independent mount table inspection was performed.

## Optional diagnostic command line experiment

In a fresh minimal tree after rlx_ramfs and before make, run

```sh
python3 -m scripts.rlx_diag_cmdline work-rlx/linux
```

The pinned donor's bsp_prom_meminit copied its boot arguments over
arcs_cmdline before arch_mem_init consumed it. This variant keeps the
compiled console and rdinit arguments. Only the donor's memory parser
sees a bounded copy of the first 255 bytes of the assumed boot argument
area. This still relies on a readable donor address, a valid mem= hint
or the donor's 32 MiB fallback. Other boot arguments are ignored, including
any board-specific reservations. Keep this variant offline.

[Fresh link report](../research/RLX_RAM_DIAG.json) records the separate
diagnostic build. The two configs differed only by the generated timestamp.
nm on arch/rlx/bsp/prom.o showed memparse and no arcs_cmdline reference.
The linked arcs_cmdline data contained console=ttyS0,115200 rdinit=/init.
The embedded archive passed the same checks as the baseline. The RWX load
segment warning persists. Networking and MTD remain disabled.

## Saved serial text

Run `python3 -m scripts.inspect_boot_identity boot.txt` locally.
The pre_kernel_hints field records first matching line numbers before
the first recognized Linux banner. It distinguishes TFTP client, server,
error, explicit RAM menu and flash operation text. Patterns are synthetic
and conservative. A partial capture can omit the banner, and a menu
cannot prove what a transfer will do. Missing matches mean unknown.
Keep logs private. No packet is sent and no image is accepted for upload.
