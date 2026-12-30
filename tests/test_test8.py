#!/usr/bin/env python3
"""Test 8: the post-MAC loss of the box's large Ethernet frames (~9 %) seen on
test 7. Cause found live on 2026-12-02: the RTL8201F's RMII TX sampling
offset (page 7 reg 16 bits 11:8, eFuse default 0xf). Patch 0014 (realtek PHY
driver: config_init writes the offset from the DT property
kiui,rmii-tx-offset) and the DT value 5; the out/test8 plan-B images; the
live tools. Laptop only."""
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

T8 = os.path.join(ROOT, "out", "test8")
CFG7 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test7")
CFG8 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test8")
VMLINUX = os.path.join(ROOT, "build", "kernel-obj", "vmlinux")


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


# Kernel patch 0014: the PHY's RMII TX sampling offset from the device tree.
class TestPatch0014(unittest.TestCase):
    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        # 0001-0014 as in test 8 (test_test9.py pins the current stack)
        self.assertEqual([n[:4] for n in names][:14], ["%04d" % i for i in range(1, 15)])

    def test_only_the_realtek_driver(self):
        p = patch("0014-")
        files = re.findall(r"^\+\+\+ b/(\S+)", p, re.M)
        self.assertEqual(files, ["drivers/net/phy/realtek/realtek_main.c"])

    def test_rmsr_fields(self):
        a = added(patch("0014-"))
        self.assertIn("#define RTL8201F_RMSR_PAGE\t\t0x7", a)
        self.assertIn("#define RTL8201F_RMSR\t\t\t0x10", a)
        self.assertIn("GENMASK(11, 8)", a)
        self.assertIn("GENMASK(7, 4)", a)
        self.assertIn("#include <linux/bitfield.h>", a)

    def test_dt_property_and_range(self):
        a = added(patch("0014-"))
        self.assertIn('"kiui,rmii-tx-offset"', a)
        self.assertIn('"kiui,rmii-rx-offset"', a)
        self.assertEqual(a.count("if (v > 15)"), 2)
        # no property -> the PHY is left alone
        self.assertIn("if (!mask)\n\t\treturn 0;", a)
        # only the offset bits change (clock direction, RMII mode, CRS_DV stay)
        self.assertIn("phy_modify_paged(phydev, RTL8201F_RMSR_PAGE, RTL8201F_RMSR,\n\t\t\t       mask, set)", a)

    def test_hooked_into_rtl8201f_only(self):
        p = patch("0014-")
        self.assertIn('.name\t\t= "RTL8201F Fast Ethernet",\n+\t\t.config_init\t= rtl8201f_config_init,', p)
        self.assertEqual(added(p).count("rtl8201f_config_init"), 2)

    def test_applies_to_pristine_source_order(self):
        # the patched tree builds; the patch's context is the 6.18.66 driver
        p = patch("0014-")
        self.assertIn("@@ -324,6 +325,65 @@", p)


# The rmii-tx-offset property, in source and built DTB.
class TestDeviceTree(unittest.TestCase):
    def test_phy_property(self):
        d = read("kernel", "dts", "rk3188-kiui-box.dtsi")
        m = re.search(r"phy0: ethernet-phy@0 \{(.*?)\n\t\t\};", d, re.S)
        self.assertIsNotNone(m)
        self.assertIn("kiui,rmii-tx-offset = <5>;", m.group(1))
        self.assertNotIn("kiui,rmii-rx-offset", m.group(1))
        self.assertIn("TEST 8", d.splitlines()[2])

    def test_dtb_has_property(self):
        dtc = os.path.join(ROOT, "build", "kernel-obj", "scripts", "dtc", "dtc")
        dtb = os.path.join(T8, "dtb", "rk3188-kiui-box-uart2.dtb")
        if not (os.path.exists(dtc) and os.path.exists(dtb)):
            self.skipTest("dtc or out/test8 dtb missing")
        r = subprocess.run([dtc, "-I", "dtb", "-O", "dts", dtb], capture_output=True, text=True)
        self.assertRegex(r.stdout, r"ethernet-phy@0 \{\s*reg = <0x00>;\s*kiui,rmii-tx-offset = <0x05>;")


