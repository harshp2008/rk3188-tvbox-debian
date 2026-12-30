#!/usr/bin/env python3
"""Test 4: Debian-capable kernel (time32 syscalls, systemd options, nftables),
the two new local kernel patches, the USB PHY probe-order DT change, the
test-4 initramfs /init, and the out/test4 plan-B images. Laptop only."""
import glob
import os
import re
import struct
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from repo_helpers import have_rev  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import rkimg  # noqa: E402
from test_dtb import parse_fdt  # noqa: E402

T3 = os.path.join(ROOT, "out", "test3")
T4 = os.path.join(ROOT, "out", "test4")
CFG4 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test4")
KSRC = os.path.join(ROOT, "src", "linux-6.18.66")


# Text of a repo file, given as path parts.
def read(*p):
    with open(os.path.join(ROOT, *p)) as f:
        return f.read()


# A kernel .config as a dict of its CONFIG_ symbols.
def config(path):
    d = {}
    with open(path) as f:
        for line in f:
            m = re.match(r"^(CONFIG_\w+)=(.*)$", line.rstrip("\n"))
            # CONFIG_RUSTC_* describe the build host's rustc (Rust is off), not the kernel
            if m and not m.group(1).startswith("CONFIG_RUSTC_"):
                d[m.group(1)] = m.group(2)
    return d


# systemd 257 README "Kernel Config Options" + the prompt's list:
# symbol -> wanted value; None = must be off/absent
WANT = {
    # time32: Debian armhf glibc 2.41 uses futex nr 240 = sys_futex_time32
    "CONFIG_COMPAT_32BIT_TIME": "y", "CONFIG_FUTEX": "y",
    # README required
    "CONFIG_DEVTMPFS": "y", "CONFIG_CGROUPS": "y", "CONFIG_INOTIFY_USER": "y",
    "CONFIG_SIGNALFD": "y", "CONFIG_TIMERFD": "y", "CONFIG_EPOLL": "y", "CONFIG_EVENTFD": "y",
    "CONFIG_UNIX": "y", "CONFIG_SYSFS": "y", "CONFIG_PROC_FS": "y", "CONFIG_FHANDLE": "y",
    "CONFIG_UEVENT_HELPER": None, "CONFIG_FW_LOADER_USER_HELPER": None,
    "CONFIG_BLK_DEV_BSG": "y", "CONFIG_NET_NS": "y", "CONFIG_USER_NS": "y",
    # README optional but strongly recommended
    "CONFIG_IPV6": "y", "CONFIG_AUTOFS_FS": "y", "CONFIG_TMPFS_XATTR": "y",
    "CONFIG_TMPFS_POSIX_ACL": "y", "CONFIG_EXT4_FS_POSIX_ACL": "y", "CONFIG_EXT4_FS_SECURITY": "y",
    "CONFIG_SECCOMP": "y", "CONFIG_SECCOMP_FILTER": "y",
    "CONFIG_NET_SCHED": "y", "CONFIG_NET_SCH_FQ_CODEL": "y",
    # cgroup v2 controllers: cpu, memory, pids; BPF for device control / IP filters
    "CONFIG_CGROUP_SCHED": "y", "CONFIG_FAIR_GROUP_SCHED": "y", "CONFIG_CFS_BANDWIDTH": "y",
    "CONFIG_RT_GROUP_SCHED": None, "CONFIG_MEMCG": "y", "CONFIG_CGROUP_PIDS": "y",
    "CONFIG_PSI": "y", "CONFIG_BPF": "y", "CONFIG_BPF_SYSCALL": "y", "CONFIG_BPF_JIT": "y",
    "CONFIG_HAVE_EBPF_JIT": "y", "CONFIG_CGROUP_BPF": "y",
    "CONFIG_AUDIT": None, "CONFIG_KEYS": "y",
    # namespaces, misc
    "CONFIG_NAMESPACES": "y", "CONFIG_UTS_NS": "y", "CONFIG_IPC_NS": "y", "CONFIG_PID_NS": "y",
    "CONFIG_POSIX_MQUEUE": "y", "CONFIG_SYSVIPC": "y", "CONFIG_UNIX98_PTYS": "y", "CONFIG_SHMEM": "y",
    "CONFIG_EXT4_FS": "y", "CONFIG_EFI_PARTITION": "y",
    # nftables
    "CONFIG_NETFILTER": "y", "CONFIG_NF_CONNTRACK": "y", "CONFIG_NF_TABLES": "y",
    "CONFIG_NF_TABLES_INET": "y", "CONFIG_NF_TABLES_IPV4": "y", "CONFIG_NF_TABLES_IPV6": "y",
    "CONFIG_NFT_CT": "y", "CONFIG_NFT_LOG": "y", "CONFIG_NF_LOG_SYSLOG": "y",
    "CONFIG_NFT_LIMIT": "y", "CONFIG_NFT_REJECT": "y", "CONFIG_NFT_REJECT_INET": "y",
    "CONFIG_NF_DEFRAG_IPV6": "y",
    # kept off to save RAM / attack surface
    "CONFIG_NETFILTER_XTABLES": None, "CONFIG_NF_NAT": None, "CONFIG_NF_CONNTRACK_FTP": None,
    "CONFIG_NF_TABLES_BRIDGE": None, "CONFIG_NF_TABLES_ARP": None, "CONFIG_NF_TABLES_NETDEV": None,
    "CONFIG_MODULES": None,
    # unchanged board basics
    'CONFIG_LOCALVERSION': '"-kiui-test4"', "CONFIG_EMAC_ROCKCHIP": "y",
    "CONFIG_USB_DWC2_DUAL_ROLE": "y", "CONFIG_DEVMEM": "y", "CONFIG_DEBUG_FS": "y",
}


