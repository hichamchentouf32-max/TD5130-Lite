# Independent candidate userspace ELF audit

This audit targets a previously built experimental userspace BusyBox, GitHub
Actions run 51606932653. It does not assume that the TD5130 board uses the same
ABI or that this executable can run directly on its hardware.

Run locally if the candidate is available:

```sh
python3 -m scripts.audit_candidate_elf busybox-candidate
```

The script reads the ELF program headers and explicit MIPS ABI flags directly.
It checks ELF32 big-endian, executable MIPS I/O32, soft float, static executable
profile, table and segment bounds, alignment, and entry point validity.
The focused workflow also independently disassembles the same binary with
MIPS binutils and rejects the four known problematic LWL/LWR/SWL/SWR
instructions. Both checks are intentionally conservative. Neither proves an
entire ISA, validates all code paths, or establishes a kernel/driver ABI.

The old artifact is tied to a fixed run to avoid silently changing inputs.
If it expires the audit must fail until a new candidate is built and reviewed.
The result is not a firmware image and always retains
`native_rlx_execution_verified: false` and `flash_allowed: false`.
