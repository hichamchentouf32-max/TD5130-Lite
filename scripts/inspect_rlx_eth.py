"""Check an offline wired diagnostic build without executing target code."""
import json
from pathlib import Path
import subprocess
import sys

from scripts.inspect_rlx_ramfs import verify
from scripts.rlx_link import NETWORK_CALLS, check_direct_calls, check_exports
from scripts.rlx_eth_diag import ON, OFF

OBJECTS = {"ethernet-rtl_nic.o": "drivers/net/rtl819x/rtl_nic.o",
           "net_core-eth.o": "net/ethernet/eth.o", "net_core-dev.o": "net/core/dev.o"}
REQUIRED = set("swNic_init swNic_send swNic_receive re865x_probe "
               "rtl865x_initAsicL2 rtl865x_initVlanTable rtl865x_initNetifTable".split())


def validate(enabled, counts):
    required = set(ON) | {"CPU_RLX5181", "CPU_BIG_ENDIAN", "BLK_DEV_INITRD"}
    excluded = set(OFF) | {"CPU_HAS_ULS", "CPU_HAS_LLSC", "CPU_HAS_SYNC",
                            "HAVE_EFFICIENT_UNALIGNED_ACCESS"}
    bad = (required - enabled) | (excluded & enabled)
    if bad:
        raise ValueError("unexpected config " + str(sorted(bad)))
    if any(count for name, count in counts.items() if name != "cache"):
        raise ValueError("excluded kernel instruction " + str(counts))


def inspect(tree):
    report = verify(tree)
    enabled = {line[7:-2] for line in (tree / ".config").read_text().splitlines()
               if line.startswith("CONFIG_") and line.endswith("=y")}
    validate(enabled, report["disassembly_counts"])

    def run(cmd, cwd):
        return subprocess.check_output(cmd, cwd=cwd, text=True, timeout=60), ""

    symbols = run(["mips-linux-gnu-nm", "vmlinux"], tree)[0]
    check_exports(symbols, REQUIRED)
    calls = {OBJECTS[obj]: targets for obj, targets in NETWORK_CALLS.items()}
    check_direct_calls(tree, run, symbols, calls)
    report.update(network_functions=sorted(REQUIRED),
                  network_relocations={obj: sorted(v) for obj, v in calls.items()},
                  phy_verified=False, packets_verified=False, ethernet_recovery_verified=False)
    return report


if __name__ == "__main__":
    print(json.dumps(inspect(Path(sys.argv[1])), indent=2))
