#!/usr/bin/env python3
"""Test 6: follow-up to the test-5 box results (data/serial-test7-*).
Kernel patches 0007 (dwc2 host FIFO: reset values by default, run-time
layout knob), 0008 (silent USB PHY probe deferral), 0009 (EMAC TX/RX
counters, private flag tx-bounce), 0010 (vendor GRF_IO_CON3 setting with a
private flag, GRF/clock values in ethtool -S), 0011 (vendor RK3188 restart
sequence); config: KUSER_HELPERS, POWER_RESET + SYSCON_REBOOT_MODE; DT:
loader boot-flag modes; initramfs: kuser-check, debug kit handed to Debian
in /run/rk3188/bin; the out/test6 plan-B images. Laptop only."""
import glob
import os
import re
import struct
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import rkimg  # noqa: E402
from test_test4 import WANT, config  # noqa: E402

T5 = os.path.join(ROOT, "out", "test5")
T6 = os.path.join(ROOT, "out", "test6")
CFG5 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test5")
CFG6 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test6")
IRFS_LIST = os.path.join(ROOT, "build", "initramfs", "initramfs.list")
KUSER = os.path.join(ROOT, "build", "debugkit", "kuser-check")
DTC = os.path.join(ROOT, "build", "kernel-obj", "scripts", "dtc", "dtc")


# Text of a repo file, given as path parts.
def read(*p):
    with open(os.path.join(ROOT, *p)) as f:
        return f.read()


