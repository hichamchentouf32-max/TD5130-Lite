#!/bin/sh
set -eu
: "${CROSS_COMPILE:?Set candidate compiler prefix}"
out=build/candidate
mkdir -p "$out"
"${CROSS_COMPILE}gcc" --version > "$out/version.txt"
for opt in 0 1 2 3 s; do
  "${CROSS_COMPILE}gcc" -O"$opt" -msoft-float -ffreestanding -fno-builtin -c toolchain/probe.c -o "$out/probe-$opt.o"
  "${CROSS_COMPILE}readelf" -h -A "$out/probe-$opt.o" > "$out/elf-$opt.txt"
  "${CROSS_COMPILE}objdump" -dr "$out/probe-$opt.o" > "$out/dis-$opt.txt"
  grep -qi 'soft float' "$out/elf-$opt.txt"
  if grep -E '[[:space:]](lwl|lwr|swl|swr)[[:space:]]' "$out/dis-$opt.txt"; then exit 1; fi
done
echo 'Five compile-only probes passed; full ISA, linking and hardware remain unverified.'
