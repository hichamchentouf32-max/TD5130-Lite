#!/bin/sh
# Compile only; no device access. Supply a verified Lexra toolchain prefix.
set -eu
: "${CROSS_COMPILE:?Set verified Lexra toolchain prefix}"
out="${1:-build/probe}"
mkdir -p "$out"
"${CROSS_COMPILE}gcc" --version > "$out/compiler.txt"
"${CROSS_COMPILE}gcc" -Os -ffreestanding -fno-builtin -fno-pic -c toolchain/probe.c -o "$out/probe.o"
"${CROSS_COMPILE}readelf" -h -A "$out/probe.o" > "$out/elf.txt"
"${CROSS_COMPILE}objdump" -dr "$out/probe.o" > "$out/disassembly.txt"
if grep -E '[[:space:]](lwl|lwr|swl|swr)[[:space:]]' "$out/disassembly.txt"; then
    echo "Potential unsupported Lexra instructions" >&2
    exit 1
fi
echo "Preliminary instruction check passed; ABI and hardware execution remain unverified."