# A script without its comment lines, so checks see only what runs.
def code_of(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


# Text of the one kernel patch whose file name starts with prefix.
def patch(prefix):
    names = [n for n in os.listdir(os.path.join(ROOT, "kernel", "patches")) if n.startswith(prefix)]
    assert len(names) == 1, names
    return read("kernel", "patches", names[0])


def added(p):
    """only the lines a patch adds, without the leading '+'"""
    return "\n".join(l[1:] for l in p.splitlines() if l.startswith("+") and not l.startswith("+++"))


# The committed test-6 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG6), "test-6 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_test4_checklist_still_holds(self):
        c = config(CFG6)
        want = dict(WANT, CONFIG_LOCALVERSION='"-kiui-test6"')
        for sym, v in want.items():
            with self.subTest(sym=sym):
                self.assertEqual(c.get(sym), v)

    def test_only_the_test6_symbols_changed(self):
        a, b = config(CFG5), config(CFG6)
        changed = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        self.assertEqual(changed, {"CONFIG_LOCALVERSION", "CONFIG_KUSER_HELPERS", "CONFIG_POWER_RESET",
                                   "CONFIG_REBOOT_MODE", "CONFIG_SYSCON_REBOOT_MODE"})
        for s in ("CONFIG_KUSER_HELPERS", "CONFIG_POWER_RESET", "CONFIG_REBOOT_MODE",
                  "CONFIG_SYSCON_REBOOT_MODE"):
            self.assertEqual(b[s], "y", s)
        self.assertEqual(b["CONFIG_CMDLINE"], a["CONFIG_CMDLINE"])
        self.assertEqual(b["CONFIG_DYNAMIC_DEBUG"], "y")


# Kernel patches 0007 to 0011.
class TestPatches(unittest.TestCase):
    def test_order_and_count(self):
        # test 6 = 0001..0011; later tests add patches after them (test_test7.py)
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:11], ["%04d" % i for i in range(1, 12)])

    def test_0007_dwc2_fifo(self):
        p = patch("0007-")
        self.assertTrue(p.startswith("--- a/drivers/usb/dwc2/params.c\n+++ b/drivers/usb/dwc2/params.c\n"))
        a = added(p)
        # the vendor 896-word layout is gone; 0 = hardware reset value
        self.assertIn("-\tp->host_rx_fifo_size = 512;", p)
        self.assertIn("\tp->host_rx_fifo_size = 0;", a)
        self.assertIn("\tp->host_perio_tx_fifo_size = 0;", a)
        # run-time knob, read at probe; room for one EPInfo word per channel
        self.assertIn("module_param_string(rk_host_fifo, rk_host_fifo, sizeof(rk_host_fifo), 0644);", a)
        self.assertIn("u32 room = total > p->host_channels ? total - p->host_channels : 0;", a)
        self.assertIn('sscanf(rk_host_fifo, "%u,%u,%u", &rx, &np, &per) == 3', a)
        self.assertIn("p->host_perio_tx_fifo_size > room)", a)
        self.assertIn("GHWCFG3 %08x GDFIFOCFG %08x", a)
        # the zero defaults are resolved before CHECK_RANGE (min 16) sees them
        i0 = p.index("+\tif (!p->host_rx_fifo_size)")
        self.assertLess(i0, p.index(" \tCHECK_RANGE(host_rx_fifo_size, 16, total, hw->rx_fifo_size);"))

    def test_0007_suggested_layout_fits(self):
        # numbers of the box (serial-test7): 824 words, 16 channels, reset 292/256/256
        total, ch = 824, 16
        self.assertLessEqual(292 + 256 + 256, total - ch)
        self.assertLessEqual(512 + 128 + 164, total - ch)
        self.assertGreater(512 + 128 + 256, total)         # the vendor layout never fitted
        self.assertIn("512,128,164", read("docs", "archive", "test6-plan.md"))

    def test_0008_phy_deferral(self):
        p = patch("0008-")
        self.assertTrue(p.startswith("--- a/drivers/phy/rockchip/phy-rockchip-usb.c\n"))
        self.assertIn('-\t\tdev_err(base->dev, "failed to create PHY\\n");', p)
        self.assertIn("+\t\treturn dev_err_probe(base->dev, PTR_ERR(rk_phy->phy),", p)

    def test_0009_emac_counters(self):
        p = patch("0009-")
        self.assertIn("--- a/drivers/net/ethernet/arc/emac.h", p)
        self.assertIn("--- a/drivers/net/ethernet/arc/emac_main.c", p)
        a = added(p)
        for name in ("tx_bd_crls", "tx_bd_rtry", "tx_ok_gt1280", "rx_ok_le128", "tx_cross_1k",
                     "tx_unaligned32", "tx_bounced", "reg_ctrl", "tx-bounce"):
            self.assertIn('"%s",' % name, a, name)
        self.assertIn(".get_priv_flags\t= arc_emac_get_priv_flags,", a)
        self.assertIn(".set_priv_flags\t= arc_emac_set_priv_flags,", a)
        self.assertIn("case ETH_SS_PRIV_FLAGS:", a)
        # the bounce copy is aligned and replaces the skb before dma_map_single
        tx = a[a.index("if (unlikely(READ_ONCE(priv->tx_bounce))) {"):]
        self.assertLess(tx.index("PTR_ALIGN(nskb->data, 64)"), tx.index("skb = nskb;"))
        self.assertIn("addr = dma_map_single(dev, (void *)skb->data, len, DMA_TO_DEVICE);", p)
        # stat names and values stay in step (checked on the patched source)
        src = os.path.join(ROOT, "src", "linux-6.18.66", "drivers", "net", "ethernet", "arc", "emac_main.c")
        if os.path.exists(src):
            with open(src) as f:
                c = f.read()
            names = c[c.index("static const char arc_emac_stat_names"):c.index("static const char arc_emac_flag_names")]
            n_names = len(re.findall(r'^\t"[a-z0-9_]+",$', names, re.M))
            vals = c[c.index("static void arc_emac_get_ethtool_stats"):c.index("static u32 arc_emac_get_priv_flags")]
            n_loops = vals.count("for (i = 0; i < ARC_EMAC_LEN_BUCKETS; i++)")
            n_vals = vals.count("data[n++] =") - n_loops + n_loops * 5
            self.assertEqual(n_names, n_vals)
        # the size buckets match ARC_EMAC_LEN_BUCKETS
        self.assertIn("#define ARC_EMAC_LEN_BUCKETS\t5", a)

    def test_0010_vendor_io(self):
        p = patch("0010-")
        self.assertTrue(p.startswith("--- a/drivers/net/ethernet/arc/emac_rockchip.c\n"))
        a = added(p)
        # vendor rk30_vmac_register_set: GRF + 0x100 |= 0x000f000f
        self.assertIn(".grf_io_offset = 0x100, .grf_io_bits = 0xf,", a)
        self.assertIn("regmap_write(emac->grf, sd->grf_io_offset, (bits << 16) | val);", a)
        self.assertIn('"vendor-io-con3",', a)
        self.assertIn('"macref_parent_ext_rmii",', a)
        # only RK3188 gets it
        self.assertEqual(a.count(".grf_io_offset ="), 1)

    def test_0011_restart(self):
        p = patch("0011-")
        self.assertTrue(p.startswith("--- a/drivers/clk/rockchip/clk-rk3188.c\n"))
        a = added(p)
        # vendor rk30_arch_reset: remap off, APLL/CPLL/GPLL slow, GLB_SRST_SND = 0xeca8
        self.assertIn("writel_relaxed(BIT(12 + 16), rk3188_grf_base + RK3188_GRF_SOC_CON0);", a)
        self.assertIn("writel_relaxed(0x33030000, rk3188_cru_base + RK2928_MODE_CON);", a)
        self.assertIn("writel_relaxed(0xeca8, rk3188_cru_base + RK2928_GLB_SRST_SND);", a)
        self.assertIn("static int restart_mode = 1;", a)
        self.assertIn("module_param(restart_mode, int, 0644);", a)
        self.assertIn("rockchip_register_restart_notifier(ctx, RK2928_GLB_SRST_FST,\n"
                      "\t\t\t\t\t   rk3188_restart_prepare);", a)
        self.assertIn("-\trockchip_register_restart_notifier(ctx, RK2928_GLB_SRST_FST, NULL);", p)
        # 0x33030000: write-enable bits of APLL(1:0), CPLL(9:8), GPLL(13:12), values 0 = slow
        self.assertEqual(0x33030000 >> 16, (0b11 << 0) | (0b11 << 8) | (0b11 << 12))
        self.assertEqual(0x33030000 & 0xffff, 0)
        # GRF_SOC_CON0 bit 12 cleared through its write-enable bit only
        self.assertEqual(1 << (12 + 16), 0x10000000)