# The committed test-8 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG8), "test-8 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_test4_checklist_still_holds(self):
        c = config(CFG8)
        want = dict(WANT, CONFIG_LOCALVERSION='"-kiui-test8"')
        for sym, v in want.items():
            with self.subTest(sym=sym):
                self.assertEqual(c.get(sym), v)

    def test_only_the_release_changed(self):
        a, b = config(CFG7), config(CFG8)
        diff = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        self.assertEqual(diff, {"CONFIG_LOCALVERSION"})
        self.assertEqual(b.get("CONFIG_REALTEK_PHY"), "y")


# The version strings (os-release, config fragment, QEMU tag) name test 8.
class TestVersions(unittest.TestCase):
    def test_os_release(self):
        # test 8 or a later build (test_test9.py pins the current one)
        o = read("initramfs", "os-release")
        m = re.search(r'VERSION="test(\d+)', o)
        self.assertGreaterEqual(int(m.group(1)), 8)
        self.assertIn("RTL8201F RMII TX offset 5", o)

    def test_qemu_tag(self):
        self.assertIn('TAG = "kiui-test8"', read("tools", "qemu-smoke.py"))
        self.assertIn('CONFIG_LOCALVERSION="-kiui-test8-qemu"', read("kernel", "qemu-virt.config"))
        m = re.search(r'CONFIG_LOCALVERSION="-kiui-test(\d+)"', read("kernel", "rk3188-kiui.config"))
        self.assertGreaterEqual(int(m.group(1)), 8)


# Strings that must be in the built vmlinux (skipped without a build of this release).
@unittest.skipUnless(os.path.exists(VMLINUX), "kernel not built")
class TestVmlinux(unittest.TestCase):
    def test_strings(self):
        with open(VMLINUX, "rb") as f:
            data = f.read()
        if b"kiui-test8" not in data:
            self.skipTest("build/kernel-obj holds another release")
        for s in (b"kiui,rmii-tx-offset", b"kiui,rmii-rx-offset", b"RMSR %04x -> %04x",
                  b"vendor-qos", b"tx-retry"):
            self.assertIn(s, data, s)


# The built out/test8 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T8), "out/test8 not built yet")
class TestTest8Images(unittest.TestCase):
    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T8, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)
                _, img = rkimg.parse_android(data)
                with open(os.path.join(T8, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    self.assertTrue(img["kernel"].endswith(f.read()))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_release_string(self):
        self.assertIn("6.18.66-kiui-test8", read("out", "test8", "VERSION.txt"))

    def test_test7_images_untouched_in_sums(self):
        sums = read("out", "SHA256SUMS")
        self.assertIn("8f3a5a032a38c440703a8e799ea09ee885ebbb0a23ab892003ce7ac384789b01  "
                      "test7/plan-b/boot-planB-uart2.img\n", sums)
        self.assertEqual(len(glob.glob(os.path.join(T8, "plan-b", "*.img"))), 4)
        for n in range(4):
            self.assertIn("  test8/plan-b/boot-planB-uart%d.img\n" % n, sums)


# The on-box network loss tools never flash and always restore the PHY.
class TestLiveTools(unittest.TestCase):
    def test_box_tools_never_flash(self):
        for t in ("box-rmii-loop.sh", "box-rmii-loop.py", "box-tx-phy-check.sh", "box-tx-check.sh"):
            code = read("tools", "box", t)
            self.assertNotRegex(code, r"rkflashtool|\badb\b|\bsudo\b|\bdd\b", t)

    def test_loop_wrapper_always_restores(self):
        s = read("tools", "box", "box-rmii-loop.sh")
        self.assertIn("trap restore EXIT INT TERM", s)
        self.assertIn("./mii -i $IF w 0 0x2100", s)
        self.assertIn("ethtool -s $IF autoneg on", s)
        r = subprocess.run(["sh", "-n", os.path.join(ROOT, "tools", "box", "box-rmii-loop.sh")])
        self.assertEqual(r.returncode, 0)

    def test_phy_check_restores(self):
        s = read("tools", "box", "box-tx-phy-check.sh")
        self.assertIn("trap restore EXIT", s)
        r = subprocess.run(["bash", "-n", os.path.join(ROOT, "tools", "box", "box-tx-phy-check.sh")])
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