# The committed test-4 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG4), "test-4 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_checklist(self):
        c = config(CFG4)
        for sym, want in WANT.items():
            with self.subTest(sym=sym):
                self.assertEqual(c.get(sym), want)

    def test_cmdline_without_ignore_loglevel(self):
        c = config(CFG4)
        self.assertEqual(c["CONFIG_CMDLINE"],
                         '"earlycon clk_ignore_unused pd_ignore_unused regulator_ignore_unused panic=0"')
        self.assertEqual(c["CONFIG_CMDLINE_FORCE"], "y")

    def test_symbols_that_no_longer_exist(self):
        # checked against the 6.18.66 Kconfig: gone or merged, nothing to set
        if not os.path.isdir(KSRC):
            self.skipTest("kernel source not unpacked")
        out = subprocess.run(["grep", "-rhoE", r"^\s*config (NFT_COUNTER|RANDOM_TRUST_CPU|SYSFS_DEPRECATED)$",
                              KSRC, "--include=Kconfig*"], capture_output=True, text=True).stdout
        self.assertEqual(out.strip(), "")

    def test_test3_config_kept(self):
        self.assertIn("# CONFIG_COMPAT_32BIT_TIME is not set", read("kernel", "config-6.18.66-kiui-test3"))


# Kernel patches 0002 (dwc2) and 0003 (EMAC).
class TestPatches(unittest.TestCase):
    P2 = "0002-usb-dwc2-cancel-delayed-works-before-destroying-wq.patch"
    P3 = "0003-net-arc-emac-safe-stall-restart-and-bounded-report.patch"

    def test_dwc2_patch(self):
        p = read("kernel", "patches", self.P2)
        self.assertTrue(p.startswith("--- a/drivers/usb/dwc2/hcd.c\n+++ b/drivers/usb/dwc2/hcd.c\n"))
        self.assertIn("+\t\t\tcancel_delayed_work_sync(&hsotg->start_work);", p)
        self.assertIn("+\t\t\tcancel_delayed_work_sync(&hsotg->reset_work);", p)
        self.assertIn("+\t\tif (hsotg->start_work.work.func)", p)
        # inserted before destroy_workqueue
        self.assertLess(p.index("cancel_delayed_work_sync(&hsotg->reset_work)"),
                        p.index(" \t\tdestroy_workqueue(hsotg->wq_otg);"))

    def test_emac_patch(self):
        p = read("kernel", "patches", self.P3)
        self.assertIn("--- a/drivers/net/ethernet/arc/emac.h", p)
        self.assertIn("--- a/drivers/net/ethernet/arc/emac_main.c", p)
        self.assertIn("+\tnetif_tx_lock(ndev);", p)
        self.assertIn("+\tnetif_tx_unlock(ndev);", p)
        self.assertIn("time_after(jiffies, priv->restart_report + 10 * HZ)", p)
        # stall check moved before napi_complete_done
        new = p.index("+\tarc_emac_rx_stall_check(ndev, budget, work_done);")
        old = p.index("-\tarc_emac_rx_stall_check(ndev, budget, work_done);")
        complete = p.index("napi_complete_done(napi, work_done);", new)
        self.assertLess(new, complete)
        self.assertLess(complete, old)
        # restart leaves RX/TX interrupts to the poll
        self.assertIn("+\tarc_reg_set(priv, R_ENABLE, ERR_MASK);", p)

    def test_patches_applied_in_source(self):
        # The patches form a stack (0006 edits lines next to 0003's), so
        # reverse them newest first on a copy of the touched files, then
        # apply them again in order: the result must equal the source tree.
        if not os.path.isdir(KSRC):
            self.skipTest("kernel source not unpacked")
        import shutil
        import tempfile
        pdir = os.path.join(ROOT, "kernel", "patches")
        names = sorted(os.listdir(pdir))
        files = set()
        for name in names:
            files |= set(re.findall(r"^\+\+\+ b/(\S+)", read("kernel", "patches", name), re.M))
        with tempfile.TemporaryDirectory(dir=os.path.join(ROOT, "build")) as d:
            for f in files:
                os.makedirs(os.path.dirname(os.path.join(d, f)), exist_ok=True)
                shutil.copy(os.path.join(KSRC, f), os.path.join(d, f))
            for args, order in ((["-R"], reversed(names)), ([], names)):
                for name in order:
                    with self.subTest(patch=name, reverse=bool(args)):
                        with open(os.path.join(pdir, name)) as fh:
                            r = subprocess.run(["patch", "-p1", "-s", "-f", "--no-backup-if-mismatch"] + args,
                                               stdin=fh, cwd=d, capture_output=True, text=True)
                        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            for f in files:
                with open(os.path.join(d, f), "rb") as a, open(os.path.join(KSRC, f), "rb") as b:
                    self.assertEqual(a.read(), b.read(), f)


