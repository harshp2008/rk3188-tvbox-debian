#!/usr/bin/env python3
"""Test 15 = eMMC migration test 2: the eMMC never left CMD1 power-up busy
under 6.18 (test 14, OCR 0x40ff8080). Patch 0022: run-time switches for the
CMD1 argument (default fixed 0x40300000; vendor loader 0x40ff8000; 0 =
mainline echo), the busy timeout, the poll gap, CMD1 logging, and dw_mmc
card-clock low-power gating, all for non-removable hosts only. 0020 (read
only), 0017/0021 (reboot de-init) unchanged. Laptop only."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test4 import config  # noqa: E402
from test_test9 import added, patch, read  # noqa: E402

CFG14 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test14")
CFG15 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test15")
T15 = os.path.join(ROOT, "out", "test15")


# Kernel patch 0022: run-time switches for the eMMC's CMD1 power-up.
class TestPatch0022(unittest.TestCase):
    def setUp(self):
        self.p = patch("0022-")
        self.a = added(self.p)

    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:22], ["%04d" % i for i in range(1, 23)])

    def test_files(self):
        self.assertIn("+++ b/drivers/mmc/core/mmc_ops.c", self.p)
        self.assertIn("+++ b/drivers/mmc/host/dw_mmc.c", self.p)
        self.assertNotIn("block.c", self.p)
        self.assertNotIn("clk-rk3188.c", self.p)

    def test_switches_and_defaults(self):
        a = self.a
        self.assertIn("static unsigned int kiui_cmd1_arg = 0x40300000;", a)
        self.assertIn("module_param(kiui_cmd1_arg, uint, 0644);", a)
        self.assertIn("static unsigned int kiui_cmd1_timeout_ms = 1000;", a)
        self.assertIn("static unsigned int kiui_cmd1_period_us = 1000;", a)
        self.assertIn("static unsigned int kiui_cmd1_log = 1;", a)
        self.assertIn("static bool kiui_no_lowpwr;", a)
        self.assertIn("module_param(kiui_no_lowpwr, bool, 0644);", a)

    def test_only_non_removable_hosts(self):
        self.assertIn("return !mmc_host_is_spi(host) && (host->caps & MMC_CAP_NONREMOVABLE);", self.a)
        self.assertIn("(slot->mmc->caps & MMC_CAP_NONREMOVABLE)))", self.a)

    def test_mainline_path_kept(self):
        # arg 0 = the unchanged mainline poll, with the configurable timeout
        self.assertIn("err = __mmc_poll_for_busy(host, MMC_OP_COND_PERIOD_US, tmo,", self.a)

    @unittest.skipUnless(os.path.isdir(os.path.join(ROOT, "src", "linux-6.18.66")), "kernel source not fetched")
    def test_mainline_path_kept_in_source(self):
        self.assertIn("cmd->arg = cmd->resp[0] | BIT(30);", read("src", "linux-6.18.66", "drivers", "mmc", "core", "mmc_ops.c"))

    def test_fixed_argument_used_for_every_cmd1(self):
        self.assertIn("cmd.arg = arg;", self.a)
        self.assertIn("cmd.flags = MMC_RSP_R3 | MMC_CMD_BCR;", self.a)
        self.assertIn("pr_info(\"%s: kiui-cmd1: #%u arg %08x resp %08x%s (%u ms)\\n\",", self.a)

    def test_read_only_and_reboot_patches_untouched(self):
        self.assertIn("static bool kiui_force_ro = true;", added(patch("0020-")))
        self.assertIn("rk3188_emmc_clocks_on();", added(patch("0021-")))


# The committed test-15 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG15), "test-15 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_the_release_changed(self):
        a, b = config(CFG14), config(CFG15)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 15.
class TestVersions(unittest.TestCase):
    def test_names(self):
        o = read("initramfs", "os-release")
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 15)
        self.assertIn("mmc_core.kiui_cmd1_", o)


# The built out/test15 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T15), "out/test15 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test15", read("out", "test15", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test15/plan-b/boot-planB-uart%d.img\n" % n, sums)

    def test_dtb_same_as_test14(self):
        for n in range(4):
            name = "rk3188-kiui-box-uart%d.dtb" % n
            with open(os.path.join(ROOT, "out", "test14", "dtb", name), "rb") as f:
                a = f.read()
            with open(os.path.join(T15, "dtb", name), "rb") as f:
                b = f.read()
            self.assertEqual(a, b, name)


if __name__ == "__main__":
    unittest.main()
