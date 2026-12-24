# Baseline result — 2026-12-24

Evidence: https://github.com/hichamchentouf32-max/TD5130-Lite/actions/runs/51558629647

GCC 12.4 / binutils 2.42 produced ELF32 big-endian MIPS1 o32 relocatable object, hard-float ABI. Disassembly includes `lwl v0,0(a0)` and `lwr v0,3(a0)` despite bytewise C source. These are potential unsupported instructions on Lexra; generic MIPS baseline is rejected as a target compiler. Build success is not compatibility success. Next: verify a Lexra-specific compiler, soft-float ABI and instruction set. Artifact is not firmware.