# The loader boot-flag modes in the device tree.
class TestDT(unittest.TestCase):
    def test_source(self):
        d = read("kernel", "dts", "rk3188-kiui-box.dtsi")
        blk = d[d.index("&pmu {"):]
        self.assertIn("mode-bootloader = <BOOT_BL_DOWNLOAD>;", blk)
        self.assertIn("/delete-property/ mode-recovery;", blk)

    @unittest.skipUnless(os.path.isdir(T6) and os.access(DTC, os.X_OK), "test-6 DTBs not built")
    def test_compiled_reboot_mode_and_nothing_else(self):
        def dts(path):
            return subprocess.run([DTC, "-I", "dtb", "-O", "dts", "-q", path],
                                  capture_output=True, text=True, check=True).stdout
        for n in range(4):
            with self.subTest(uart=n):
                name = "rk3188-kiui-box-uart%d.dtb" % n
                t6 = dts(os.path.join(T6, "dtb", name))
                t5 = dts(os.path.join(T5, "dtb", name))
                rm = t6[t6.index("reboot-mode {"):]
                rm = rm[:rm.index("};")]
                self.assertIn('compatible = "syscon-reboot-mode";', rm)
                self.assertIn("offset = <0x40>;", rm)
                self.assertIn("mode-bootloader = <0x5242c301>;", rm)
                self.assertIn("mode-loader = <0x5242c301>;", rm)
                self.assertIn("mode-normal = <0x5242c300>;", rm)
                self.assertNotIn("mode-recovery", rm)
                # the only difference to test 5 is inside that node
                d5 = [l for l in t5.splitlines() if "mode-" not in l]
                d6 = [l for l in t6.splitlines() if "mode-" not in l]
                self.assertEqual(d5, d6)


