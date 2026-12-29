"""Exercise the diagnostic byte helpers on the host using fixed-width types."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile

HEADER_SHA = "fce0e2dcf3adfff9f4a147453493aa5300791abedb72bd9c51ed45a550aa64bb"
CASES = r"""
#include "helper.h"
int main(void) {
    uint8_t buf[16];
    uint64_t x = UINT64_C(0x80000000ffffffff);
    unsigned i, off, j;
    for (i = 0; i < 4096; i++) {
        if (i == 1) x = 0;
        else if (i == 2) x = UINT64_MAX;
        else if (i > 2) x = x * UINT64_C(6364136223846793005) + 1;
        for (off = 0; off < 8; off++) {
            for (j = 0; j < sizeof(buf); j++) buf[j] = 0xa5;
            put_unaligned_be64(x, buf + off);
            for (j = 0; j < sizeof(buf); j++) {
                unsigned expected = (j < off || j >= off + 8) ? 0xa5 :
                    ((x >> (8 * (7 - (j - off)))) & 255);
                if (buf[j] != expected) return 1;
            }
            if (get_unaligned_be64(buf + off) != x ||
                get_unaligned_be32(buf + off) != (x >> 32) ||
                get_unaligned_be16(buf + off) != (x >> 48)) return 2;
        }
    }
    return 0;
}
"""


def check(tree):
    data = (tree / "include/linux/unaligned/be_byteshift.h").read_bytes()
    if hashlib.sha256(data).hexdigest() != HEADER_SHA:
        raise ValueError("unreviewed byte helper")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        (path / "linux").mkdir()
        (path / "linux/kernel.h").write_text("#include <stdint.h>\n" + "".join(
            f"typedef uint{n}_t u{n};\n" for n in (8, 16, 32, 64)))
        (path / "helper.h").write_bytes(data)
        (path / "check.c").write_text(CASES)
        subprocess.run(["cc", "-O2", "-std=c99", "-Wall", "-Werror", "-I.",
                        "-fsanitize=undefined", "-fno-sanitize-recover=all",
                        "check.c", "-o", "check"], cwd=path, check=True)
        subprocess.run(["./check"], cwd=path, check=True, timeout=20)
    return 4096 * 8


if __name__ == "__main__":
    print(check(Path(sys.argv[1])), "host cases passed")
