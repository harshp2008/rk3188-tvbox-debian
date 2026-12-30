#!/usr/bin/env python3
"""Test 9: soft reboot. Vendor 3.0.36 kernel_restart() powers CPUs 1-3 off at
the PMU (disable_nonboot_cpus -> platform_cpu_kill -> pmu_set_power_domain)
before rk30_arch_reset(); mainline ARM only parks them (smp_send_stop), still
powered, with its SMP trampoline into the old kernel left at the start of the
internal SRAM. Patch 0015 (clk-rk3188 restart path): offline CPUs 1-3 from a
restart-prepare handler, the vendor register sequence without the FST
fallback, written from one I-cache line, and a "kiui-rst:" line on the console
UART around every write. Config: CPU hotplug on. Laptop only."""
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
from test_test4 import WANT, config  # noqa: E402

T9 = os.path.join(ROOT, "out", "test9")
CFG8 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test8")
CFG9 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test9")
VMLINUX = os.path.join(ROOT, "build", "kernel-obj", "vmlinux")
CLK = os.path.join(ROOT, "src", "linux-6.18.66", "drivers", "clk", "rockchip", "clk-rk3188.c")


# Text of a repo file, given as path parts.
def read(*p):
    with open(os.path.join(ROOT, *p)) as f:
        return f.read()


# Text of the one kernel patch whose file name starts with prefix.
def patch(prefix):
    names = [n for n in os.listdir(os.path.join(ROOT, "kernel", "patches")) if n.startswith(prefix)]
    assert len(names) == 1, names
    return read("kernel", "patches", names[0])


# The lines a patch adds, without the leading '+'.
def added(p):
    return "\n".join(l[1:] for l in p.splitlines() if l.startswith("+") and not l.startswith("+++"))


# The patched side of a patch's hunks: context and added lines.
def after(p):
    # the patched side of the hunks: context and added lines
    return "\n".join(l[1:] for l in p.splitlines()
                     if (l.startswith("+") and not l.startswith("+++")) or l.startswith(" "))


# The lines a patch removes, without the leading '-'.
def removed(p):
    return "\n".join(l[1:] for l in p.splitlines() if l.startswith("-") and not l.startswith("---"))


def later_removed(n):
    """lines that patches after 00nn replace (they are no longer in src/)"""
    out = set()
    for name in sorted(os.listdir(os.path.join(ROOT, "kernel", "patches"))):
        if int(name[:4]) > n:
            out |= {l[1:] for l in read("kernel", "patches", name).splitlines()
                    if l.startswith("-") and not l.startswith("---")}
    return out


# Kernel patch 0015: CPUs off and the vendor register sequence at reboot.
class TestPatch0015(unittest.TestCase):
    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        # 0001-0015 as in test 9 (test_test10.py pins the current stack)
        self.assertEqual([n[:4] for n in names][:15], ["%04d" % i for i in range(1, 16)])

    def test_only_the_rk3188_clock_driver(self):
        p = patch("0015-")
        self.assertEqual(re.findall(r"^\+\+\+ b/(\S+)", p, re.M), ["drivers/clk/rockchip/clk-rk3188.c"])

    def test_cpus_powered_off_before_reset(self):
        a = added(patch("0015-"))
        self.assertIn("static int restart_cpus_off = 1;", a)
        self.assertIn("ret = remove_cpu(cpu);", a)
        self.assertIn("for (cpu = 1; cpu < nr_cpu_ids; cpu++)", a)
        self.assertIn("register_sys_off_handler(SYS_OFF_MODE_RESTART_PREPARE", a)
        self.assertIn("#define RK3188_PMU_PWRDN_CON\t0x08", a)

    def test_vendor_register_sequence(self):
        a = after(patch("0015-"))
        # rk30_arch_reset: PMU_SYS_REG1 = 6, remap clear, A/C/G PLLs slow, SND 0xeca8
        self.assertIn("writel_relaxed(6, rk3188_pmu_base + RK3188_PMU_SYS_REG1);", a)
        self.assertIn("writel_relaxed(BIT(12 + 16), rk3188_grf_base + RK3188_GRF_SOC_CON0);", a)
        self.assertIn("slow ? 0x33030000 : 0", a)
        self.assertIn("rst_val = 0xeca8;", a)
        self.assertIn("rst_val = 0xfdb9;", a)
        # the old SND + udelay(10) + fall-through-to-FST path is gone
        self.assertIn("udelay(10);", removed(patch("0015-")))
        self.assertNotIn("udelay(10)", added(patch("0015-")))
        # the callback never returns
        self.assertIn("Halted (vendor: 'Reboot failed -- System halted').\",", a)

    def test_tail_is_one_cache_line(self):
        a = added(patch("0015-"))
        m = re.search(r'"rk3188_reset_tail:\\n"\n(.*?)"\t\.size', a, re.S)
        self.assertIsNotNone(m)
        ins = re.findall(r'"(?:1:)?\t(\w+)\t', m.group(1))
        self.assertEqual(ins, ["str", "dsb", "str", "dsb", "mov", "subs", "bne", "bx"])
        self.assertIn('"\t.balign\t32\\n"', a)
        # warmed by a dry run on a dummy buffer before the real call
        self.assertLess(a.index("rk3188_reset_tail((void __iomem *)&dummy[0]"),
                        a.index("rk3188_reset_tail(rk3188_cru_base + RK2928_MODE_CON"))

    def test_logging_around_every_write(self):
        a = added(patch("0015-"))
        for tag in ("P0 ", "P1 ", "P2 ", "P3 ", "A0 ", "A1 ", "B1 ", "B2 ", "C1 ", "C2 ", "D1 ", "D2 ",
                    "E1 ", "F1 "):
            self.assertIn('"' + tag, a.replace('kiui_log_state("', '"'), tag)
        self.assertIn("printk_deferred(KERN_EMERG \"kiui-rst: %s\\n\", buf);", a)
        # console UART to xin24m (vendor's uart2 parent) before the PLLs go slow
        self.assertIn("writel_relaxed(0x03000200, rk3188_cru_base + RK2928_CLKSEL_CON(13 + kiui_uart_nr));", a)
        self.assertIn("writel_relaxed(13, kiui_uart + 0x00);", a)

    @unittest.skipUnless(os.path.exists(CLK), "patched source not present")
    def test_source_matches_patch(self):
        with open(CLK) as f:
            src = f.read()
        gone = later_removed(15)
        for line in added(patch("0015-")).splitlines():
            if line.strip() and line not in gone:
                self.assertIn(line, src)