# kuser-check and the debug kit handed to Debian.
class TestInitramfs(unittest.TestCase):
    def test_tools_for_debian(self):
        init = read("initramfs", "init")
        code = code_of(init)
        f = code[code.index("tools_for_debian() {"):]
        f = f[:f.index("\n}\n")]
        self.assertIn("b=/run/rk3188/bin", f)
        self.assertIn("for t in busybox diag mii kuser-check; do", f)
        self.assertIn('for a in devmem ash; do', f)
        # writes only below /run/rk3188/bin (a tmpfs), never the pen drive
        for m in re.finditer(r'(?:cp \S+ |ln -sf \S+ |mkdir -p )"([^"]+)', f):
            self.assertTrue(m.group(1).startswith("$b"), m.group(0))
        sw = code[code.index("switch_to_debian() {"):]
        self.assertLess(sw.index("tools_for_debian"), sw.index('mount --move "/$d" "$R/$d"'))

    def test_list_has_kuser_check(self):
        if not os.path.exists(IRFS_LIST):
            self.skipTest("initramfs list not generated")
        self.assertRegex(read("build", "initramfs", "initramfs.list"),
                         r"(?m)^file /bin/kuser-check \S+/build/debugkit/kuser-check 755 0 0$")

    @unittest.skipUnless(os.path.exists(KUSER), "kuser-check not built")
    def test_kuser_check_binary(self):
        with open(KUSER, "rb") as f:
            data = f.read()
        self.assertEqual(data[:4], b"\x7fELF")
        self.assertEqual(struct.unpack_from("<H", data, 18)[0], 40)        # EM_ARM
        self.assertLess(len(data), 4096)
        self.assertNotIn(b"ld-linux", data)                                  # no interpreter
        src = read("initramfs", "kuser-check.c")
        for addr in ("0xffff0ffc", "0xffff0fe0", "0xffff0fc0", "0xffff0fa0"):
            self.assertIn(addr, src)

    def test_diag_boot_section(self):
        d = read("initramfs", "diag")
        b = d[d.index("boot() {"):]
        b = b[:b.index("\n}\n")]
        for reg in ("$((GRF + 0xa0))", "$((PMU + 0x40))", "$((CRU + 0x40))"):
            self.assertIn(reg, b)
        self.assertIn("PMU=0x20004000", d)

    def test_os_release(self):
        # test 6 or a later build (test_test7.py pins the current one)
        m = re.search(r'VERSION="test(\d+)', read("initramfs", "os-release"))
        self.assertGreaterEqual(int(m.group(1)), 6)


# The built out/test6 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T6), "out/test6 not built yet")
class TestTest6Images(unittest.TestCase):
    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T6, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)
                _, img = rkimg.parse_android(data)
                kern = img["kernel"]
                with open(os.path.join(T6, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    dtb = f.read()
                self.assertTrue(kern.endswith(dtb))
                ze = struct.unpack_from("<I", kern, 0x2C)[0]
                self.assertEqual(len(kern), ze + len(dtb))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_release_string(self):
        self.assertIn("6.18.66-kiui-test6", read("out", "test6", "VERSION.txt"))

    def test_older_outputs_untouched_in_sums(self):
        sums = read("out", "SHA256SUMS")
        for line in ("c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856  plan-b/ORIGINAL-boot.img",
                     "b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293  ORIGINAL-kernel.img",
                     "0903a95abf4821f394100d9f8579523657c8309f34a3d57033f705f740f54957  test4/plan-b/boot-planB-uart2.img",
                     "b9c67381c4510170e19e50a39c44da9190b1db123e8c9b3a9e05979cb35d3175  test5/plan-b/boot-planB-uart2.img"):
            self.assertIn(line + "\n", sums)
        self.assertEqual(len(glob.glob(os.path.join(T6, "plan-b", "*.img"))), 4)
        for n in range(4):
            self.assertIn("  test6/plan-b/boot-planB-uart%d.img\n" % n, sums)


# The host tools this test added or changed never write to the box.
class TestToolsNeverFlash(unittest.TestCase):
    def test_changed_tools(self):
        for t in ("build-debugkit.sh", "make-initramfs.sh", "qemu-smoke.py"):
            code = read("tools", t)
            self.assertNotRegex(code, r"rkflashtool|\badb\b|\bsudo\b|\bdd\b", t)

    def test_qemu_tag(self):
        # test 6 or a later build (test_test7.py pins the current one)
        m = re.search(r'TAG = "kiui-test(\d+)"', read("tools", "qemu-smoke.py"))
        self.assertGreaterEqual(int(m.group(1)), 6)
        m = re.search(r'CONFIG_LOCALVERSION="-kiui-test(\d+)-qemu"', read("kernel", "qemu-virt.config"))
        self.assertGreaterEqual(int(m.group(1)), 6)


if __name__ == "__main__":
    unittest.main()
