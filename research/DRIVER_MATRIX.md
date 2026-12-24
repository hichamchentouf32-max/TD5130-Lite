# Driver feasibility

- RTL8672 Lexra toolchain candidate: https://github.com/infinite-monkeys/rtl8672-toolchain . Build and ABI not verified.
- Historical rtl8192cd driver on RTL8196C + RTL8188RE: https://forum.archive.openwrt.org/viewtopic.php?id=46606 . Different SoC; Linux 2.6 legacy; not a secure release candidate.
- Realtek release notes: https://www.osslab.com.tw/wp-content/uploads/2017/01/RTL819X_Firmware_Release_Note_v2.4.pdf . Repeater features in related family are encouraging but not proof on TD5130.
- Modern rtl8xxxu concurrent mode patch targets 8188F, not RE: https://lwn.net/Articles/956031/ . Do not assume interchangeability.

Acceptance: identify bus and exact chip, verify license, build driver, test STA and AP independently, then concurrent WPA2 AP+STA on same channel. No release until security maintenance and recovery are demonstrated.
