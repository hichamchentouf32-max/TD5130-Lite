# Read-only flash inventory (host-side)

The next hardware milestone is obtaining a trustworthy flash map from the
original firmware. The parser is ready to process a **saved text capture** of
`/proc/mtd` if a legitimately accessible Linux console provides it. No
console access is presumed. Never supply a raw flash dump or a device node.

Run from the repository root on the PC:

```sh
python3 -m scripts.inspect_mtd mtd.txt
```

For an explicitly chosen candidate entry (example only, not a TD5130 layout):

```sh
python3 -m scripts.inspect_mtd mtd.txt --candidate mtd1 --image-bytes 3145728
```

The JSON includes a hash of the text capture, reported entry sizes and erase
sizes, and optional raw-size / erase-rounded comparisons. It refuses malformed
or oversized captures, duplicate IDs and invalid geometry. It does NOT infer
physical flash capacity, partition offsets, protection flags or write
permission. MTD names and sizes alone do not establish which area is safe; some
entries can overlap or describe different chips.

Keep real captures, original firmware, full boot logs and identifying data
private. A hardware review must independently establish actual chip capacity,
offsets, reserved areas, backup consistency and recovery. All output remains
`flash_allowed: false`. The synthetic unit tests are not hardware evidence.
