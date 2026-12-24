# TD5130-Lite — v0.1 feasibility

Goal: standalone 2.4 GHz Wi-Fi repeater for owned TD5130 hardware, without Ethernet uplink.

## Evidence
- [Manufacturer manual, appendix C](https://www.192-168-0-1login.org/manual_9698_td5130.pdf#page=46): RTL8672-VK, RTL8188RE-GR, RTL8305N-GR, 32 MB DDR1, 4 MB serial flash. Actual board revision unverified.
- [Lexra toolchain candidate](https://github.com/infinite-monkeys/rtl8672-toolchain): conventional MIPS builds cannot be assumed compatible.
- [Historical Realtek port](https://forum.archive.openwrt.org/viewtopic.php?id=46606): RTL8188RE reported working on RTL8196C, not proof of RTL8672 support or concurrent AP+STA. Legacy kernel security is a blocker.

## Design
Minimal Linux, BusyBox, compressed root filesystem; routed STA uplink plus AP with DHCP/DNS/NAT if supported. WPA2-AES, no WPS or remote administration. No DSL. Buildroot is a candidate, not a verified target. Single radio shares channel and airtime.

## Gates
1. Confirm board revision, flash capacity and partition boundaries.
2. Verify reproducible Lexra toolchain and licensing.
3. Verify maintainable kernel and radio driver, concurrent AP+STA.
4. Verify recovery and preserve bootloader/calibration; no flashing before recovery validation.
5. Measure image against actual writable partition and RAM under load. Aspirational limits: 3 MiB image, 16 MiB idle RAM; not guaranteed.
6. Test reconnect, WPA2, isolation, throughput and 24-hour stability on owned equipment.

Status: research only. No installable image, no hardware tests. Do not flash.
