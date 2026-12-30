#!/usr/bin/env python3
"""Test 17: the initramfs root choice (initramfs/root-choice.sh): eMMC
"emmcroot" first, pen-drive fallback, override file /rk3188-boot-from-pen on
the pen drive. The real script is sourced by busybox ash and dash on the
laptop with stub devices; nothing touches a real disk. Plus build checks."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test4 import config  # noqa: E402
from test_test9 import read  # noqa: E402

SCRIPT = os.path.join(ROOT, "initramfs", "root-choice.sh")
CFG16 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test16")
CFG17 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test17")
T17 = os.path.join(ROOT, "out", "test17")
SHELLS = [s for s in (["busybox", "ash"], ["dash"]) if shutil.which(s[0])]

HARNESS = r'''
say() { echo "[init] $*"; }
tick() { :; }
stay_requested() { return 1; }
usb_cap() { echo "USBCAP $1"; }
. "$SCRIPT"
# stubs over the script's helpers
rc_is_blk() { case " $FAKE_BLK " in *" $1 "*) return 0 ;; esac; return 1; }
rc_blkid() { case "$1" in
	/dev/sda) echo "$FAKE_BLKID_SDA" ;; /dev/sda1) echo "$FAKE_BLKID_SDA1" ;;
	/dev/mmcblk1p10) echo "$FAKE_BLKID_EMMC" ;; esac; }
rc_mount() {
	echo "MOUNT $*" >> "$T/mounts"
	opts="" dev="" dir=""
	while [ $# -gt 0 ]; do
		case "$1" in -t) shift ;; -o) opts=$2; shift ;; *) if [ -z "$dev" ]; then dev=$1; else dir=$1; fi ;; esac
		shift
	done
	case " $FAKE_MOUNT_FAIL " in *" $dev "*) return 32 ;; esac
	mkdir -p "$dir"; echo "$dev" > "$T/mounted.$(echo "$dir" | tr / _)"
	case "$dir" in *pencheck) [ "$FAKE_OVERRIDE" = 1 ] && : > "$dir/rk3188-boot-from-pen" ;; esac
	return 0
}
rc_umount() { echo "UMOUNT $1" >> "$T/mounts"; rm -f "$1/rk3188-boot-from-pen" "$T/mounted.$(echo "$1" | tr / _)"; }
check_rootfs() { case " $FAKE_FSCK_FAIL " in *" $1 "*) return 1 ;; esac; echo "FSCK $1"; return 0; }
finish_image() { return 0; }
has_init() { d=$(cat "$T/mounted.$(echo "$R" | tr / _)" 2>/dev/null); case " $FAKE_NOINIT " in *" $d "*) return 1 ;; esac; return 0; }
choose_root_order
echo "ORDER=[$ROOT_ORDER]"
if [ -n "$ROOT_ORDER" ] && mount_chosen_root; then echo "RESULT=ok KIND=$ROOT_KIND DEV=$ROOTDEV"; else echo "RESULT=none"; fi
cat "$RC_RUN/root-choice" 2>/dev/null
'''

PEN = 'LABEL="rootfs" UUID="83019e23" TYPE="ext4"'
EMMC = 'LABEL="emmcroot" UUID="b7edd070" TYPE="ext4"'


# Source root-choice.sh in shell with stub devices; (output, mounts, log).
def run(shell, **env):
    t = tempfile.mkdtemp(dir=os.path.join(ROOT, "build"))
    try:
        os.makedirs(os.path.join(t, "sys/class/block/mmcblk1p10"))
        with open(os.path.join(t, "sys/class/block/mmcblk1p10/uevent"), "w") as f:
            f.write("MAJOR=179\nMINOR=10\nDEVNAME=mmcblk1p10\nDEVTYPE=partition\n"
                    "PARTNAME=%s\n" % env.pop("PARTNAME", "emmcroot"))
        e = {"PATH": os.environ["PATH"], "SCRIPT": SCRIPT, "T": t,
             "RC_SYS": t + "/sys", "RC_RUN": t + "/run", "R": t + "/newroot",
             "PEN_WAIT": "2", "EMMC_WAIT": "2", "PEN_QUICK": "1", "PEN_FALLBACK_WAIT": "2",
             "FAKE_BLK": "/dev/sda /dev/mmcblk1p10", "FAKE_BLKID_SDA": PEN,
             "FAKE_BLKID_SDA1": "", "FAKE_BLKID_EMMC": EMMC}
        e.update(env)
        p = subprocess.run(shell + ["-c", HARNESS], env=e, capture_output=True, text=True, timeout=30)
        mounts = open(os.path.join(t, "mounts")).read() if os.path.exists(os.path.join(t, "mounts")) else ""
        log = open(os.path.join(t, "run/root-choice.log")).read() if os.path.exists(os.path.join(t, "run/root-choice.log")) else ""
        return (p.stdout + p.stderr).replace(t, "<T>"), mounts.replace(t, "<T>"), log.replace(t, "<T>")
    finally:
        shutil.rmtree(t)


# Which root the initramfs picks: eMMC, pen drive or override file.
@unittest.skipUnless(SHELLS, "no busybox ash or dash on the laptop")
class TestRootChoice(unittest.TestCase):
    # Run one case in every shell, require the same output, return it.
    def each(self, **env):
        outs = [run(s, **dict(env)) for s in SHELLS]
        for o in outs[1:]:
            self.assertEqual(o[0], outs[0][0], "shells differ")
        return outs[0]

    def test_emmc_first_when_no_override(self):
        out, mounts, log = self.each()
        self.assertIn("ORDER=[emmc pen]", out)
        self.assertIn("RESULT=ok KIND=emmc DEV=/dev/mmcblk1p10", out)
        self.assertIn("root=emmc dev=/dev/mmcblk1p10", out)
        self.assertIn("MOUNT -t ext4 -o ro,noload /dev/sda", mounts)  # override check
        self.assertIn("MOUNT -t ext4 -o ro /dev/mmcblk1p10", mounts)
        self.assertNotIn("USBCAP", out)  # pen cap only when the pen is used
        self.assertIn("no /rk3188-boot-from-pen", log)

    def test_override_boots_pen_and_skips_emmc(self):
        out, mounts, log = self.each(FAKE_OVERRIDE="1")
        self.assertIn("ORDER=[pen]", out)
        self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda", out)
        self.assertIn("USBCAP /dev/sda", out)
        self.assertNotIn("mmcblk1p10", mounts)
        self.assertIn("override /rk3188-boot-from-pen found", log)

    def test_emmc_fsck_errors_fall_back_to_pen(self):
        out, mounts, log = self.each(FAKE_FSCK_FAIL="/dev/mmcblk1p10")
        self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda", out)
        self.assertNotIn("-o ro /dev/mmcblk1p10", mounts)  # never mounted
        self.assertIn("e2fsck left errors", log)
        self.assertIn("falling back from emmc", log)

    def test_emmc_mount_failure_falls_back(self):
        out, mounts, log = self.each(FAKE_MOUNT_FAIL="/dev/mmcblk1p10")
        self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda", out)
        self.assertIn("read-only mount failed", log)

    def test_emmc_without_init_is_unmounted_then_pen(self):
        out, mounts, log = self.each(FAKE_NOINIT="/dev/mmcblk1p10")
        self.assertIn("RESULT=ok KIND=pen DEV=/dev/sda", out)
        i = mounts.index("-o ro /dev/mmcblk1p10")
        self.assertIn("UMOUNT", mounts[i:])
        self.assertIn("no /sbin/init", log)

    def test_no_pen_emmc_only(self):
        # test 18: "pen" stays last in the order (waited for only on fallback)
        out, mounts, log = self.each(FAKE_BLK="/dev/mmcblk1p10")
        self.assertIn("ORDER=[emmc pen]", out)
        self.assertIn("RESULT=ok KIND=emmc", out)
        self.assertIn("no pen drive", log)

    def test_nothing(self):
        # test 18: order "pen" (fallback wait), still nothing booted
        out, mounts, log = self.each(FAKE_BLK="")
        self.assertIn("ORDER=[pen]", out)
        self.assertIn("RESULT=none", out)

    def test_emmc_needs_partition_name(self):
        out, mounts, log = self.each(PARTNAME="user")
        self.assertIn("ORDER=[pen]", out)
        self.assertNotIn("mmcblk1p10", mounts)

    def test_emmc_needs_label(self):
        out, mounts, log = self.each(FAKE_BLKID_EMMC='LABEL="ROCKCHIPS" TYPE="vfat"')
        self.assertIn("ORDER=[pen]", out)
        self.assertNotIn("mmcblk1p10", mounts)

    def test_pen_label_rootfs_on_emmc_is_ignored(self):
        # two filesystems labelled rootfs: the eMMC one is never taken as the pen
        out, mounts, log = self.each(FAKE_BLKID_EMMC='LABEL="rootfs" TYPE="ext4"')
        self.assertIn("ORDER=[pen]", out)
        self.assertIn("KIND=pen DEV=/dev/sda", out)

    def test_override_check_mount_failure_means_no_override(self):
        out, mounts, log = self.each(FAKE_MOUNT_FAIL="/dev/sda")
        self.assertIn("ORDER=[emmc pen]", out)
        self.assertIn("KIND=emmc", out)
        self.assertIn("treated as absent", log)

    def test_pen_on_sda1(self):
        out, mounts, log = self.each(FAKE_BLK="/dev/sda /dev/sda1 /dev/mmcblk1p10",
                                     FAKE_BLKID_SDA='PTTYPE="dos"', FAKE_BLKID_SDA1=PEN,
                                     FAKE_OVERRIDE="1")
        self.assertIn("KIND=pen DEV=/dev/sda1", out)

    def test_both_fail(self):
        out, mounts, log = self.each(FAKE_FSCK_FAIL="/dev/mmcblk1p10 /dev/sda")
        self.assertIn("RESULT=none", out)


# /init sources root-choice.sh and the initramfs packs it.
class TestWiring(unittest.TestCase):
    def test_init_sources_it_and_list_packs_it(self):
        init = read("initramfs", "init")
        self.assertIn(". /etc/rk3188/root-choice.sh", init)
        self.assertIn("choose_root_order", init)
        self.assertIn("elif mount_chosen_root; then", init)
        self.assertNotIn("find_rootfs", init)
        mk = read("tools", "make-initramfs.sh")
        self.assertIn('echo "file /etc/rk3188/root-choice.sh $REPO/initramfs/root-choice.sh 644 0 0"', mk)
        self.assertIn('sh -n "$REPO/initramfs/root-choice.sh"', mk)

    def test_pen_override_is_read_only(self):
        s = read("initramfs", "root-choice.sh")
        self.assertIn('rc_mount -t ext4 -o ro,noload "$1" "$m"', s)

    def test_no_kernel_source_change(self):
        # test 17 itself had 23 patches; test 18 adds 0024/0025 on top
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:23], ["%04d" % i for i in range(1, 24)])


# The committed test-17 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG17), "test-17 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_the_release_changed(self):
        a, b = config(CFG16), config(CFG17)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)}, {"CONFIG_LOCALVERSION"})


# The version strings (os-release, config fragment, QEMU tag) name test 17.
class TestVersions(unittest.TestCase):
    def test_names(self):
        o = read("initramfs", "os-release")
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 17)
        if os.path.exists(CFG17):
            self.assertIn('CONFIG_LOCALVERSION="-kiui-test17"', read("kernel", "config-6.18.66-kiui-test17"))


# The built out/test17 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T17), "out/test17 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test17", read("out", "test17", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test17/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
