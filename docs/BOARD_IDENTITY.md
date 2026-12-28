# TD5130 identity and hardware candidates (2026-12-27)

The owner's exterior case label identifies the device as **TD5130**. The board
sticker says **TD5130/TD5136**; it is not evidence of a different model. Both
labels agree with a shared board family. The close-ups show a Realtek logo
and partial RTL86 marking. The exact part and revision remain uncertain.
U6 reads Nanya NT5SV16M16 with an uncertain suffix. Its 54 leads and
marking are consistent with [256 Mbit SDR SDRAM](https://datasheet.octopart.com/NT5SV16M16CS-75B-Nanya-datasheet-180870515.pdf)
(32 MiB per chip). This supports both TD5130 profiles. It does not
measure usable memory or identify firmware storage. Keep the board total
unverified pending boot evidence. The Wi-Fi and flash parts remain open.
Only non-sensitive physical facts are recorded;
the photographs, MAC, serial numbers and network credentials are not included.

| Documented model | SoC family | Wi-Fi | RAM | Total serial flash |
|---|---|---|---|---|
| TD5130 | RTL8672 | RTL8188RE | 32 MiB | 4 MiB |
| TD5130 (alternative capacity in manual) | RTL8672 | RTL8188RE | 32 MiB | 8 MiB |
| TD5136 | RTL8672 | RTL8192CE | 32 MiB | 8 MiB |

Sources: [TD5130 2012 guide, specs](https://www.speedguide.net/images/hardware/technicolorthomson/td5130_ug.pdf),
[TD5130 alternative manual, p. 106](https://www.manualslib.com/manual/1309981/Technicolor-Td5130.html?page=106),
[TD5136 manual, specs](https://manualzz.com/doc/63080206/technicolor-td5136-wireless-adsl2--gateway-user-s-manual).
These are documented configurations, not an exhaustive hardware catalog.

Run from the repository root:
```sh
python3 -m scripts.identify_board
```

An optional path to a JSON file with the same fields as
`hardware/observed_board.json` permits matching newly observed facts.
Unknown facts remain null. No inferred flash size is substituted for an
actual reading. The current result is two TD5130 candidates. A complete
match is a documented profile match only, not a verified platform port;
a mismatch must be investigated, never coerced to a known profile.
The tool does not access a device or generate an image.

## Consequences for native work

Keep the existing 4 MiB planning reference as the conservative sizing
assumption, not a flash map. Do not promote the TD5136 radio to the actual
TD5130 or assume that a shared driver supports both. The native RTL8672
kernel port remains separate from Wi-Fi support. Confirm the actual SoC
and radio markings, read-only boot identification, flash part and geometry
before selecting an exact config. Actual writable partition size, boot
format, recovery and AP+STA functionality still require independent proof.
No flash permission is granted by this tool.

Additional source leads: [RTL8672 toolchain](https://github.com/infinite-monkeys/rtl8672-toolchain)
reports extraction from TRENDnet GPL sources, but does not establish a
compatible newer target kernel. [TRENDnet GPL catalog](https://www.trendnet.com/support/gpl-source-codes.asp)
is a follow-up lead; specific compatible packages not confirmed.

A related donor kernel returns the literal RTL8672 as its system-type string
even under an RTL8676 configuration. Do not use the printed label by itself
as the SoC observation. The read-only [boot identity intake](RLX_CONFIG_RESOLUTION.md)
can retain raw PRID observations separately from reference-name matches.
