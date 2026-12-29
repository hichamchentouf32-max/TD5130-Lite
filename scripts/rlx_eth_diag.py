"""Optional wired networking build in a fresh diagnostic scratch tree."""
import sys
from pathlib import Path

from scripts.rlx_kbuild import substitute
from scripts.audit_rlx_config import config_environment
from scripts.rlx_link import adapt_switch, ethernet_comparison

ON = "NET PACKET NETDEVICES NET_ETHERNET RTL_8676HWNAT RTL_819X_SWCORE RTL_LAYERED_DRIVER RTL_LAYERED_ASIC_DRIVER RTL_LAYERED_DRIVER_L2 RTL_HW_MULTICAST_ONLY BRIDGE NETFILTER_XTABLES RTL867X_IPV4_ACC_NONE INET NETFILTER COMPAT_NET_DEV_OPS RTL_ETH_PRIV_SKB".split()
OFF = "PCI MTD WLAN RTL8192CD RTL_8367B IPV6 RTK_VLAN_SUPPORT RTL_IPTABLES_FAST_PATH RTL_FAST_BRIDGE NF_CONNTRACK ETHWAN RTL_MULTI_LAN_DEV RTL_MULTI_ETH_WAN GPIO_LED_TR068 WIRELESS".split()


def configure(tree):
    import kconfiglib
    with config_environment(tree):
        k = kconfiglib.Kconfig("arch/rlx/Kconfig", warn_to_stderr=False, encoding="latin-1")
        k.load_config(".config")
        for key in ON + OFF:
            if key in k.syms:
                k.syms[key].set_value("y" if key in ON else "n")
        bad = [key for key in ON if k.syms[key].str_value != "y"]
        bad += [key for key in OFF if key in k.syms and k.syms[key].str_value in ("y", "m")]
        if bad:
            raise ValueError(str(bad))
        k.write_config(".config")


def compare_filters(text):
    for side in ("src", "dst"):
        field = side + "FilterIpAddrMask_"
        text = substitute(text, f"rule2->{field} != rule2->{field}",
                          f"rule1->{field} != rule2->{field}")
    return substitute(text, "rule1->dstFilterIgnoreL4_==0 && rule1->dstFilterIgnoreL4_==0",
                      "rule1->dstFilterIgnoreL4_==0 && rule1->dstFilterIgnoreL3L4_==0")


def optional(tree):
    for path, old, new in [
        ("drivers/net/Makefile", "obj-$(CONFIG_NET) += ethctl_implement.o", ""),
        ("drivers/net/rtl819x/rtl_nic.c", "eth_ctl((struct eth_arg *)rq->ifr_data);", "return -EOPNOTSUPP;"),
        ("drivers/net/rtl819x/AsicDriver/rtl865x_asicL2.c",
         "if (rtl8651_tblAsicDrvPara.externalPHYProperty & RTL8676_TBLASIC_EXTPHYPROPERTY_PORT0_RTL8367B) {\n\t\textern int RL6000_vlan_set(void);",
         "#ifdef CONFIG_RTL_8367B\n\tif (rtl8651_tblAsicDrvPara.externalPHYProperty & RTL8676_TBLASIC_EXTPHYPROPERTY_PORT0_RTL8367B) {\n\t\textern int RL6000_vlan_set(void);"),
        ("drivers/net/rtl819x/AsicDriver/rtl865x_asicL2.c", "RL6000_cpu_tag(1);\n\t}", "RL6000_cpu_tag(1);\n\t}\n#endif")]:
        file = tree / path
        file.write_text(substitute(file.read_text("latin1"), old, new), encoding="latin1")


