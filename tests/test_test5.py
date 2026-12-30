#!/usr/bin/env python3
"""Test 5: fixes for the test-4 box results (data/serial-test6-*).
Kernel patches 0004 (dwc2 host FIFO layout from the vendor kernel), 0005 (USB
PHY reset leak on a deferred probe), 0006 (EMAC TX watchdog, link state,
ethtool counters); the test-5 /init (USB host rebinds up to 180 s with a
register snapshot, 32 KiB request cap, e2fsck -p before the mount, systemd
drop-in); e2fsck in the initramfs; the out/test5 plan-B images. Laptop only."""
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

T4 = os.path.join(ROOT, "out", "test4")
T5 = os.path.join(ROOT, "out", "test5")
CFG4 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test4")
CFG5 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test5")
IRFS_LIST = os.path.join(ROOT, "build", "initramfs", "initramfs.list")


# Text of a repo file, given as path parts.
def read(*p):
    with open(os.path.join(ROOT, *p)) as f:
        return f.read()


# A script without its comment lines, so checks see only what runs.
def code_of(text):
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


# The committed test-5 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG5), "test-5 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_test4_checklist_still_holds(self):
        c = config(CFG5)
        want = dict(WANT, CONFIG_LOCALVERSION='"-kiui-test5"')
        for sym, v in want.items():
            with self.subTest(sym=sym):
                self.assertEqual(c.get(sym), v)

    def test_only_dynamic_debug_and_name_changed(self):
        a, b = config(CFG4), config(CFG5)
        changed = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        self.assertEqual(changed, {"CONFIG_LOCALVERSION", "CONFIG_DYNAMIC_DEBUG",
                                   "CONFIG_DYNAMIC_DEBUG_CORE"})
        self.assertEqual(b["CONFIG_DYNAMIC_DEBUG"], "y")
        self.assertEqual(b["CONFIG_CMDLINE"], a["CONFIG_CMDLINE"])


# Kernel patches 0004 to 0006 (USB FIFO, PHY reset, EMAC watchdog).
class TestPatches(unittest.TestCase):
    # Text of the one kernel patch whose file name starts with prefix.
    def patch(self, prefix):
        names = [n for n in os.listdir(os.path.join(ROOT, "kernel", "patches")) if n.startswith(prefix)]
        self.assertEqual(len(names), 1, names)
        return read("kernel", "patches", names[0])

    def test_dwc2_fifo_layout(self):
        p = self.patch("0004-")
        self.assertTrue(p.startswith("--- a/drivers/usb/dwc2/params.c\n+++ b/drivers/usb/dwc2/params.c\n"))
        # vendor values (dwc_otg_core_host_init: 0x200, 0x80 @ 0x200, 0x100 @ 0x280)
        self.assertIn("-\tp->host_rx_fifo_size = 525;", p)
        self.assertIn("+\tp->host_rx_fifo_size = 512;", p)
        # checked against the total FIFO depth, not the GRXFSIZ reset value
        self.assertIn("-\t\tCHECK_RANGE(host_rx_fifo_size,", p)
        self.assertIn("+\tCHECK_RANGE(host_rx_fifo_size, 16, total, hw->rx_fifo_size);", p)
        self.assertIn("+\tu32 total = hw->total_fifo_size;", p)
        self.assertIn("using reset values", p)
        self.assertIn("+\t\t \"host FIFOs rx %u, np-tx %u, p-tx %u of %u words", p)

    def test_phy_reset_released(self):
        p = self.patch("0005-")
        self.assertTrue(p.startswith("--- a/drivers/phy/rockchip/phy-rockchip-usb.c\n"))
        self.assertIn("+\treset_control_put(data);", p)
        self.assertIn("+\t\terr = devm_add_action_or_reset(base->dev,", p)
        self.assertIn("+\t\t\t\t\t       rockchip_usb_phy_put_reset,", p)

    def test_emac(self):
        p = self.patch("0006-")
        self.assertIn("--- a/drivers/net/ethernet/arc/emac.h", p)
        self.assertIn("--- a/drivers/net/ethernet/arc/emac_main.c", p)
        self.assertIn("+\t.ndo_tx_timeout\t\t= arc_emac_tx_timeout,", p)
        self.assertIn("+\tINIT_WORK(&priv->tx_timeout_work, arc_emac_tx_timeout_work);", p)
        self.assertIn("+\tcancel_work_sync(&priv->tx_timeout_work);", p)
        # restart from process context: NAPI off, BHs off around netif_tx_lock
        w = p[p.index("+static void arc_emac_tx_timeout_work"):]
        for a, b in (("rtnl_lock();", "napi_disable(&priv->napi);"),
                     ("napi_disable(&priv->napi);", "local_bh_disable();"),
                     ("local_bh_disable();", "arc_emac_restart(ndev);"),
                     ("arc_emac_restart(ndev);", "local_bh_enable();"),
                     ("local_bh_enable();", "napi_enable(&priv->napi);"),
                     ("napi_enable(&priv->napi);", "rtnl_unlock();")):
            self.assertLess(w.index(a), w.index(b), (a, b))
        self.assertIn("+\tpriv->duplex = DUPLEX_UNKNOWN;", p)
        self.assertIn("priv->speed != SPEED_UNKNOWN", p)
        self.assertIn('+\t"tx_timeout_restarts",', p)
        self.assertIn("+\t\tarc_reg_set(priv, R_STATUS, TXPL_MASK);", p)

    def test_patch_order_and_count(self):
        # test 5 = 0001..0006; later tests add patches after them (test_test6.py)
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:6], ["0001", "0002", "0003", "0004", "0005", "0006"])


