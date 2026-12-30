#!/usr/bin/env python3
"""Test 12: clean-up after the reboot fix. Patch 0018 makes the reduced recipe
the default (2026-12-03 reduction runs): restart_mode 0 (mainline FST),
restart_cpus_off 0, eMMC de-init (patch 0017) on. CPU hotplug off again: the
config equals test 8's apart from the name. Laptop only."""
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

T12 = os.path.join(ROOT, "out", "test12")
CFG8 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test8")
CFG12 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test12")


# Kernel patch 0018: the reduced reboot recipe becomes the default.
class TestPatch0018(unittest.TestCase):
    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:18], ["%04d" % i for i in range(1, 19)])

    def test_defaults(self):
        p = patch("0018-")
        a = added(p)
        self.assertIn("static int restart_mode;", a)
        self.assertIn("static int restart_cpus_off;", a)
        self.assertIn("-static int restart_mode = 4;", p)
        self.assertIn("-static int restart_cpus_off = 1;", p)
        # eMMC de-init stays on, untouched
        self.assertNotIn("-static int restart_emmc_reset", p)
        self.assertEqual(re.findall(r"^\+\+\+ b/(\S+)", p, re.M), ["drivers/clk/rockchip/clk-rk3188.c"])


# The committed test-12 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG12), "test-12 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_same_as_test8_apart_from_name(self):
        a, b = config(CFG8), config(CFG12)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 12.
class TestVersions(unittest.TestCase):
    def test_os_release_and_fragment(self):
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', read("initramfs", "os-release")).group(1)), 12)
        f = read("kernel", "rk3188-kiui.config")
        self.assertNotIn("HOTPLUG_CPU", f)


# The built out/test12 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T12), "out/test12 not built yet")
class TestImages(unittest.TestCase):
    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T12, "plan-b", "boot-planB-uart%d.img" % n)
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                with open(p, "rb") as f:
                    _, img = rkimg.parse_android(f.read())
                with open(os.path.join(T12, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    self.assertTrue(img["kernel"].endswith(f.read()))
        self.assertIn("6.18.66-kiui-test12", read("out", "test12", "VERSION.txt"))
        self.assertIn("  test12/plan-b/boot-planB-uart2.img\n", read("out", "SHA256SUMS"))


if __name__ == "__main__":
    unittest.main()
