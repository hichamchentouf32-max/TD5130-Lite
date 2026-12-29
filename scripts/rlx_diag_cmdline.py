"""Separate the donor memory hint from the offline diagnostic command line."""
import hashlib
from pathlib import Path
import sys

from scripts.rlx_kbuild import substitute

PROM_SHA = "97a627fd4e510cfe0daa75d952d4f86b466903e85c176ee035b31005aba2dd71"
REQUIRED = {'CONFIG_CMDLINE="console=ttyS0,115200 rdinit=/init"',
            'CONFIG_INITRAMFS_SOURCE="ramfs.list"', '# CONFIG_NET is not set',
            '# CONFIG_MTD is not set', '# CONFIG_PCI is not set'}


def adapt(source, config):
    if not REQUIRED <= set(config.splitlines()):
        raise ValueError("expected offline RAM diagnostic configuration")
    if hashlib.sha256(source).hexdigest() != PROM_SHA:
        raise ValueError("unexpected or already patched prom.c")
    text = substitute(source.decode(), 'strlcpy(arcs_cmdline, bootargs, sizeof(arcs_cmdline));',
                      'char memory_args[CL_SIZE];\n'
                      '    memcpy(memory_args, bootargs, sizeof(memory_args) - 1);\n'
                      '    memory_args[sizeof(memory_args) - 1] = 0;')
    return substitute(text, 'strstr(arcs_cmdline, "mem=")',
                      'strstr(memory_args, "mem=")').encode()


if __name__ == "__main__":
    tree = Path(sys.argv[1])
    prom = tree / "arch/rlx/bsp/prom.c"
    prom.write_bytes(adapt(prom.read_bytes(), (tree / ".config").read_text()))