# /init: USB retries, request cap, e2fsck before mounting.
class TestInit(unittest.TestCase):
    def setUp(self):
        self.init = read("initramfs", "init")
        self.code = code_of(self.init)

    def test_syntax(self):
        for sh in ("sh", "bash", "dash"):
            r = subprocess.run([sh, "-n", os.path.join(ROOT, "initramfs", "init")], capture_output=True)
            self.assertEqual(r.returncode, 0, (sh, r.stderr))

    def test_usb_host_retries_until_180s(self):
        self.assertIn("USB_RETRY_UNTIL=180", self.code)
        self.assertIn('while [ "$(uptime_s)" -lt "$USB_RETRY_UNTIL" ] && ! stay_requested && ! host_has_device; do',
                      self.code)
        self.assertNotIn('"$USB_KICKS" -lt 2', self.code)
        self.assertIn("host_wait_until 8", self.code)
        self.assertIn('host_wait_until $(( $(uptime_s) + 8 ))', self.code)
        self.assertIn('echo "$HOST_CTRL" > "$DWC2_DRV/unbind"', self.code)
        self.assertIn('echo "$HOST_CTRL" > "$DWC2_DRV/bind"', self.code)
        # never touches the OTG controller (the gadget)
        self.assertNotRegex(self.code, r"10180000\.usb\S*\s*>|> *\S*10180000")

    def test_usb_snapshot_is_read_only(self):
        snap = self.code[self.code.index("host_snapshot() {"):]
        snap = snap[:snap.index("\n}\n")]
        self.assertIn("devmem $((HOST_BASE + 0x440)) 32", snap)
        self.assertIn("devmem $GRF_SOC_STATUS0 32", snap)
        # HPRT0 only while dwc2 is bound (clocks)
        self.assertIn('[ -e "$DWC2_DRV/$HOST_CTRL" ] && hprt=', snap)
        # no devmem write anywhere in /init (a write has a value after the width)
        w = re.search(r"devmem \S+ (8|16|32) (0x[0-9a-fA-F]+|[0-9]+(?![0-9>])|\$)", self.code)
        self.assertIsNone(w, w and w.group(0))
        self.assertIn("HOST_BASE=0x101c0000", self.code)
        self.assertIn("GRF_SOC_STATUS0=0x200080ac", self.code)
        self.assertIn('tee -a "$USB_LOG"', snap)

    def test_order_cap_fsck_mount(self):
        # test 17: per candidate in root-choice.sh try_root (cap only for the pen)
        rc = code_of(read("initramfs", "root-choice.sh"))
        main = rc[rc.index("try_root() {"):]
        cap = main.index('[ "$kind" = pen ] && usb_cap "$dev"')
        fsck = main.index('if ! check_rootfs "$dev"; then')
        mount = main.index('if ! rc_mount -t ext4 -o ro "$dev" "$R"; then')
        self.assertLess(cap, fsck)
        self.assertLess(fsck, mount)
        self.assertIn("USB_CAP_KB=32", self.code)
        self.assertIn('echo "$USB_CAP_KB" > "$q"', self.code)

    def test_fsck(self):
        f = self.code[self.code.index("check_rootfs() {"):]
        f = f[:f.index("\n}\n")]
        self.assertIn('/usr/sbin/e2fsck -p "$1" </dev/null', f)
        self.assertIn("LD_LIBRARY_PATH=/usr/lib/arm-linux-gnueabihf", f)
        # 0-3 ok (+ systemd drop-in), 4-7 do not mount, 8+ go on unchecked
        self.assertRegex(f, r"0\|1\|2\|3\)\n(.*\n)*?\t\treturn 0 ;;")
        self.assertRegex(f, r"4\|5\|6\|7\)\n(.*\n)*?\t\treturn 1 ;;")
        self.assertIn("ConditionPathExists=!/run/rk3188/fsck-root-done", f)
        self.assertIn("d=/run/systemd/system/systemd-fsck-root.service.d", f)
        self.assertIn(': > /run/rk3188/fsck-root-done', f)
        # the only e2fsck run by /init is -p (preen): no -y, -f, -c
        calls = re.findall(r"/usr/sbin/e2fsck( -\w+)", self.code)
        self.assertEqual(calls, [" -p"])

    def test_only_pen_drive_and_one_rw_mount(self):
        self.assertIn('CANDIDATES="/dev/sda /dev/sda1"', self.code)
        # test 17: the eMMC root partition is the second (and only other) root
        rc = code_of(read("initramfs", "root-choice.sh"))
        self.assertEqual(set(re.findall(r"mmcblk\w*", self.init + rc)), {"mmcblk1p10"})
        self.assertNotRegex(self.code + rc, r"\bdd\b|mkfs|mke2fs|wipefs|fdisk|parted|tune2fs|debugfs -[wR]")
        self.assertNotIn("remount,rw", rc)
        self.assertNotRegex(rc, r"-o (rw|[^ ]*,rw)\b")
        rw = [l.strip() for l in self.code.splitlines() if "remount,rw" in l]
        self.assertEqual(rw, ['mount -o remount,rw "$R" || { say "cannot remount $ROOTDEV read-write"; return 1; }'])
        targets = set(re.findall(r'>>? *"(\$R[^"]*)"', self.code))
        self.assertEqual(targets, {"$R$LOG_REL", "$R$FAILED_REL"})

    def test_interruptible(self):
        self.assertIn("read -t 1 -r _", self.code)
        self.assertEqual(self.code.count("stay_requested && return 1"), 5)
        sw = self.code[self.code.index("switch_to_debian() {"):]
        sw = sw[:sw.index("\n}\n")]
        self.assertLess(sw.index('echo "4 4 1 7" > /proc/sys/kernel/printk'), sw.index("exec switch_root"))
        # /run (USB log, fsck log, systemd drop-in) is moved into Debian
        self.assertIn("for d in dev proc sys run; do", sw)


