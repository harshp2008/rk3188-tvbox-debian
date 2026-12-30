#!/usr/bin/env python3
"""Test 20: patch 0027 makes "controller interrupts off before the reboot
CMD0" (test-19 variant 2) the default and refuses the controller-reset
variants (1, 4) that made a test-19 reboot fail."""
import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from repo_helpers import have_rev  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test4 import config  # noqa: E402
from test_test9 import read  # noqa: E402

CFG19 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test19")
CFG20 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test20")
T20 = os.path.join(ROOT, "out", "test20")
SRC = os.path.join(ROOT, "src", "linux-6.18.66", "drivers", "clk", "rockchip", "clk-rk3188.c")


# Text of the one kernel patch whose file name starts with prefix.
def patch(prefix):
    d = os.path.join(ROOT, "kernel", "patches")
    n = [x for x in os.listdir(d) if x.startswith(prefix)]
    assert len(n) == 1, n
    return open(os.path.join(d, n[0])).read()


# The lines of a patch with the given sign, without it.
def lines(p, sign):
    return [l[1:] for l in p.splitlines() if l.startswith(sign) and not l.startswith(sign * 3)]


# Kernel patch 0027: interrupts off before the reboot CMD0, by default.
class TestPatch(unittest.TestCase):
    def setUp(self):
        self.p = patch("0027-")
        self.add = "\n".join(lines(self.p, "+"))
        self.rem = "\n".join(lines(self.p, "-"))

    def test_order(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:27], ["%04d" % i for i in range(1, 28)])

    def test_only_the_reboot_file(self):
        self.assertEqual(re.findall(r"^\+\+\+ b/(\S+)", self.p, re.M), ["drivers/clk/rockchip/clk-rk3188.c"])

    def test_default_is_interrupts_off(self):
        self.assertIn("static int restart_emmc_variant = 2;", self.add)
        self.assertIn("static int restart_emmc_variant;", self.rem)

    def test_controller_reset_removed_and_refused(self):
        self.assertIn("| 0x7, kiui_emmc + 0x00);", self.rem)
        self.assertNotIn("0x7, kiui_emmc", self.add)
        self.assertIn("if (v != 0 && v != 2 && v != 3) {", self.add)
        self.assertIn("v = 2;", self.add)

    def test_patched_tree(self):
        if not os.path.exists(SRC) or "restart_emmc_variant = 2" not in open(SRC).read():
            self.skipTest("patched tree not present")
        f = open(SRC).read()
        body = f[f.index("static void kiui_emmc_variant_prep(int v)"):f.index("static void rk3188_emmc_deinit(void)")]
        self.assertNotIn("| 0x7", body)
        self.assertNotIn("v == 1", body)
        self.assertNotIn("v == 4", body)
        self.assertIn("if (v == 2) {", body)
        self.assertIn("writel(0, kiui_emmc + 0x24);", body)
        # refusal comes first, so a refused value still turns the interrupts off
        self.assertLess(body.index("v = 2;"), body.index("if (v == 2) {"))

    def test_guards_unchanged(self):
        if not have_rev("715767e"):
            self.skipTest("commit 715767e not in this clone (published history has other ids)")
        for n in ("0020-", "0023-", "0025-"):
            name = [x for x in os.listdir(os.path.join(ROOT, "kernel", "patches")) if x.startswith(n)][0]
            r = subprocess.run(["git", "-C", ROOT, "diff", "--quiet", "715767e", "--", "kernel/patches/" + name])
            self.assertEqual(r.returncode, 0, n)


# The committed test-20 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG20), "test-20 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_the_release_changed(self):
        a, b = config(CFG19), config(CFG20)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 20.
class TestVersions(unittest.TestCase):
    def test_names(self):
        o = read("initramfs", "os-release")
        # test 21 renames the build (config change only, patches as test 20)
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 20)
        self.assertRegex(read("kernel", "rk3188-kiui.config"), r'CONFIG_LOCALVERSION="-kiui-test(2\d)"')


# The built out/test20 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T20), "out/test20 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test20", read("out", "test20", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test20/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