# The committed test-9 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG9), "test-9 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_test4_checklist_still_holds(self):
        c = config(CFG9)
        want = dict(WANT, CONFIG_LOCALVERSION='"-kiui-test9"')
        for sym, v in want.items():
            with self.subTest(sym=sym):
                self.assertEqual(c.get(sym), v)

    def test_only_release_and_cpu_hotplug_changed(self):
        a, b = config(CFG8), config(CFG9)
        diff = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        self.assertIn("CONFIG_LOCALVERSION", diff)
        self.assertIn("CONFIG_HOTPLUG_CPU", diff)
        self.assertEqual(b.get("CONFIG_HOTPLUG_CPU"), "y")
        # anything else that changed must be selected by CPU hotplug
        self.assertLessEqual(diff - {"CONFIG_LOCALVERSION", "CONFIG_HOTPLUG_CPU"},
                             {"CONFIG_GENERIC_IRQ_MIGRATION", "CONFIG_HOTPLUG_CORE_SYNC",
                              "CONFIG_HOTPLUG_CORE_SYNC_DEAD"})


# The version strings (os-release, config fragment, QEMU tag) name test 9.
class TestVersions(unittest.TestCase):
    def test_os_release(self):
        o = read("initramfs", "os-release")
        # test 9 or later (test_test10.py pins the current one)
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 9)
        # the os-release wording changes with every build after test 9

    def test_fragment(self):
        f = read("kernel", "rk3188-kiui.config")
        self.assertGreaterEqual(int(re.search(r'CONFIG_LOCALVERSION="-kiui-test(\d+)"', f).group(1)), 9)
        # test 9-11 had CPU hotplug on; test 12 turns it off again (not needed)


# Strings that must be in the built vmlinux (skipped without a build of this release).
@unittest.skipUnless(os.path.exists(VMLINUX), "kernel not built")
class TestVmlinux(unittest.TestCase):
    def test_strings(self):
        with open(VMLINUX, "rb") as f:
            data = f.read()
        if b"kiui-test9" not in data:
            self.skipTest("build/kernel-obj holds another release")
        for s in (b"restart_cpus_off", b"restart_mode", b"kiui-rst: %s", b"test-9 restart path ready",
                  b"disable_nonboot_cpus -> platform_cpu_kill", b"rk3188_reset_tail"):
            self.assertIn(s, data, s)


# The built out/test9 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T9), "out/test9 not built yet")
class TestTest9Images(unittest.TestCase):
    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T9, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)
                _, img = rkimg.parse_android(data)
                with open(os.path.join(T9, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    self.assertTrue(img["kernel"].endswith(f.read()))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_release_string(self):
        self.assertIn("6.18.66-kiui-test9", read("out", "test9", "VERSION.txt"))

    def test_dtbs_same_as_test8(self):
        # test 9 changes the kernel only
        for n in range(4):
            with self.subTest(uart=n):
                a = open(os.path.join(ROOT, "out", "test8", "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb").read()
                b = open(os.path.join(T9, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb").read()
                self.assertEqual(a, b)

    def test_test8_images_untouched_in_sums(self):
        sums = read("out", "SHA256SUMS")
        self.assertEqual(len(glob.glob(os.path.join(T9, "plan-b", "*.img"))), 4)
        for n in range(4):
            self.assertIn("  test8/plan-b/boot-planB-uart%d.img\n" % n, sums)
            self.assertIn("  test9/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