# e2fsck is in the initramfs.
class TestInitramfsContents(unittest.TestCase):
    def test_e2fsck_tool(self):
        t = read("tools", "initramfs-e2fsck.sh")
        for deb in ("e2fsprogs_1.47.2-3+b12_armhf.deb", "libc6_2.41-12+deb13u5_armhf.deb",
                    "libext2fs2t64_1.47.2-3+b12_armhf.deb", "libcom-err2_1.47.2-3+b12_armhf.deb",
                    "libblkid1_2.41.5-0+deb13u1_armhf.deb", "libuuid1_2.41.5-0+deb13u1_armhf.deb"):
            self.assertRegex(t, r"\n[0-9a-f]{64} " + re.escape(deb) + "\n")
        self.assertIn("sha256sum -c --quiet", t)
        self.assertNotRegex(t, r"\bsudo\b|dpkg -i|apt-get install")
        self.assertIn("broken_system_clock = 1", read("initramfs", "e2fsck.conf"))

    @unittest.skipUnless(os.path.exists(IRFS_LIST), "initramfs list not generated")
    def test_list_has_e2fsck(self):
        lst = read("build", "initramfs", "initramfs.list")
        for path in ("/usr/sbin/e2fsck", "/etc/e2fsck.conf", "/usr/lib/arm-linux-gnueabihf/libc.so.6",
                     "/usr/lib/arm-linux-gnueabihf/libext2fs.so.2", "/usr/lib/arm-linux-gnueabihf/libe2p.so.2",
                     "/usr/lib/arm-linux-gnueabihf/libcom_err.so.2", "/usr/lib/arm-linux-gnueabihf/libblkid.so.1",
                     "/usr/lib/arm-linux-gnueabihf/libuuid.so.1",
                     "/usr/lib/arm-linux-gnueabihf/ld-linux-armhf.so.3"):
            self.assertRegex(lst, r"\nfile %s \S+ 7?[0-9]{3} 0 0\n" % re.escape(path))
        self.assertIn("\nslink /lib/ld-linux-armhf.so.3 /usr/lib/arm-linux-gnueabihf/ld-linux-armhf.so.3 777 0 0\n", lst)
        # /init is the placeholder-filled copy (tools/make-initramfs.sh, BOARD_MAC)
        self.assertIn("\nfile /init %s 755 0 0\n" % os.path.join(ROOT, "build", "initramfs", "init"), lst)


