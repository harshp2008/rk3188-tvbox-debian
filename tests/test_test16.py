#!/usr/bin/env python3
"""Test 16 = eMMC migration test 3: the eMMC's partitions from the vendor
loader table on the kernel command line (blkdevparts, no table on the card),
all read-only except "emmcroot" (= the loader's "user" region), which is
the only partition the mmc layer lets through (patch 0023). Laptop only."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test4 import config  # noqa: E402
from test_test9 import added, patch, read  # noqa: E402

CFG15 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test15")
CFG16 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test16")
T16 = os.path.join(ROOT, "out", "test16")
CAP = 15140864  # eMMC user area, sectors (vendor log and test 15)


# A blkdevparts size such as 4M, in 512-byte sectors.
def unit(v):
    n, u = int(v[:-1]), v[-1]
    return n * {"K": 2, "M": 2048, "G": 2048 * 1024}[u]


# The eMMC partitions on the built-in kernel command line.
def cmdline_parts():
    frag = read("kernel", "rk3188-kiui.config")
    m = re.search(r'^CONFIG_CMDLINE="[^"]*blkdevparts=mmcblk1:([^ "]+)', frag, re.M)
    assert m
    out = []
    for p in m.group(1).split(","):
        mm = re.fullmatch(r"(-|\d+[KMG])@(\d+[KMG])\((\w+)\)(ro)?", p)
        assert mm, p
        size, off, name, ro = mm.groups()
        start = unit(off)
        out.append((name, start, CAP - start if size == "-" else unit(size), bool(ro)))
    return out


# The eMMC partitions of the vendor table (data/cmdline.txt).
def vendor_parts():
    cl = read("data", "cmdline.txt")
    out = []
    for size, off, name in re.findall(r"(-|0x[0-9a-f]+)@(0x[0-9a-f]+)\((\w+)\)", cl):
        start = int(off, 16) + 0x2000
        out.append((name, start, CAP - start if size == "-" else int(size, 16)))
    return out


# The command-line partitions match the vendor table; only emmcroot is writable.
class TestLayout(unittest.TestCase):
    def test_matches_vendor_table(self):
        got = cmdline_parts()
        want = vendor_parts()
        self.assertEqual(len(got), len(want))
        for (gn, gs, gz, gro), (vn, vs, vz) in zip(got, want):
            self.assertEqual((gs, gz), (vs, vz), gn)
            if vn == "user":
                self.assertEqual(gn, "emmcroot")
                self.assertFalse(gro)
            else:
                self.assertEqual(gn, vn)
                self.assertTrue(gro, gn)

    def test_loader_area_not_a_partition(self):
        self.assertEqual(min(s for _, s, _, _ in cmdline_parts()), 0x4000)

    def test_only_emmcroot_writable_and_after_floor(self):
        rw = [p for p in cmdline_parts() if not p[3]]
        self.assertEqual([p[0] for p in rw], ["emmcroot"])
        self.assertEqual(rw[0][1], 0x584000)
        self.assertEqual(rw[0][2], 0x8ec800)

    def test_minors(self):
        n = len(cmdline_parts())
        m = int(re.search(r"^CONFIG_MMC_BLOCK_MINORS=(\d+)", read("kernel", "rk3188-kiui.config"), re.M).group(1))
        self.assertGreater(m - 1, n)


# Kernel patch 0023: writes pass only to the emmcroot partition.
class TestPatch0023(unittest.TestCase):
    def setUp(self):
        self.p = patch("0023-")
        self.a = added(self.p)

    def test_order_and_count(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual([n[:4] for n in names][:23], ["%04d" % i for i in range(1, 24)])

    def test_params_fixed_at_boot(self):
        self.assertIn('static char *kiui_rw_part = "emmcroot";', self.a)
        self.assertIn("module_param(kiui_rw_part, charp, 0444);", self.a)
        self.assertIn("static unsigned long kiui_rw_min_sector = 0x584000;", self.a)
        self.assertIn("module_param(kiui_rw_min_sector, ulong, 0444);", self.a)

    def test_every_bio_checked(self):
        a = self.a
        self.assertIn("__rq_for_each_bio(bio, req) {", a)
        for x in ("!bdev_is_partition(b)", "strcmp(b->bd_meta_info->volname, kiui_rw_part)",
                  "end > b->bd_start_sect + bdev_nr_sectors(b)", "pos < kiui_rw_min_sector",
                  "md->area_type != MMC_BLK_DATA_AREA_MAIN"):
            self.assertIn(x, a)

    def test_only_write_can_pass(self):
        self.assertIn(" \t\tcase REQ_OP_WRITE:\n+\t\t\tif (kiui_write_allowed(md, req))\n+\t\t\t\tbreak;\n+\t\t\tfallthrough;\n \t\tcase REQ_OP_DISCARD:", self.p)

    def test_boot_areas_stay_ro_and_no_discard(self):
        self.assertIn("(kiui_ro(card) && area_type != MMC_BLK_DATA_AREA_MAIN);", self.a)
        self.assertIn("if (mmc_card_can_erase(card) && !mmc_blk_kiui_ro(card))", self.a)

    def test_earlier_guards_kept(self):
        a20 = added(patch("0020-"))
        for x in ("MMC_DRV_OP_IOCTL ||", "MMC_DRV_OP_BOOT_WP))", "module_param(kiui_force_ro, bool, 0444);"):
            self.assertIn(x, a20)
        self.assertIn("rk3188_emmc_clocks_on();", added(patch("0021-")))
        self.assertIn("static unsigned int kiui_cmd1_arg = 0x40300000;", added(patch("0022-")))


# The committed test-16 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG16), "test-16 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_changes_vs_test15(self):
        a, b = config(CFG15), config(CFG16)
        self.assertEqual({k for k in set(a) | set(b) if a.get(k) != b.get(k)},
                         {"CONFIG_LOCALVERSION", "CONFIG_CMDLINE", "CONFIG_MMC_BLOCK_MINORS",
                          "CONFIG_CMDLINE_PARTITION"})
        bp = open(os.path.join(ROOT, "build", "blkdevparts.txt")).read().strip() if os.path.exists(
            os.path.join(ROOT, "build", "blkdevparts.txt")) else None
        self.assertTrue(b["CONFIG_CMDLINE"].startswith(a["CONFIG_CMDLINE"][:-1] + " blkdevparts=mmcblk1:"))
        if bp:
            self.assertEqual(b["CONFIG_CMDLINE"], a["CONFIG_CMDLINE"][:-1] + " " + bp + '"')
        self.assertEqual(b["CONFIG_MMC_BLOCK_MINORS"], "16")


# The version strings (os-release, config fragment, QEMU tag) name test 16.
class TestVersions(unittest.TestCase):
    def test_names(self):
        o = read("initramfs", "os-release")
        self.assertGreaterEqual(int(re.search(r'VERSION="test(\d+)', o).group(1)), 16)


# The built out/test16 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T16), "out/test16 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test16", read("out", "test16", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test16/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
