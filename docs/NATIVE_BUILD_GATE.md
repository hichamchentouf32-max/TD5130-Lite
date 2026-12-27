# Native build gate

The Linux 6.8 x86 diagnostic compiled 8192cd_osdep.o (run 51664784717). It intentionally leaves two RLX address operations undefined. It is not a module or a target build.

The legacy Realtek OpenWrt target Makefile specifies ARCH=rlx, Linux 3.10.49 and subtargets rtl819xd, rtl8196e, rtl8881a. None establishes TD5130/RTL8672 board support. Do not distribute this legacy kernel as a secure repeater.

## Required next evidence

- Actual board revision, SoC and wireless chip markings.
- Read-only boot log: CPU identification, kernel version, RAM, flash, partition map, PCI enumeration if available.
- Original firmware and recovery mechanism, verified before any write.
- Native kernel platform support: interrupts, clock, UART, flash, Ethernet, DMA and cache coherency.
- Exact Wi-Fi device ID and driver binding; AP+STA operation and WPA2-PSK validation.

The legacy preauthentication handler is quarantined only in the x86 diagnostic profile. This does not prove safe packet ownership or WPA2 operation. No fake DMA addresses or executable host driver are permitted.

## Release rule

No flashable artifact until board, recovery, partition and native runtime gates are verified. Keep flash_allowed false.

## Follow-up (2026-12-27)

Diagnostic run 51665072440 completed successfully, including artifact upload.
Its undefined symbols are explicitly `td5130_unresolved_rlx_bus_address`
and `td5130_unresolved_rlx_uncached_address`; neither is implemented. Compiler
warnings remain. The host object is still not linkable as a validated native
driver. The native milestone remains blocked on board/boot evidence.
See [MTD evidence intake](MTD_EVIDENCE.md) for offline inspection of a saved
partition listing. The tool does not update target metadata or authorize flash.

## Related RLX assembly probe (2026-12-27)

Four memory/checksum assembly objects compile for each strict experimental
profile, with genuine generated C structure offsets and an effective ULS
negative control. See [RLX object probe](RLX_OBJECT_PROBE.md). The generic
MIPS compiler and limited compatibility header bridge are diagnostic only.
This is not a complete or boot-tested TD5130 kernel.
