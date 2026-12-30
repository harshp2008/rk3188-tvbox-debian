#!/usr/bin/env python3
"""Test 13: before a reboot, reset the OTG (micro-USB) port as the vendor
loader does before its own reset (FlashBoot 0x111c + 0x1278): UOC0_CON2
SOFT_CON_SEL = 0, SRST_USBOTG0/USBPHY0/OTGC0 pulse (CRU_SOFTRST_CON4
0x00e000e0 -> 0x00e00000), OTG DCTL soft disconnect, 150 ms; then the eMMC
de-init. Patch 0019, switch restart_usb_reset (default 1). Laptop only."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test4 import config  # noqa: E402
from test_test9 import added, patch, read  # noqa: E402

CFG12 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test12")
CFG13 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test13")
T13 = os.path.join(ROOT, "out", "test13")


# Kernel patch 0019: reset the OTG port before the eMMC de-init.
class TestPatch0019(unittest.TestCase):
    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:19], ["%04d" % i for i in range(1, 20)])

    def test_loader_sequence(self):
        a = added(patch("0019-"))
        self.assertIn("static int restart_usb_reset = 1;", a)
        i = [a.index(x) for x in ("writel(0x00040000, rk3188_grf_base + RK3188_GRF_UOC0_CON2);",
                                  "udelay(1100);",
                                  "writel(0x00e000e0, rk3188_cru_base + RK2928_SOFTRST_CON(4));",
                                  "writel(0x00e00000, rk3188_cru_base + RK2928_SOFTRST_CON(4));",
                                  "| 2, kiui_otg + RK3188_OTG_DCTL);",
                                  "mdelay(150);")]
        self.assertEqual(i, sorted(i))
        self.assertIn("#define RK3188_OTG_BASE\t\t0x10180000", a)
        self.assertIn("#define RK3188_GRF_UOC0_CON2\t0x114", a)

    def test_runs_before_emmc(self):
        p = patch("0019-")
        self.assertIn("+\trk3188_usb_otg_deinit();\t/* loader order: USB, then eMMC */\n \trk3188_emmc_deinit();", p)
        for tag in ("U0 ", "U1 ", "U2 "):
            self.assertIn('"' + tag, added(p))


# The committed test-13 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG13), "test-13 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_the_release_changed(self):
        a, b = config(CFG12), config(CFG13)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 13.
class TestVersions(unittest.TestCase):
    def test_names(self):
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', read("initramfs", "os-release")).group(1)), 13)
        self.assertIn("OTG USB reset + soft disconnect", read("initramfs", "os-release"))


# The built out/test13 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T13), "out/test13 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test13", read("out", "test13", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test13/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
