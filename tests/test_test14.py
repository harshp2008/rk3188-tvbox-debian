#!/usr/bin/env python3
"""Test 14 = eMMC migration test 1: the internal eMMC (dw_mmc at 0x1021c000)
is enabled in the DT and visible to Linux as /dev/mmcblk1, but strictly
read-only (patch 0020, mmcblk.kiui_force_ro=1); before a reboot the eMMC
clocks are ungated in the CRU (patch 0021) so the eMMC de-init of patch 0017
still reaches the controller once dw_mmc owns it. Root stays on the pen
drive. Laptop only."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test4 import config  # noqa: E402
from test_test9 import added, patch, read  # noqa: E402

CFG13 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test13")
CFG14 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test14")
T14 = os.path.join(ROOT, "out", "test14")
DTB2 = os.path.join(ROOT, "out", "test14", "dtb", "rk3188-kiui-box-uart2.dtb")


# The body of the &emmc node in the board's .dtsi.
def emmc_node(dtsi):
    m = re.search(r"\n&emmc \{\n(.*?)\n\};\n", dtsi, re.S)
    assert m, "no &emmc node"
    return m.group(1)


# Kernel patches 0020 (eMMC read-only) and 0021 (ungate before de-init).
class TestPatches(unittest.TestCase):
    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:21], ["%04d" % i for i in range(1, 22)])

    def test_0020_read_only(self):
        p = patch("0020-")
        self.assertIn("+++ b/drivers/mmc/core/block.c", p)
        a = added(p)
        self.assertIn("static bool kiui_force_ro = true;", a)
        self.assertIn("module_param(kiui_force_ro, bool, 0444);", a)
        self.assertIn("return kiui_force_ro && card && mmc_card_mmc(card);", a)
        self.assertIn("md->read_only = mmc_blk_readonly(card) || kiui_ro(card);", a)
        for op in ("REQ_OP_WRITE:", "REQ_OP_DISCARD:", "REQ_OP_SECURE_ERASE:", "REQ_OP_WRITE_ZEROES:"):
            self.assertIn(op, a)
        self.assertNotIn("case REQ_OP_READ", a)
        for op in ("MMC_DRV_OP_IOCTL ||", "MMC_DRV_OP_IOCTL_RPMB ||", "MMC_DRV_OP_BOOT_WP))"):
            self.assertIn(op, a)
        # the write refusal comes before any partition switch
        self.assertLess(p.index("kiui_force_ro: request op"), p.index(" \tret = mmc_blk_part_switch(card, md->part_type);"))

    def test_0021_ungate_before_m0(self):
        p = patch("0021-")
        a = added(p)
        self.assertIn("writel(BIT(14 + 16), rk3188_cru_base + RK2928_CLKGATE_CON(2));", a)
        self.assertIn("writel(BIT(12 + 16), rk3188_cru_base + RK2928_CLKGATE_CON(5));", a)
        self.assertIn('+\trk3188_emmc_clocks_on();\n \tkiui_log("M0 eMMC before:', p)

    @unittest.skipUnless(os.path.isdir(os.path.join(ROOT, "src", "linux-6.18.66")), "kernel source not fetched")
    def test_gate_bits_match_mainline_clock_tree(self):
        src = read("src", "linux-6.18.66", "drivers", "clk", "rockchip", "clk-rk3188.c")
        self.assertRegex(src, r'SCLK_EMMC, "sclk_emmc".*?\n.*?\n\s*RK2928_CLKGATE_CON\(2\), 14, GFLAGS')
        self.assertIn('GATE(HCLK_EMMC, "hclk_emmc", "hclk_peri", 0, RK2928_CLKGATE_CON(5), 12, GFLAGS)', src)


# The eMMC node: enabled, with nothing that could write or damage it.
class TestDeviceTree(unittest.TestCase):
    def setUp(self):
        self.dtsi = read("kernel", "dts", "rk3188-kiui-box.dtsi")
        self.node = emmc_node(self.dtsi)

    def test_node(self):
        n = self.node
        for want in ("bus-width = <8>;", "max-frequency = <37500000>;", "cap-mmc-highspeed;",
                     "non-removable;", "no-sd;", "no-sdio;", 'status = "okay";',
                     "pinctrl-0 = <&emmc_clk>, <&emmc_cmd>, <&emmc_rst>;"):
            self.assertIn(want, n)

    def test_nothing_risky(self):
        n = self.node
        for bad in ("cap-mmc-hw-reset", "vmmc-supply", "vqmmc-supply", "mmc-hs200", "mmc-ddr", "keep-power"):
            self.assertNotIn(bad, n)

    def test_alias(self):
        self.assertIn("mmc0 = &mmc0;", self.dtsi)
        self.assertIn("mmc1 = &emmc;", self.dtsi)


# The committed test-14 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG14), "test-14 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_the_release_changed(self):
        a, b = config(CFG13), config(CFG14)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 14.
class TestVersions(unittest.TestCase):
    def test_names(self):
        o = read("initramfs", "os-release")
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 14)
        self.assertIn("mmcblk1", o)

    def test_initramfs_never_picks_the_emmc(self):
        # held for test 14-16 (no mmcblk in /init); test 17 picks exactly the
        # emmcroot partition (tests/test_test17.py, test_initramfs_rootfs.py)
        self.assertIn('CANDIDATES="/dev/sda /dev/sda1"', read("initramfs", "init"))
        self.assertIn('EMMC_DEV=${EMMC_DEV:-/dev/mmcblk1p10}', read("initramfs", "root-choice.sh"))


# The built out/test14 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T14), "out/test14 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test14", read("out", "test14", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test14/plan-b/boot-planB-uart%d.img\n" % n, sums)

    def test_dtb_has_emmc_enabled(self):
        b = open(DTB2, "rb").read()
        i = b.find(b"mmc@1021c000")
        self.assertGreater(i, 0)
        self.assertIn(b"/mmc@1021c000", b)  # alias path string


if __name__ == "__main__":
    unittest.main()
