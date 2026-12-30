#!/usr/bin/env python3
"""Test 10: soft reboot with the vendor LOADER's own reset routine
(RK3188Loader(L)_V1.28 FlashBoot offset 0x3dc), run from SRAM: DDR_PCTL
SCTL = 3 (self-refresh), delay, CRU_MODE_CON = 0x33330000, delay,
GRF_SOC_CON0 = 0x10000000, GLB_SRST_SND = 0xeca8. Patch 0016, restart_mode 4
(default). Test 9 (vendor-kernel sequence, DDR active) ended in 25 ROM frames
and a hang; the loader's routine is logged coming back by itself
(data/serial-test2-planB-uart2.log). Laptop only."""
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
from test_test9 import added, patch, read  # noqa: E402

T10 = os.path.join(ROOT, "out", "test10")
CFG9 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test9")
CFG10 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test10")
VMLINUX = os.path.join(ROOT, "build", "kernel-obj", "vmlinux")
CLK = os.path.join(ROOT, "src", "linux-6.18.66", "drivers", "clk", "rockchip", "clk-rk3188.c")


# The SRAM reset routine as (mnemonic, operands) pairs, from the patch or source text.
def routine(text):
    m = re.search(r'"rk3188_sram_reset:\\n"\n(.*?)"\t\.global\trk3188_sram_reset_end', text, re.S)
    assert m, "routine not found"
    return re.findall(r'"(?:\d:)?\t(\w+)\t?([^"\\]*)', m.group(1))


def later_removed(n):
    """lines that patches after 00nn replace (they are no longer in src/)"""
    out = set()
    for name in sorted(os.listdir(os.path.join(ROOT, "kernel", "patches"))):
        if int(name[:4]) > n:
            out |= {l[1:] for l in read("kernel", "patches", name).splitlines()
                    if l.startswith("-") and not l.startswith("---")}
    return out


# Kernel patch 0016: reboot with the vendor loader's own reset routine.
class TestPatch0016(unittest.TestCase):
    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        # 0001-0016 as in test 10 (test_test11.py pins the current stack)
        self.assertEqual([n[:4] for n in names][:16], ["%04d" % i for i in range(1, 17)])

    def test_only_the_rk3188_clock_driver(self):
        p = patch("0016-")
        self.assertEqual(re.findall(r"^\+\+\+ b/(\S+)", p, re.M), ["drivers/clk/rockchip/clk-rk3188.c"])

    def test_default_mode_4(self):
        a = added(patch("0016-"))
        self.assertIn("static int restart_mode = 4;", a)
        self.assertIn("if (mode == 4) {\n\t\trk3188_loader_reset();", a)

    def test_loader_order(self):
        # the loader's order: SCTL=3, delay, MODE_CON=0x33330000, delay, remap clear, SND
        ins = routine(added(patch("0016-")))
        stores = [(op, arg.strip()) for op, arg in ins if op == "str"]
        self.assertEqual(stores, [("str", "r1, [r4]"), ("str", "r1, [r6]"), ("str", "r2, [r6]"),
                                  ("str", "r1, [r8, #0x40]"), ("str", "r1, [r9]"),
                                  ("str", "r1, [r8, #0x104]")])
        ops = [op for op, _ in ins]
        self.assertEqual(ops.count("mov") >= 4, True)
        text = added(patch("0016-"))
        self.assertIn('"\tmov\tr1, #3\\n"\n"\tstr\tr1, [r4]\\n"', text)
        self.assertIn('"\tmovt\tr1, #0x3333\\n"', text)
        self.assertIn('"\tmov\tr1, #0x10000000\\n"', text)
        self.assertIn('"\tmovw\tr1, #0xeca8\\n"', text)
        self.assertEqual(text.count('"\tmov\tr1, #4096\\n"'), 2)

    def test_position_independent_no_ddr_after_sctl(self):
        ins = routine(added(patch("0016-")))
        ops = [op for op, _ in ins]
        first_store = ops.index("str")
        after_sctl = ins[first_store:]
        # no pc-relative literal loads, no calls, no stack use after SCTL except the dry-run pop
        for op, arg in after_sctl:
            self.assertNotIn("pc", arg.replace("{r4-r10, pc}", ""), (op, arg))
            self.assertNotIn(op, ("bl", "blx", "push", "ldm", "stm"))
        self.assertIn(("popne", "{r4-r10, pc}"), [(o, a.strip()) for o, a in ins])
        self.assertIn('"\t.balign\t8\\n"', added(patch("0016-")))

    def test_sram_area_clear_of_blob_and_trampoline(self):
        a = added(patch("0016-"))
        self.assertIn("#define RK3188_SRAM_RST\t\t0x10086000", a)
        # the DDR blob is 0x2a00 bytes at 0x10080800 -> ends 0x10083200; SRAM ends 0x10088000
        self.assertLess(0x10080800 + 0x2a00, 0x10086000)
        self.assertLessEqual(0x10086000 + 0x1000, 0x10088000)
        self.assertIn("__arm_ioremap_exec(RK3188_SRAM_RST, 0x1000, false)", a)
        self.assertIn("fn = fncpy(kiui_sram_exec, &rk3188_sram_reset, len);", a)

    def test_logging(self):
        a = added(patch("0016-"))
        for tag in ("G0 ", "G1 ", "G2 ", "G3 ", "G4 "):
            self.assertIn('"' + tag, a)
        self.assertIn("DDR_PCTL STAT %08x (3 = access, 5 = low power)", a)
        self.assertIn('"\tmov\tr1, #0x53\\n"', a)  # 'S' marker

    @unittest.skipUnless(os.path.exists(CLK), "patched source not present")
    def test_test9_modes_kept(self):
        with open(CLK) as f:
            src = f.read()
        self.assertIn("rst_val = 0xeca8;", src)
        self.assertIn("rst_val = 0xfdb9;", src)
        self.assertIn("rk3188_reset_tail(rk3188_cru_base + RK2928_MODE_CON", src)

    @unittest.skipUnless(os.path.exists(CLK), "patched source not present")
    def test_source_matches_patch(self):
        with open(CLK) as f:
            src = f.read()
        gone = later_removed(16)
        for line in added(patch("0016-")).splitlines():
            if line.strip() and line not in gone:
                self.assertIn(line, src)


