#!/usr/bin/env python3
"""Test 11: before a reboot, de-initialise the eMMC as the vendor loader does
before its own reset (FlashBoot 0xe148): CMD0 0xF0F0F0F0 (GO_PRE_IDLE),
controller to 1-bit / 512-byte blocks / interrupts masked, PWREN + RST_n low
5 ms. Patch 0017, switch restart_emmc_reset (default 1). Laptop only."""
import glob
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import rkimg  # noqa: E402
from test_test4 import config  # noqa: E402
from test_test9 import added, patch, read  # noqa: E402

T11 = os.path.join(ROOT, "out", "test11")
CFG10 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test10")
CFG11 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test11")
VMLINUX = os.path.join(ROOT, "build", "kernel-obj", "vmlinux")


# Kernel patch 0017: de-initialise the eMMC before a reboot.
class TestPatch0017(unittest.TestCase):
    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:17], ["%04d" % i for i in range(1, 18)])

    def test_only_the_rk3188_clock_driver(self):
        self.assertEqual(re.findall(r"^\+\+\+ b/(\S+)", patch("0017-"), re.M),
                         ["drivers/clk/rockchip/clk-rk3188.c"])

    def test_loader_sequence(self):
        a = added(patch("0017-"))
        self.assertIn("static int restart_emmc_reset = 1;", a)
        self.assertIn("#define RK3188_EMMC_BASE\t0x1021c000", a)
        i_cmd0 = a.index("0xf0f0f0f0);")
        i_ctype = a.index("writel(0, kiui_emmc + 0x18);")
        i_low = a.index("writel(0, kiui_emmc + 0x78);")
        i_high = a.index("writel(1, kiui_emmc + 0x78);")
        self.assertLess(i_cmd0, i_ctype)
        self.assertLess(i_ctype, i_low)
        self.assertLess(i_low, i_high)
        self.assertIn("mdelay(5);", a)
        self.assertIn("DWMMC_CMD_INIT | DWMMC_CMD_PRV_DAT_WAIT | 0 /* CMD0 */", a)
        # runs in restart-prepare, before the CPUs are offlined
        self.assertIn('kiui_log_state("P0 restart-prepare");\n\trk3188_emmc_deinit();', patch("0017-").replace("\n+", "\n"))

    def test_logging(self):
        a = added(patch("0017-"))
        for tag in ("M0 ", "M1 ", "M2 ", "M3 ", "M4 ", "M5 "):
            self.assertIn('"' + tag, a)


# The committed test-11 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG11), "test-11 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_the_release_changed(self):
        a, b = config(CFG10), config(CFG11)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 11.
class TestVersions(unittest.TestCase):
    def test_os_release(self):
        o = read("initramfs", "os-release")
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 11)
        # test 18 adds "PWREN on, " (patch 0024) in front of the CMD0
        # test 18 adds "PWREN on, ", test 20 "controller interrupts off, " in front of the CMD0
        self.assertRegex(o, r"eMMC de-init \((PWREN on, )?(controller interrupts off, )?CMD0 pre-idle, 1-bit, RST_n/PWREN pulse\)")

    def test_fragment(self):
        f = read("kernel", "rk3188-kiui.config")
        self.assertGreaterEqual(int(re.search(r'CONFIG_LOCALVERSION="-kiui-test(\d+)"', f).group(1)), 11)


# Strings that must be in the built vmlinux (skipped without a build of this release).
@unittest.skipUnless(os.path.exists(VMLINUX), "kernel not built")
class TestVmlinux(unittest.TestCase):
    def test_strings(self):
        with open(VMLINUX, "rb") as f:
            data = f.read()
        if b"kiui-test11" not in data:
            self.skipTest("build/kernel-obj holds another release")
        for s in (b"M2 CMD0 arg f0f0f0f0 (GO_PRE_IDLE)", b"test-11: eMMC de-init before reboot", b"restart_emmc_reset"):
            self.assertTrue(s in data, s)


# The built out/test11 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T11), "out/test11 not built yet")
class TestTest11Images(unittest.TestCase):
    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T11, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)
                _, img = rkimg.parse_android(data)
                with open(os.path.join(T11, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    self.assertTrue(img["kernel"].endswith(f.read()))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_release_and_sums(self):
        self.assertIn("6.18.66-kiui-test11", read("out", "test11", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        self.assertIn("bb5bcbb3640794169cad79d4d7bc63015a902fd88cdd111585f36b278eecd4ad  "
                      "test10/plan-b/boot-planB-uart2.img\n", sums)
        self.assertEqual(len(glob.glob(os.path.join(T11, "plan-b", "*.img"))), 4)


if __name__ == "__main__":
    unittest.main()
