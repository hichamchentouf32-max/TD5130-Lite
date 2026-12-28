"""Prepare a fresh offline Kbuild diagnostic tree from the pinned source only."""
import argparse
from pathlib import Path, PurePosixPath
import tarfile

from scripts import audit_rlx_config as cfg
from scripts.audit_rlx_objects import ME_SHA
from scripts.rlx_link import page_aliases, single_controller
from scripts.rlx_repeater import guard_watchdog


def layout(name):
    root = cfg.PINNED[ME_SHA] + "/"
    shared = root.split("/kernel/")[0] + "/include/"
    if name.startswith(root):
        path = PurePosixPath(name[len(root):])
        if not path.parts or path.is_absolute() or ".." in path.parts:
            raise ValueError("invalid kernel member")
        if path.name != "Makefile.lib" and path.suffix in {".o", ".a", ".ko", ".cmd", ".so", ".elf", ".bin", ".gz", ".lib"}:
            return None
        if str(path).startswith(("Documentation/", "include/config/")):
            return None
        return Path("linux") / path
    if name.startswith(shared):
        tail = name[len(shared):]
        if "/" not in tail and tail.endswith(".h"):
            return Path("include") / tail
    return None


def extract(archive, out, shared_only=False):
    if cfg.digest(archive) != ME_SHA:
        raise ValueError("wrong source digest")
    with tarfile.open(archive, "r:") as tar:
        for member in tar:
            if not member.isfile() or not 0 <= member.size <= 4 * 1024**2:
                continue
            rel = layout(member.name)
            if rel is None or (shared_only and rel.parts[0] != "include"):
                continue
            data = tar.extractfile(member).read()
            if b"\0" in data:
                continue
            path = out / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if data.startswith(b"#!") and member.mode & 0o111:
                path.chmod(0o755)


def substitute(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError("unexpected source layout for " + old)
    return text.replace(old, new)


def adapt(tree):
    (tree / "include/autoconf.h").write_text("#include <linux/autoconf.h>\n")
    def edit(name, fn):
        path = tree / name
        path.write_text(fn(path.read_text(encoding="latin1")), encoding="latin1")
    bsp = "arch/rlx/bsp/"
    edit(bsp + "pci.c", single_controller)
    edit(bsp + "irq.c", lambda s: substitute(s, "(PCI_IRQ)", "(BSP_PCIE_IRQ)", 2))
    edit(bsp + "watchdog.c", guard_watchdog)
    edit(bsp + "rtl8676_gpio.h", lambda s: substitute(s, "<autoconf.h>", "<linux/autoconf.h>"))
    edit("arch/rlx/mm/page-rlx.c", page_aliases)
    edit("arch/rlx/mm/cache-rlx.c", lambda s: substitute(
        s, '"cache %0, 0x000', '".set mips3\\ncache %0, 0x000', 3))
    edit("arch/rlx/mm/Makefile", lambda s: substitute(
        s, "-Werror", "-Werror -Wno-error=unused-but-set-variable"))
    edit("kernel/timeconst.pl", lambda s: substitute(s, "!defined(@val)", "!@val"))
    (tree / "include/linux/compiler-gcc14.h").write_text("#include <linux/compiler-gcc4.h>\n")


MIN_OFF = """PCI DEV_xDSL ATM RD_LZMA RD_BZIP2 ARCH_IRQ_VEC IRQ_VEC NET MTD USB_SUPPORT USB
BLOCK SQUASHFS MODULES DEBUG_INFO SOUND INPUT I2C SECURITY CRYPTO SYSVIPC
HOTPLUG RTL8192CD RTL_819X_SWCORE RTL_8367B RTL_8676HWNAT RTL867X_NETLOG""".split()


def gate_optional_sources(tree):
    net = tree / "drivers/net/Makefile"
    net.write_text(substitute(net.read_text(), "obj-y += ethctl_implement.o",
                              "obj-$(CONFIG_NET) += ethctl_implement.o"))
    genex = tree / "arch/rlx/kernel/genex.S"
    first = "NESTED(rlx_vec_dispatch, PT_SIZE, sp)"
    last = "    END(rlx_vec_dispatch)"
    text = substitute(genex.read_text(), first, "#ifdef CONFIG_IRQ_VEC\n" + first)
    genex.write_text(substitute(text, last, last + "\n#endif"))


def minimal_only(tree):
    # The archive has no product.c/product.o. Keep this experiment isolated.
    gate_optional_sources(tree)
    drivers = tree / "drivers/Makefile"
    drivers.write_text(substitute(drivers.read_text(), "obj-y                           += product/", ""))
    bsp = tree / "arch/rlx/bsp/Makefile"
    bsp.write_text(substitute(bsp.read_text(), "obj-y += rtl8676_gpio.o rtl_usb_phy.o",
                              "obj-$(CONFIG_RTL8192CD) += rtl8676_gpio.o\nobj-$(CONFIG_USB) += rtl_usb_phy.o"))


def configure(tree, minimal):
    import kconfiglib
    hwmon = tree / "drivers/hwmon/Kconfig"
    normalized, changed = cfg.normalize_kconfig("drivers/hwmon/Kconfig", hwmon.read_bytes())
    if not changed:
        raise ValueError("unrecognized Kconfig input")
    hwmon.write_bytes(normalized)
    with cfg.config_environment(tree):
        k = kconfiglib.Kconfig("arch/rlx/Kconfig", warn_to_stderr=False, encoding="latin-1")
        k.load_config(".config")
        changes = dict(cfg.STRICT_CHANGES, **{x: "y" if x == "4M_FLASH" else "n" for x in cfg.FLASH})
        changes.update(PCI="y", DEV_xDSL="n", ATM="n")
        if minimal:
            changes.update({x: "n" for x in MIN_OFF})
            changes["BLK_DEV_INITRD"] = "y"
        for key, val in changes.items():
            if key in k.syms and not k.syms[key].set_value(val):
                raise ValueError("cannot set " + key)
        expected = dict(cfg.CORE_REQUIRED, DEV_xDSL="n", ATM="n", PCI="y", **{"4M_FLASH": "y"})
        if minimal:
            expected.update({x: "n" for x in MIN_OFF if x in k.syms})
            expected.update(SERIAL_8250_CONSOLE="y", IRQ_CPU="y", BLK_DEV_INITRD="y")
        bad = [x for x, v in expected.items() if k.syms[x].str_value != v]
        if bad:
            raise ValueError("configuration mismatch " + str(bad))
        k.write_config(".config")


def prepare(archive, destination, minimal):
    destination = destination.resolve()
    destination.mkdir(exist_ok=False)
    extract(archive, destination)
    tree = destination / "linux"
    adapt(tree)
    if minimal:
        minimal_only(tree)
    configure(tree, minimal)
    return tree


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--minimal", action="store_true")
    args = parser.parse_args()
    print(prepare(args.archive, args.destination, args.minimal))