# The committed test-10 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG10), "test-10 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_test4_checklist_still_holds(self):
        c = config(CFG10)
        want = dict(WANT, CONFIG_LOCALVERSION='"-kiui-test10"')
        for sym, v in want.items():
            with self.subTest(sym=sym):
                self.assertEqual(c.get(sym), v)

    def test_only_the_release_changed(self):
        a, b = config(CFG9), config(CFG10)
        diff = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        self.assertEqual(diff, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 10.
class TestVersions(unittest.TestCase):
    def test_os_release(self):
        o = read("initramfs", "os-release")
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 10)
        # the os-release wording changes with every build after test 10

    def test_fragment(self):
        f = read("kernel", "rk3188-kiui.config")
        self.assertGreaterEqual(int(re.search(r'CONFIG_LOCALVERSION="-kiui-test(\d+)"', f).group(1)), 10)


# Strings that must be in the built vmlinux (skipped without a build of this release).
@unittest.skipUnless(os.path.exists(VMLINUX), "kernel not built")
class TestVmlinux(unittest.TestCase):
    def test_strings(self):
        with open(VMLINUX, "rb") as f:
            data = f.read()
        if b"kiui-test10" not in data:
            self.skipTest("build/kernel-obj holds another release")
        for s in (b"rk3188_sram_reset", b"G3 next, from SRAM", b"test-10: restart_mode %d",
                  b"G1 mode 4 = vendor loader reset routine"):
            self.assertTrue(s in data, s)


# The built out/test10 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T10), "out/test10 not built yet")
class TestTest10Images(unittest.TestCase):
    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T10, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)
                _, img = rkimg.parse_android(data)
                with open(os.path.join(T10, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    self.assertTrue(img["kernel"].endswith(f.read()))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_release_string(self):
        self.assertIn("6.18.66-kiui-test10", read("out", "test10", "VERSION.txt"))

    def test_dtbs_same_as_test9(self):
        for n in range(4):
            with self.subTest(uart=n):
                with open(os.path.join(ROOT, "out", "test9", "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    a = f.read()
                with open(os.path.join(T10, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    b = f.read()
                self.assertEqual(a, b)

    def test_test9_images_untouched_in_sums(self):
        sums = read("out", "SHA256SUMS")
        self.assertIn("14af83b8514ac3b852110651b287ebdc04eb019a5c584ca86b2d9578afe20cdf  "
                      "test9/plan-b/boot-planB-uart2.img\n", sums)
        self.assertEqual(len(glob.glob(os.path.join(T10, "plan-b", "*.img"))), 4)
        for n in range(4):
            self.assertIn("  test10/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