# The test-4 /init as built into out/test4 (initramfs/init has moved on to
# test 5 since; tests/test_test5.py checks the current one).
TEST4_COMMIT = "4a8627a"


# A file's content as committed with test 4.
def git_show(path):
    return subprocess.run(["git", "-C", ROOT, "show", "%s:%s" % (TEST4_COMMIT, path)],
                          capture_output=True, text=True, check=True).stdout


# The test-4 initramfs /init (read from git history).
class TestInit(unittest.TestCase):
    def setUp(self):
        if not have_rev(TEST4_COMMIT):
            self.skipTest("commit %s not in this clone (published history has other ids)" % TEST4_COMMIT)
        self.init = git_show("initramfs/init")
        self.code = "\n".join(l for l in self.init.splitlines() if not l.lstrip().startswith("#"))

    def test_syntax(self):
        for sh in ("sh", "bash", "dash"):
            r = subprocess.run([sh, "-n"], input=self.init, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, (sh, r.stderr))

    def test_only_pen_drive(self):
        self.assertIn('CANDIDATES="/dev/sda /dev/sda1"', self.code)
        self.assertNotIn("mmcblk", self.init)
        self.assertNotRegex(self.code, r"\bdd\b|mkfs|mke2fs|wipefs|fdisk|parted|tune2fs|e2fsck")
        # the only read-write mount is the rootfs, inside finish_image
        rw = [l.strip() for l in self.code.splitlines() if "remount,rw" in l]
        self.assertEqual(rw, ['mount -o remount,rw "$R" || { say "cannot remount $ROOTDEV read-write"; return 1; }'])
        self.assertIn('mount -t ext4 -o ro "$ROOTDEV" "$R"', self.code)
        # every redirect into the target is the log or the FAILED marker
        targets = set(re.findall(r'>>? *"(\$R[^"]*)"', self.code))
        self.assertEqual(targets, {"$R$LOG_REL", "$R$FAILED_REL"})

    def test_second_stage_once(self):
        self.assertIn("LOG_REL=/root/second-stage.log", self.code)
        self.assertIn("FAILED_REL=/root/second-stage.FAILED", self.code)
        self.assertIn("in_target_logged /debootstrap/debootstrap --second-stage", self.code)
        self.assertIn('tee -a "$R$LOG_REL"', self.code)
        self.assertIn("has_init || need_stage2=1", self.code)
        self.assertIn('if [ -e "$R$FAILED_REL" ]; then', self.code)
        for m in ("proc", "sys", "dev"):
            self.assertIn('mount --bind /%s "$R/%s"' % (m, m), self.code)
        self.assertIn("</dev/null", self.code)   # no debconf prompt on the console

    def test_interruptible(self):
        self.assertIn("read -t 1 -r _", self.code)
        self.assertIn("STAY=/run/stay", self.code)
        self.assertIn('read -r _ < /dev/ttyGS0 && : > "$STAY"', self.code)
        # host wait, the two finish_image windows, the two switch windows
        self.assertEqual(self.code.count("stay_requested && return 1"), 5)
        # the ttyGS0 reader is killed before switch_root (Debian runs a getty there)
        sw = self.code[self.code.index("switch_to_debian() {"):]
        sw = sw[:sw.index("\n}\n")]
        self.assertLess(sw.index('kill "$GS0_READER"'), sw.index('exec switch_root "$R" /sbin/init'))
        self.assertLess(sw.index('echo "4 4 1 7" > /proc/sys/kernel/printk'), sw.index("exec switch_root"))
        # fallback shells on both consoles
        self.assertIn("setsid cttyhack /bin/sh -l", self.code)
        self.assertIn("exec /bin/sh -l </dev/ttyGS0 >/dev/ttyGS0 2>&1", self.code)

    def test_usb_host_rebind_fallback(self):
        self.assertIn("HOST_CTRL=101c0000.usb", self.code)
        self.assertIn("DWC2_DRV=/sys/bus/platform/drivers/dwc2", self.code)
        self.assertIn('echo "$HOST_CTRL" > "$DWC2_DRV/unbind"', self.code)
        self.assertIn('echo "$HOST_CTRL" > "$DWC2_DRV/bind"', self.code)
        self.assertIn('while [ "$USB_KICKS" -lt 2 ]', self.code)
        self.assertIn("host_wait_until 8", self.code)
        # never touches the OTG controller (the gadget)
        self.assertNotRegex(self.code, r"10180000\.usb\S*\s*>|> *\S*10180000")