# The Debian network file matches the kernel's interface name.
class TestOverlay(unittest.TestCase):
    def test_network_matches_end0(self):
        n = read("rootfs", "overlay", "etc", "systemd", "network", "20-eth0.network")
        self.assertIn("\nName=eth0 end0\n", n)


# The built out/test5 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T5), "out/test5 not built yet")
class TestTest5Images(unittest.TestCase):
    def test_dtbs_identical_to_test4(self):
        # test 5 changed only comments in the DT sources
        for n in range(4):
            with self.subTest(uart=n):
                name = "rk3188-kiui-box-uart%d.dtb" % n
                with open(os.path.join(T4, "dtb", name), "rb") as f:
                    a = f.read()
                with open(os.path.join(T5, "dtb", name), "rb") as f:
                    b = f.read()
                self.assertEqual(a, b)

    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T5, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)      # = the boot partition
                _, img = rkimg.parse_android(data)
                kern = img["kernel"]
                with open(os.path.join(T5, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    dtb = f.read()
                self.assertTrue(kern.endswith(dtb))
                ze = struct.unpack_from("<I", kern, 0x2C)[0]
                self.assertEqual(len(kern), ze + len(dtb))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_release_string_in_image(self):
        with open(os.path.join(T5, "VERSION.txt")) as f:
            self.assertIn("6.18.66-kiui-test5", f.read())

    def test_older_outputs_untouched_in_sums(self):
        sums = read("out", "SHA256SUMS")
        for line in ("7b00faefefe6dbe7a9aeb88d8a397c53ab8c189215aad2994ed02e6723b074d8  plan-b/boot-planB-uart2.img",
                     "c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856  plan-b/ORIGINAL-boot.img",
                     "b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293  ORIGINAL-kernel.img",
                     "87775a5460f5e0623c4c11b5144a2b8e217d7ff37c950a263992379c5da13723  test3/plan-b/boot-planB-uart2.img",
                     "0903a95abf4821f394100d9f8579523657c8309f34a3d57033f705f740f54957  test4/plan-b/boot-planB-uart2.img"):
            self.assertIn(line + "\n", sums)
        self.assertEqual(len(glob.glob(os.path.join(T5, "plan-b", "*.img"))), 4)
        for n in range(4):
            self.assertIn("  test5/plan-b/boot-planB-uart%d.img\n" % n, sums)


# The host tools this test added or changed never write to the box.
class TestToolsNeverFlash(unittest.TestCase):
    def test_new_tools(self):
        for t in ("initramfs-e2fsck.sh", "qemu-smoke.py"):
            code = read("tools", t)
            self.assertNotRegex(code, r"rkflashtool|\badb\b|\bsudo\b|\bdd\b")


if __name__ == "__main__":
    unittest.main()