def strict_access(tree):
    header = tree / "arch/rlx/include/asm/unaligned.h"
    header.write_text(substitute(header.read_text(), "be_struct.h", "be_byteshift.h"))
    # GCC 14 can recombine plain byte shifts into LWL/LWR pairs.
    shifts = tree / "include/linux/unaligned/be_byteshift.h"
    text = substitute(shifts.read_text(), "__get_unaligned_be32(const u8 *p)",
                      "__get_unaligned_be32(const volatile u8 *p)")
    shifts.write_text(substitute(text, "return p[0] << 24", "return (u32)p[0] << 24"))
    stp = tree / "net/bridge/br_stp_bpdu.c"
    cost = "(buf[10] << 24) |\n\t\t\t(buf[11] << 16) |\n\t\t\t(buf[12] << 8) |\n\t\t\tbuf[13]"
    stp.write_text(substitute(stp.read_text(), cost, "get_unaligned_be32(buf + 10)"))
    for name, copies in {
        "gen_stats": [("d->tc_stats." + key, "b->" + key) for key in ("bytes", "packets")],
        "gen_estimator": [("n" + key, "e->bstats->" + key) for key in ("bytes", "packets")] +
                         [("est->last_" + key, "bstats->" + key) for key in ("bytes", "packets")]
    }.items():
        file = tree / ("net/core/" + name + ".c")
        text = file.read_text("latin1")
        for dest, source in copies:
            text = substitute(text, f"{dest} = {source};",
                              f"memcpy(&{dest}, &{source}, sizeof({source}));")
        file.write_text(text, encoding="latin1")


def prototypes(tree):
    rings = tree / "drivers/net/rtl819x/rtl865xc_swNic.h"
    text = rings.read_text("latin1")
    for side in ("Rx", "Tx"):
        name = f"userNeed{side}PkthdrRingCnt"
        text = substitute(text, name + "[]", name + f"[RTL865X_SWNIC_{side.upper()}RING_HW_PKTDESC]")
    rings.write_text(text, encoding="latin1")
    nic = tree / "drivers/net/rtl819x/rtl_nic.c"
    anchor = '#include "rtl.h"'
    declarations = """
#include "common/rtl865x_eventMgr.h"
void FullAndSemiReset(void);
int32 rtl865x_initAsicL3(void);
int32 rtl8651_initMldSnooping(void);
int32 rtl865x_layer2_reinit(void);
void rtl865x_igmpLinkStatusChangeCallback(uint32, rtl_igmpPortInfo_t *);
int32 rtl_setIgmpSnoopingModuleStaticRouterPortMask(uint32, uint32);
int32 rtl_setIgmpSnoopingModuleUnknownMCastFloodMap(uint32, uint32);
"""
    nic.write_text(substitute(nic.read_text("latin1"), anchor, anchor + declarations),
                   encoding="latin1")


def stage(tree):
    config = (tree / ".config").read_text().splitlines()
    if not {'# CONFIG_NET is not set', '# CONFIG_MTD is not set',
            'CONFIG_CMDLINE="console=ttyS0,115200 rdinit=/init"',
            'CONFIG_INITRAMFS_SOURCE="ramfs.list"'} <= set(config):
        raise ValueError("expected a fresh diagnostic RAM build")
    configure(tree)
    config = (tree / ".config").read_text().splitlines()
    defines = ["#define " + line.split("=")[0] + " 1" for line in config if line.endswith("=y")]

    for stem in ("rtl865x_netif", "rtl865x_asicL2"):
        path, = (tree / "drivers/net/rtl819x").glob("*/" + stem + ".c")
        path.write_text(adapt_switch(stem, path.read_text("latin1")), encoding="latin1")
    path = tree / "net/ethernet/eth.c"
    path.write_text(ethernet_comparison(path.read_text("latin1"), defines), encoding="latin1")
    for path in (tree / "drivers/net/rtl819x").rglob("Makefile"):
        text = path.read_text("latin1")
        if "-Werror" in text:
            path.write_text(text.replace("-Werror", "-Wno-error"), encoding="latin1")

    netif = tree / "drivers/net/rtl819x/common/rtl865x_netif.c"
    netif.write_text(compare_filters(netif.read_text("latin1")), encoding="latin1")
    optional(tree)
    strict_access(tree)
    prototypes(tree)


if __name__ == "__main__":
    stage(Path(sys.argv[1]).resolve())
