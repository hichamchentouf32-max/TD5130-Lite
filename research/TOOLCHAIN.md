# Lexra toolchain candidates

Preferred investigation: https://jnilo1.github.io/rtl8196e-gateway/1-Build-Environment/ — documents GCC 15.2, binutils 2.45.1, musl 1.2.6, crosstool-NG 1.29.0. Target RTL8196E differs from RTL8672; CPU revision, endianness and ABI require confirmation. No compatibility claim.

Fallback: https://github.com/infinite-monkeys/rtl8672-toolchain (historical GPL-derived source). Audit provenance and license before redistribution.

Validation: pin source commits and archive digests, build in isolated Linux environment, record compiler version and flags, compile a freestanding object, inspect ELF headers and disassembly for unsupported unaligned load/store instructions, then validate execution on owned hardware after recovery readiness. Generic MIPS emulation is not proof of Lexra compatibility.

Status: documentation reviewed; toolchain not built or executed.
