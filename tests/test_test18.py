#!/usr/bin/env python3
"""Test 18: three fixes on top of test 17.

1. Patch 0024: PWREN set before the pre-idle CMD0 at reboot (M1p log line,
   switch restart_emmc_pwren, default 1).
2. initramfs/root-choice.sh: short pen-drive wait when no USB disk is there
   (PEN_QUICK 5 s), full 30 s when one is, 30 s fallback wait when the eMMC
   is missing or fails. Run with the real default waits: a stub tick() counts
   seconds, and devices appear at chosen ticks, so the waits are exact.
3. Patch 0025: the guard's boot message printed after disk_name is set.
Plus build checks (config, patch order, images)."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from repo_helpers import have_rev  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test4 import config  # noqa: E402
from test_test9 import read  # noqa: E402

SCRIPT = os.path.join(ROOT, "initramfs", "root-choice.sh")
CFG17 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test17")
CFG18 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test18")
T18 = os.path.join(ROOT, "out", "test18")
SHELLS = [s for s in (["busybox", "ash"], ["dash"]) if shutil.which(s[0])]

# Time = number of tick() calls (1 s each on the box). FAKE_BLK devices exist
# from the start; FAKE_LATE_BLK devices from tick FAKE_LATE_AT on. A USB
# mass-storage interface (class 08) appears in sysfs at tick FAKE_USBDISK_AT
# ("" = never). Every mount, fsck and decision is printed with the tick.
HARNESS = r'''
NOW=0
say() { echo "[init] $*"; }
usbdisk() {
	if [ -n "$FAKE_USBDISK_AT" ] && [ "$NOW" -ge "$FAKE_USBDISK_AT" ]; then
		mkdir -p "$RC_SYS/bus/usb/devices/1-1.3:1.0"
		echo 08 > "$RC_SYS/bus/usb/devices/1-1.3:1.0/bInterfaceClass"
	fi
}
tick() { NOW=$((NOW + 1)); usbdisk; }
stay_requested() { return 1; }
usb_cap() { echo "USBCAP $1"; }
. "$SCRIPT"
rc_is_blk() {
	case " $FAKE_BLK " in *" $1 "*) return 0 ;; esac
	if [ -n "$FAKE_LATE_AT" ] && [ "$NOW" -ge "$FAKE_LATE_AT" ]; then
		case " $FAKE_LATE_BLK " in *" $1 "*) return 0 ;; esac
	fi
	return 1
}
rc_blkid() { case "$1" in
	/dev/sda) echo "$FAKE_BLKID_SDA" ;; /dev/sda1) echo "$FAKE_BLKID_SDA1" ;;
	/dev/mmcblk1p10) echo "$FAKE_BLKID_EMMC" ;; esac; }
rc_mount() {
	opts="" dev="" dir=""
	while [ $# -gt 0 ]; do
		case "$1" in -t) shift ;; -o) opts=$2; shift ;; *) if [ -z "$dev" ]; then dev=$1; else dir=$1; fi ;; esac
		shift
	done
	echo "MOUNT@$NOW $opts $dev" >> "$T/mounts"
	case " $FAKE_MOUNT_FAIL " in *" $dev "*) return 32 ;; esac
	mkdir -p "$dir"; echo "$dev" > "$T/mounted.$(echo "$dir" | tr / _)"
	case "$dir" in *pencheck) [ "$FAKE_OVERRIDE" = 1 ] && : > "$dir/rk3188-boot-from-pen" ;; esac
	return 0
}
rc_umount() { echo "UMOUNT@$NOW $1" >> "$T/mounts"; rm -f "$1/rk3188-boot-from-pen" "$T/mounted.$(echo "$1" | tr / _)"; }
check_rootfs() { case " $FAKE_FSCK_FAIL " in *" $1 "*) return 1 ;; esac; echo "FSCK@$NOW $1"; return 0; }
finish_image() { return 0; }
has_init() { d=$(cat "$T/mounted.$(echo "$R" | tr / _)" 2>/dev/null); case " $FAKE_NOINIT " in *" $d "*) return 1 ;; esac; return 0; }
usbdisk
choose_root_order
echo "ORDER=[$ROOT_ORDER] AT=$NOW"
if mount_chosen_root; then echo "RESULT=ok KIND=$ROOT_KIND DEV=$ROOTDEV AT=$NOW"; else echo "RESULT=none AT=$NOW"; fi
'''

PEN = 'LABEL="rootfs" UUID="83019e23" TYPE="ext4"'
EMMC = 'LABEL="emmcroot" UUID="b7edd070" TYPE="ext4"'


# Source root-choice.sh in shell with stub devices and a counted clock;
# (output, mounts, log).
def run(shell, **env):
    t = tempfile.mkdtemp(dir=os.path.join(ROOT, "build"))
    try:
        os.makedirs(os.path.join(t, "sys/class/block/mmcblk1p10"))
        with open(os.path.join(t, "sys/class/block/mmcblk1p10/uevent"), "w") as f:
            f.write("MAJOR=179\nMINOR=10\nDEVNAME=mmcblk1p10\nDEVTYPE=partition\nPARTNAME=emmcroot\n")
        for d in env.pop("SYS_BLOCK", "").split():
            os.makedirs(os.path.join(t, "sys/block", d))
        # the real default waits: no PEN_QUICK/PEN_WAIT/EMMC_WAIT/PEN_FALLBACK_WAIT here
        e = {"PATH": os.environ["PATH"], "SCRIPT": SCRIPT, "T": t,
             "RC_SYS": t + "/sys", "RC_RUN": t + "/run", "R": t + "/newroot",
             "FAKE_BLK": "/dev/sda /dev/mmcblk1p10", "FAKE_USBDISK_AT": "0",
             "FAKE_BLKID_SDA": PEN, "FAKE_BLKID_SDA1": "", "FAKE_BLKID_EMMC": EMMC}
        e.update(env)
        p = subprocess.run(shell + ["-c", HARNESS], env=e, capture_output=True, text=True, timeout=60)
        mounts = open(os.path.join(t, "mounts")).read() if os.path.exists(os.path.join(t, "mounts")) else ""
        logf = os.path.join(t, "run/root-choice.log")
        log = open(logf).read() if os.path.exists(logf) else ""
        return (p.stdout + p.stderr).replace(t, "<T>"), mounts.replace(t, "<T>"), log.replace(t, "<T>")
    finally:
        shutil.rmtree(t)


# How long the initramfs waits for a pen drive, to the second.
@unittest.skipUnless(SHELLS, "no busybox ash or dash on the laptop")
class TestPenWait(unittest.TestCase):
    # Run one case in every shell, require the same output, return it.
    def each(self, **env):
        outs = [run(s, **dict(env)) for s in SHELLS]
        for o in outs[1:]:
            self.assertEqual(o[0], outs[0][0], "shells differ")
        return outs[0]

    def test_defaults(self):
        s = read("initramfs", "root-choice.sh")
        self.assertIn("PEN_QUICK=${PEN_QUICK:-5}", s)
        self.assertIn("PEN_WAIT=${PEN_WAIT:-30}", s)
        self.assertIn("EMMC_WAIT=${EMMC_WAIT:-10}", s)
        self.assertIn("PEN_FALLBACK_WAIT=${PEN_FALLBACK_WAIT:-30}", s)

    # --- pen drive plugged in
    def test_plugged_with_override(self):
        out, mounts, log = self.each(FAKE_OVERRIDE="1")
        self.assertIn("ORDER=[pen] AT=0", out)
        self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda AT=0", out)
        self.assertNotIn("mmcblk1p10", mounts)
        self.assertIn("MOUNT@0 ro,noload /dev/sda", mounts)

    def test_plugged_with_override_slow_drive(self):
        # USB disk enumerates at 3 s, its LABEL=rootfs shows up only at 12 s
        # (past the 5 s quick look): the override is still found
        out, mounts, log = self.each(FAKE_OVERRIDE="1", FAKE_BLK="/dev/mmcblk1p10",
                                     FAKE_USBDISK_AT="3", FAKE_LATE_BLK="/dev/sda", FAKE_LATE_AT="12")
        self.assertIn("ORDER=[pen] AT=12", out)
        self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda", out)
        self.assertNotIn("mmcblk1p10", mounts)

    def test_plugged_slow_drive_seen_only_as_sdX(self):
        # no class-08 interface visible, but /sys/block/sdb exists: counts as a USB disk
        out, mounts, log = self.each(FAKE_OVERRIDE="1", FAKE_BLK="/dev/mmcblk1p10", FAKE_USBDISK_AT="",
                                     SYS_BLOCK="sdb", FAKE_LATE_BLK="/dev/sda", FAKE_LATE_AT="20")
        self.assertIn("ORDER=[pen] AT=20", out)

    def test_plugged_without_override(self):
        out, mounts, log = self.each()
        self.assertIn("ORDER=[emmc pen] AT=0", out)
        self.assertIn("RESULT=ok KIND=emmc DEV=/dev/mmcblk1p10 AT=0", out)
        self.assertIn("no /rk3188-boot-from-pen", log)

    def test_usb_disk_without_rootfs_label_boots_emmc_after_30s(self):
        # some other stick: waited for the full 30 s, then the eMMC (safe default)
        out, mounts, log = self.each(FAKE_BLK="/dev/sda /dev/mmcblk1p10", FAKE_BLKID_SDA='LABEL="STICK" TYPE="vfat"')
        self.assertIn("ORDER=[emmc pen] AT=30", out)
        self.assertIn("RESULT=ok KIND=emmc", out)
        self.assertIn("a USB disk is there, but no LABEL=rootfs after 30 s", log)
        self.assertNotIn("/dev/sda", mounts)

    def test_override_look_fails_boots_emmc(self):
        out, mounts, log = self.each(FAKE_MOUNT_FAIL="/dev/sda")
        self.assertIn("RESULT=ok KIND=emmc", out)
        self.assertIn("treated as absent", log)

    # --- pen drive unplugged
    def test_unplugged_boots_emmc_after_5s(self):
        out, mounts, log = self.each(FAKE_BLK="/dev/mmcblk1p10", FAKE_USBDISK_AT="")
        self.assertIn("ORDER=[emmc pen] AT=5", out)
        self.assertIn("RESULT=ok KIND=emmc DEV=/dev/mmcblk1p10 AT=5", out)
        self.assertIn("no USB disk at all after 5 s (unplugged)", log)
        self.assertNotIn("fallback wait", log)

    # --- eMMC broken
    def test_emmc_broken_pen_present(self):
        for broken in ({"FAKE_FSCK_FAIL": "/dev/mmcblk1p10"},
                       {"FAKE_MOUNT_FAIL": "/dev/mmcblk1p10"},
                       {"FAKE_NOINIT": "/dev/mmcblk1p10"}):
            with self.subTest(**broken):
                out, mounts, log = self.each(**broken)
                self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda AT=0", out)  # no extra wait
                self.assertIn("falling back from emmc", log)

    def test_emmc_broken_no_pen(self):
        out, mounts, log = self.each(FAKE_BLK="/dev/mmcblk1p10", FAKE_USBDISK_AT="",
                                     FAKE_FSCK_FAIL="/dev/mmcblk1p10")
        self.assertIn("ORDER=[emmc pen] AT=5", out)
        self.assertIn("RESULT=none AT=35", out)  # 5 s look + 30 s fallback wait
        self.assertIn("no pen drive (LABEL=rootfs) after the 30 s fallback wait", log)
        self.assertNotIn("-o ro /dev/mmcblk1p10", mounts)

    def test_emmc_broken_pen_too_slow_for_first_look(self):
        # no USB disk at all within 5 s; the pen appears at 9 s; the eMMC
        # fails; the fallback wait finds the pen drive
        out, mounts, log = self.each(FAKE_BLK="/dev/mmcblk1p10", FAKE_USBDISK_AT="",
                                     FAKE_LATE_BLK="/dev/sda", FAKE_LATE_AT="9",
                                     FAKE_NOINIT="/dev/mmcblk1p10")
        self.assertIn("ORDER=[emmc pen] AT=5", out)
        self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda AT=9", out)
        self.assertIn("found after 4 s of the fallback wait", log)
        self.assertIn("USBCAP /dev/sda", out)

    def test_no_emmc_slow_pen(self):
        # no eMMC root at all: 5 s look + 10 s eMMC wait, pen at 25 s via the fallback
        out, mounts, log = self.each(FAKE_BLK="", FAKE_USBDISK_AT="",
                                     FAKE_LATE_BLK="/dev/sda", FAKE_LATE_AT="25")
        self.assertIn("ORDER=[pen] AT=15", out)
        self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda AT=25", out)

    def test_nothing_at_all(self):
        out, mounts, log = self.each(FAKE_BLK="", FAKE_USBDISK_AT="")
        self.assertIn("ORDER=[pen] AT=15", out)
        self.assertIn("RESULT=none AT=45", out)
        self.assertEqual(mounts, "")

    def test_override_never_writes_and_emmc_untouched_with_override(self):
        out, mounts, log = self.each(FAKE_OVERRIDE="1", FAKE_FSCK_FAIL="/dev/mmcblk1p10")
        self.assertIn("KIND=pen", out)
        for line in mounts.splitlines():
            if line.startswith("MOUNT"):
                self.assertTrue(" ro" in line, line)


# The end of /init with the new wait; no new eMMC writes.
class TestInitWiring(unittest.TestCase):
    def test_final_branch(self):
        init = read("initramfs", "init")
        self.assertIn('elif [ -z "$EMMC" ] && [ -z "$PEN" ]; then', init)
        self.assertIn("elif mount_chosen_root; then", init)
        self.assertNotIn('elif [ -z "$ROOT_ORDER" ]; then', init)
        # the diagnosis comes after mount_chosen_root has had its fallback wait
        self.assertLess(init.index("elif mount_chosen_root; then"), init.index("NO root filesystem found"))

    def test_no_new_writes(self):
        s = read("initramfs", "root-choice.sh")
        self.assertNotRegex(s, r"\b(dd|mkfs|wipefs|fdisk|sfdisk|parted)\b")
        mounts = [l for l in s.splitlines() if "rc_mount -t" in l]
        self.assertTrue(mounts)
        for l in mounts:
            self.assertRegex(l, r"-o ro(,noload)? ", l)


# Text of the one kernel patch whose file name starts with prefix.
def patch(prefix):
    d = os.path.join(ROOT, "kernel", "patches")
    n = [x for x in os.listdir(d) if x.startswith(prefix)]
    assert len(n) == 1, n
    return open(os.path.join(d, n[0])).read()


# The lines a patch adds, without the leading '+'.
def added(p):
    return "\n".join(l[1:] for l in p.splitlines() if l.startswith("+") and not l.startswith("+++"))


# Kernel patches 0024 (PWREN before CMD0) and 0025 (guard message).
class TestPatches(unittest.TestCase):
    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        # test 18 had 0001-0025; later builds add on top
        self.assertEqual([n[:4] for n in names][:25], ["%04d" % i for i in range(1, 26)])

    def test_0024_pwren(self):
        p = patch("0024-")
        a = added(p)
        self.assertIn("+++ b/drivers/clk/rockchip/clk-rk3188.c", p)
        self.assertNotIn("block.c", p)
        self.assertIn("static int restart_emmc_pwren = 1;", a)
        self.assertIn("module_param(restart_emmc_pwren, int, 0644);", a)
        self.assertIn("writel(pwren | 1, kiui_emmc + 0x04);", a)
        self.assertIn('kiui_log("M1p PWREN %08x -> %08x', a)
        # PWREN before the card clock and the CMD0, inside the de-init
        src = os.path.join(ROOT, "src", "linux-6.18.66", "drivers", "clk", "rockchip", "clk-rk3188.c")
        f = open(src).read() if os.path.exists(src) else ""
        if "restart_emmc_pwren" in f:  # the patched tree of the build
            body = f[f.index("static void rk3188_emmc_deinit(void)"):]
            self.assertLess(body.index("M1p PWREN"), body.index("card clock must run"))
            self.assertLess(body.index("card clock must run"), body.index("0xf0f0f0f0"))
            self.assertLess(body.index("rk3188_emmc_clocks_on();"), body.index("M1p PWREN"))

    def test_0025_message_after_disk_name(self):
        p = patch("0025-")
        self.assertIn("+++ b/drivers/mmc/core/block.c", p)
        rem = [l for l in p.splitlines() if l.startswith("-") and not l.startswith("---")]
        add = [l for l in p.splitlines() if l.startswith("+") and not l.startswith("+++")]
        msg = [l for l in rem if "kiui_force_ro: read-only except" in l]
        self.assertEqual(len(msg), 1)
        self.assertIn("+" + msg[0][1:], add)  # same message, moved
        # only the message moved: no guard logic touched
        code = [l for l in add if l[1:].strip() and not l[1:].strip().startswith(("/*", "*"))]
        self.assertEqual(len(code), 4)
        self.assertNotIn("kiui_write_allowed", p)
        self.assertNotIn("read_only =", p)
        self.assertIn("cap_str, md->read_only ? \" (ro)\" : \"\");\n+\t/*", p)

    def test_guards_unchanged(self):
        if not have_rev("f44f56d"):
            self.skipTest("commit f44f56d not in this clone (published history has other ids)")
        # 0020/0023 are as in test 16/17: committed at f44f56d (test 17)
        for n in ("0020-", "0023-"):
            r = subprocess.run(["git", "-C", ROOT, "diff", "--quiet", "f44f56d", "--", "kernel/patches/"
                                + [x for x in os.listdir(os.path.join(ROOT, "kernel", "patches")) if x.startswith(n)][0]])
            self.assertEqual(r.returncode, 0, n)


# The committed test-18 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG18), "test-18 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_the_release_changed(self):
        a, b = config(CFG17), config(CFG18)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})
        self.assertEqual(b["CONFIG_LOCALVERSION"], '"-kiui-test18"')


# The version strings (os-release, config fragment, QEMU tag) name test 18.
class TestVersions(unittest.TestCase):
    def test_names(self):
        o = read("initramfs", "os-release")
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 18)
        if os.path.exists(CFG18):
            self.assertIn('CONFIG_LOCALVERSION="-kiui-test18"', read("kernel", "config-6.18.66-kiui-test18"))


# The built out/test18 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T18), "out/test18 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test18", read("out", "test18", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test18/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