# The built out/test4 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T4), "out/test4 not built yet")
class TestTest4Images(unittest.TestCase):
    def test_dtb_only_usbphy_supply_added(self):
        # A new reference gives REG8 a phandle, and dtc renumbers every
        # phandle, so compare structure + resolve the new reference.
        for n in range(4):
            with self.subTest(uart=n):
                with open(os.path.join(T3, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    a = parse_fdt(f.read())
                with open(os.path.join(T4, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    b = parse_fdt(f.read())
                self.assertEqual(set(a), set(b))
                added = {(k, p) for k in b for p in set(b[k]) - set(a[k])}
                removed = {(k, p) for k in a for p in set(a[k]) - set(b[k])}
                phy = [k for k in b if k.endswith("/usbphy/usb-phy@11c")][0]
                reg8 = [k for k in b if k.endswith("/regulators/REG8")][0]
                self.assertEqual(added, {(phy, "phy-supply"), (reg8, "phandle")})
                self.assertEqual(removed, set())
                self.assertEqual(b[phy]["phy-supply"], b[reg8]["phandle"])
                self.assertEqual(b[reg8]["regulator-name"], b"vcca_33\0")
                # properties without phandles are byte-identical, e.g. the console and model
                for k, p in (("/", "model"), ("/chosen", "stdout-path"), (phy, "reg"),
                             (reg8, "regulator-min-microvolt"), ("/usb@101c0000", "compatible")):
                    self.assertEqual(a[k][p], b[k][p], (k, p))

    def test_dts_source_diff_is_one_line(self):
        # preprocessed sources (cpp drops comments): test 3 (git) vs now
        gcc = os.path.join(ROOT, "toolchain", "arm-gnu-toolchain-14.3.rel1-x86_64-arm-none-linux-gnueabihf",
                           "bin", "arm-none-linux-gnueabihf-gcc")
        if not (os.access(gcc, os.X_OK) and os.path.isdir(KSRC)):
            self.skipTest("toolchain or kernel source missing")
        if not (have_rev("fb7878f") and have_rev(TEST4_COMMIT)):
            self.skipTest("test 3/4 commits not in this clone (published history has other ids)")
        import tempfile
        with tempfile.TemporaryDirectory(dir=os.path.join(ROOT, "build")) as d:
            # test 3 (fb7878f) against test 4 as committed (TEST4_COMMIT; the
            # working tree has moved on: test 6 changed the DT again)
            dirs = {}
            for tag, rev in (("old", "fb7878f"), ("new", TEST4_COMMIT)):
                dirs[tag] = os.path.join(d, tag)
                os.mkdir(dirs[tag])
                for f in ("rk3188-kiui-box.dtsi", "rk3188-kiui-box-uart2.dts"):
                    src = subprocess.run(["git", "-C", ROOT, "show", "%s:kernel/dts/%s" % (rev, f)],
                                         capture_output=True, check=True).stdout
                    with open(os.path.join(dirs[tag], f), "wb") as fh:
                        fh.write(src)

            def cpp(dtsdir):
                r = subprocess.run([gcc, "-E", "-P", "-nostdinc", "-undef", "-D__DTS__", "-x",
                                    "assembler-with-cpp", "-I", dtsdir,
                                    "-I", os.path.join(KSRC, "arch/arm/boot/dts/rockchip"),
                                    "-I", os.path.join(KSRC, "scripts/dtc/include-prefixes"),
                                    "-I", os.path.join(KSRC, "include"),
                                    os.path.join(dtsdir, "rk3188-kiui-box-uart2.dts")],
                                   capture_output=True, text=True, check=True).stdout
                return [l.strip() for l in r.splitlines() if l.strip()]
            a = cpp(dirs["old"])
            b = cpp(dirs["new"])
        import difflib
        delta = [l for l in difflib.ndiff(a, b) if l[:1] in "+-"]
        self.assertEqual(delta, ["+ phy-supply = <&vcca_33>;"])

    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T4, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)      # = the boot partition
                _, img = rkimg.parse_android(data)
                kern = img["kernel"]
                with open(os.path.join(T4, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    dtb = f.read()
                self.assertTrue(kern.endswith(dtb))
                ze = struct.unpack_from("<I", kern, 0x2C)[0]
                self.assertEqual(len(kern), ze + len(dtb))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_older_outputs_untouched_in_sums(self):
        sums = read("out", "SHA256SUMS")
        for line in ("7b00faefefe6dbe7a9aeb88d8a397c53ab8c189215aad2994ed02e6723b074d8  plan-b/boot-planB-uart2.img",
                     "c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856  plan-b/ORIGINAL-boot.img",
                     "b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293  ORIGINAL-kernel.img",
                     "87775a5460f5e0623c4c11b5144a2b8e217d7ff37c950a263992379c5da13723  test3/plan-b/boot-planB-uart2.img"):
            self.assertIn(line + "\n", sums)
        self.assertEqual(len(glob.glob(os.path.join(T4, "plan-b", "*.img"))), 4)
        for n in range(4):
            self.assertIn("  test4/plan-b/boot-planB-uart%d.img\n" % n, sums)


# The QEMU smoke test never touches the box.
class TestQemuTools(unittest.TestCase):
    def test_overlay_is_qemu_only(self):
        o = read("kernel", "qemu-virt.config")
        self.assertRegex(o, r'CONFIG_LOCALVERSION="-kiui-test\d+-qemu"')
        self.assertIn("CONFIG_ARCH_VIRT=y", o)
        # the box fragment never mentions the QEMU-only drivers
        frag = read("kernel", "rk3188-kiui.config")
        for sym in ("ARCH_VIRT", "PL011", "VIRTIO"):
            self.assertNotIn(sym, frag)

    def test_tools_never_flash(self):
        for t in ("qemu-smoke.sh", "qemu-smoke.py", "fetch-nft-debs.sh"):
            code = read("tools", t)
            self.assertNotRegex(code, r"rkflashtool|\badb\b|\bsudo\b|\bdd\b")


if __name__ == "__main__":
    unittest.main()
