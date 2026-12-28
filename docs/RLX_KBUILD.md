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
These messages are expected observations, not recorded output.

The BusyBox ELF contains 22 LL, 22 SC and 54 SYNC instructions. The
related kernel contains exception handlers for those operations in
arch/rlx/kernel/traps.c. Their behavior on this board remains unknown.
The launcher itself has none of these instructions. CONFIG_CMDLINE now
requests rdinit=/init without a flash root. The platform can replace
the command line in prom.c. No target execution, physical boot,
mount, radio or network behavior was verified.
