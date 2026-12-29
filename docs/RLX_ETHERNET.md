# Wired diagnostic kernel

This is a local cross-build of the pinned related Linux BSP. The
TD5130 processor revision, switch and port layout remain unknown. The
profile assumes the RLX5181 branch and an integrated switch. Keep the
ELF offline. It has no router update wrapper or confirmed memory map.

## Reproduce

Follow [RLX_KBUILD.md](RLX_KBUILD.md) for the toolchain, verified sources
and reviewed BusyBox inputs. Run in a disposable environment on a fresh
tree. Kbuild runs host tools and source Makefiles.

```sh
set -e
python3 -m scripts.rlx_kbuild reference/me-inner.tar work-wired --minimal
python3 -m scripts.rlx_ramfs work-wired/linux evidence
python3 -m scripts.rlx_diag_cmdline work-wired/linux
python3 -m scripts.rlx_eth_diag work-wired/linux
python3 -m scripts.check_rlx_byteorder work-wired/linux
(
  cd work-wired/linux
  make -j4 -k ARCH=rlx CROSS_COMPILE=mips-linux-gnu- CC=mips-linux-gnu-gcc-14 \
    DIR_LINUX="$PWD" DIR_BOARD="$PWD/arch/rlx" BUILDDIR="$PWD/.." \
    KCFLAGS="-march=mips1 -std=gnu89 -fno-pie -Wno-error=attributes" \
    KAFLAGS="-march=mips1" vmlinux </dev/null
)
python3 -m scripts.inspect_rlx_eth work-wired/linux
```

## Integration decisions

* The driver uses the legacy Linux network device API. The separate
  profile includes IPv4, packet sockets, bridging, Netfilter and Xtables.
  The vendor switch core requires the RTL_8676HWNAT configuration family.
  The selected mode is multicast only. Fast path acceleration, multi-WAN,
  PCI, Wi-Fi, MTD, external RTL8367B and the product LED hook are off.
* The vendor Ethernet test ioctl returns EOPNOTSUPP. Its optional
  implementation depended on GPIO and connection tracking. There is
  no placeholder implementation of the hardware. The external switch
  initialization calls are conditional on the actual Kconfig option.
* Added missing NIC declarations based on donor definitions, matched
  RX/TX array declarations, and corrected two IP mask self-comparisons
  and the repeated destination port condition in the rule comparator.
  These are source-level changes, pending runtime tests.
* The first linked build had 22 LWL and 22 LWR instructions. Packed
  statistics now use memcpy. Big-endian word decoding uses individual
  byte reads because GCC combined ordinary shifts back into instruction
  pairs. The bridge path cost uses the same helper. A host check uses
  fixed-width types, eight offsets and 4096 values with undefined behavior
  checks. It only exercises the byte helpers.
* The [linked report](../research/RLX_ETHERNET.json) checks the embedded
  archive, seven functions and ten object relocations. The executable
  scan covers selected opcodes and checks counts against objdump.
  Kernel counts exclude BusyBox, whose separate LL, SC and SYNC counts
  still require CPU or exception-handler validation.

## Remaining risks

The vendor switch subdirectory treats warnings as warnings in this
diagnostic build. Inspect the build log. Legacy array bounds diagnostics
in the exception table and networking queue code, the RWX load segment,
and 61 cache operations warrant further review. This Linux release is
obsolete. Do not expose it to live networks.

The RAM startup script does not bring up an interface. No target boot,
PHY negotiation, interrupt, DMA, packet exchange or recovery was tested.
A bootloader would need its own working network support to receive a
kernel over Ethernet before Linux starts.
