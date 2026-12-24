# Hardware validation before any flash write

- Photograph both sides of the disconnected board and record PCB revision and chip markings.
- Confirm flash part and capacity from its datasheet.
- Identify UART ground and logic voltage before connecting a compatible adapter; never connect adapter power.
- Obtain boot log and read-only partition information if authorized console access is available.
- Establish a verified recovery method and two matching read-only backup hashes. Keep original firmware, credentials and calibration data private.
- Confirm wireless interface modes and same-channel AP+STA on the actual radio.

No flash write is authorized by this checklist. No hardware evidence collected yet.
