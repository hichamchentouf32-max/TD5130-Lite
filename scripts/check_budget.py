"""Host-side image size check; never writes device flash."""
import argparse
from pathlib import Path

def fits(size, partition, goal=3*1024*1024):
    return 0 < size <= min(partition, goal) and partition > 0

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("image", type=Path)
    p.add_argument("--partition-bytes", required=True, type=int)
    a = p.parse_args()
    size = a.image.stat().st_size
    ok = fits(size, a.partition_bytes)
    print(f"Image: {size} bytes; size check: {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1

if __name__ == "__main__":
    raise SystemExit(main())
