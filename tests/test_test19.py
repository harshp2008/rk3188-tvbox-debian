#!/usr/bin/env python3
"""Test 19 (diagnostic): patch 0026 logs more eMMC controller state at
reboot (M0x), counts the dw_mmc interrupt across the pre-idle CMD0 (M2x),
and offers variants before the CMD0 (clk_rk3188.restart_emmc_variant)."""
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

CFG18 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test18")
CFG19 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test19")
T19 = os.path.join(ROOT, "out", "test19")
SRC = os.path.join(ROOT, "src", "linux-6.18.66", "drivers", "clk", "rockchip", "clk-rk3188.c")


# Text of the one kernel patch whose file name starts with prefix.
def patch(prefix):
    d = os.path.join(ROOT, "kernel", "patches")
    n = [x for x in os.listdir(d) if x.startswith(prefix)]
    assert len(n) == 1, n
    return open(os.path.join(d, n[0])).read()


# The lines a patch adds, without the leading '+'.
def added(p):
    return "\n".join(l[1:] for l in p.splitlines() if l.startswith("+") and not l.startswith("+++"))


# Kernel patch 0026: diagnostic logging and CMD0 variants at reboot.
class TestPatch(unittest.TestCase):
    def setUp(self):
        self.p = patch("0026-")
        self.a = added(self.p)

    def test_order(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:26], ["%04d" % i for i in range(1, 27)])

    def test_only_the_reboot_file(self):
        self.assertEqual(re.findall(r"^\+\+\+ b/(\S+)", self.p, re.M), ["drivers/clk/rockchip/clk-rk3188.c"])
        # nothing removed: diagnostics only add
        self.assertEqual([l for l in self.p.splitlines() if l.startswith("-") and not l.startswith("---")], [])

    def test_switch_default_is_test18_behaviour(self):
        self.assertIn("static int restart_emmc_variant;", self.a)
        self.assertIn("module_param(restart_emmc_variant, int, 0644);", self.a)

    def test_variants(self):
        a = self.a
        self.assertIn("writel(readl(kiui_emmc + 0x00) | 0x7, kiui_emmc + 0x00);", a)      # 1 reset
        self.assertIn("writel(0, kiui_emmc + 0x24);", a)                                   # 2 INTMASK
        self.assertIn("writel(readl(kiui_emmc + 0x00) & ~BIT(4), kiui_emmc + 0x00);", a)   # 2 int_enable
        self.assertEqual(a.count("kiui_emmc_cmd(DWMMC_CMD_UPD_CLK | DWMMC_CMD_PRV_DAT_WAIT, 0);"), 2)  # 3
        self.assertIn("if (v == 1 || v == 4)", a)
        self.assertIn("if (v == 3 || v == 4)", a)
        self.assertIn("if (v == 2 || v == 4)", a)

    def test_logs(self):
        for s in ('"M0x CLKDIV', '"M0x dw_mmc device', '"M2x variant', '"M1v reset', '"M1v clock', '"M1v interrupts off'):
            self.assertIn(s, self.a)
        self.assertIn("kstat_irqs_usr(kiui_emmc_irq)", self.a)

    def test_order_in_deinit(self):
        if not os.path.exists(SRC) or "restart_emmc_variant" not in open(SRC).read():
            self.skipTest("patched tree not present")
        f = open(SRC).read()
        body = f[f.index("static void rk3188_emmc_deinit(void)"):]
        i = [body.index(s) for s in ("kiui_emmc_state();", "M1p PWREN", "card clock must run",
                                     "kiui_emmc_variant_prep(", "irq0 = kiui_emmc_irqcount();",
                                     "0xf0f0f0f0", "irq1 = kiui_emmc_irqcount();", "M3 CTYPE")]
        self.assertEqual(i, sorted(i))

    def test_guards_unchanged(self):
        if not have_rev("715767e"):
            self.skipTest("commit 715767e not in this clone (published history has other ids)")
        for n in ("0020-", "0023-", "0025-"):
            name = [x for x in os.listdir(os.path.join(ROOT, "kernel", "patches")) if x.startswith(n)][0]
            r = subprocess.run(["git", "-C", ROOT, "diff", "--quiet", "715767e", "--", "kernel/patches/" + name])
            self.assertEqual(r.returncode, 0, n)


# The committed test-19 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG19), "test-19 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_the_release_changed(self):
        a, b = config(CFG18), config(CFG19)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 19.
class TestVersions(unittest.TestCase):
    def test_names(self):
        o = read("initramfs", "os-release")
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 19)


# The built out/test19 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T19), "out/test19 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test19", read("out", "test19", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test19/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
