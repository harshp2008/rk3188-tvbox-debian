# SPDX-License-Identifier: MIT
"""tools/safe/: doctor never writes, the backup reads twice and refuses a
mismatch, the flasher refuses without a verified backup / with a wrong image
or layout and only ever writes the boot range. Runs against
tests/fake_rkflashtool.py (a small disk file), never a real box."""
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tools", "safe"))
import rkimg  # noqa: E402
import rksafe  # noqa: E402

FW = 0x20
TOTAL = 0x400
BOOT_OFF, BOOT_CNT = 0x40, 0x100
PARAM = ("FIRMWARE_VER:4.1.1\nMACHINE_MODEL:KIUI-3188\nMACHINE_ID:007\nMACHINE: 3066\n"
         "KERNEL_IMG: 0x60408000\nATAG: 0x60000800\n"
         "CMDLINE:console=ttyFIQ0 mtdparts=rk29xxnand:0x00000020@0x00000020(misc),"
         "0x%08x@0x%08x(boot),-@0x00000140(user)" % (BOOT_CNT, BOOT_OFF))
BOARD_CONF = """BOARD_NAME=test board
USB_ID=2207:310b
FW_PART_OFFSET=0x%x
EMMC_SECTORS=0x%x
BOOT_NAME=boot
BOOT_OFFSET=0x%x
BOOT_SECTORS=0x%x
""" % (FW, TOTAL, BOOT_OFF, BOOT_CNT)


# A raw Rockchip PARM block (magic, length, text, CRC).
def parm_block(text):
    t = text.encode()
    return b"PARM" + struct.pack("<I", len(t)) + t + struct.pack("<I", rkimg.rkcrc32(t))


# A small boot image that passes the flasher's checks.
def boot_image(tag=b"A"):
    return rkimg.build_android(kernel=tag * 3000, ramdisk=b"R" * 100, partition_size=BOOT_CNT * 512, margin=0,
                               meta={"page_size": 2048})


# A fake box (eMMC file, rkflashtool and lsusb stand-ins) for tools/safe.
class SafeToolsBase(unittest.TestCase):
    def setUp(self):
        os.makedirs(os.path.join(ROOT, "build"), exist_ok=True)
        self.tmp = tempfile.mkdtemp(dir=os.path.join(ROOT, "build"), prefix="safetest.")
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        for n in ("rkflashtool", "lsusb"):
            shutil.copy(os.path.join(ROOT, "tests", "fake_rkflashtool.py"), os.path.join(self.bin, n))
            os.chmod(os.path.join(self.bin, n), 0o755)
        self.board = os.path.join(self.tmp, "board")
        os.makedirs(self.board)
        with open(os.path.join(self.board, "board.conf"), "w") as f:
            f.write(BOARD_CONF)
        with open(os.path.join(self.board, "parameter.txt"), "w") as f:
            f.write(PARAM)
        shutil.copy(os.path.join(ROOT, "boards", "kaiboer-kiui-3188", "loader-banner.txt"), self.board)
        self.disk = os.path.join(self.tmp, "disk.img")
        self.write_disk(PARAM)
        self.log = os.path.join(self.tmp, "rk.log")
        self.env = dict(os.environ, FAKE_RK_DISK=self.disk, FAKE_RK_FWOFF=hex(FW), FAKE_RK_LOG=self.log,
                        RKFLASHTOOL=os.path.join(self.bin, "rkflashtool"), LSUSB=os.path.join(self.bin, "lsusb"))

    def tearDown(self):
        shutil.rmtree(self.tmp)

    # Fill the fake eMMC with random data and the given parameter text.
    def write_disk(self, param):
        data = bytearray(os.urandom(TOTAL * 512))
        pb = parm_block(param)
        data[FW * 512:FW * 512 + len(pb)] = pb
        with open(self.disk, "wb") as f:
            f.write(data)

    # The whole fake eMMC.
    def disk_bytes(self):
        with open(self.disk, "rb") as f:
            return f.read()

    # Run a tools/safe script on the fake box; (exit code, output).
    def run_tool(self, tool, *args, env=None):
        p = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "safe", tool), "--board", self.board]
                           + list(args), env=env or self.env, capture_output=True, text=True, cwd=ROOT)
        return p.returncode, p.stdout + p.stderr

    # The rkflashtool commands the fake saw, in order.
    def commands(self):
        if not os.path.exists(self.log):
            return []
        return [l.split()[0] for l in open(self.log) if l.strip()]

    # Back up the fake eMMC, optionally corrupting read number flip.
    def make_backup(self, flip=None):
        env = dict(self.env)
        if flip:
            env["FAKE_RK_FLIP_READ"] = str(flip)
        out = os.path.join(self.tmp, "backup")
        rc, o = self.run_tool("emmc-backup.py", "--via", "loader", "--out", out, env=env)
        return rc, o, out


# doctor.py reads only, and reports a board that differs.
class TestDoctor(SafeToolsBase):
    def test_matching_box_read_only(self):
        rc, o = self.run_tool("doctor.py")
        self.assertEqual(rc, 0, o)
        self.assertIn("RESULT: matches", o)
        self.assertEqual(set(self.commands()), {"v", "r"})

    def test_different_layout_reported(self):
        self.write_disk(PARAM.replace("0x%08x@0x%08x(boot)" % (BOOT_CNT, BOOT_OFF),
                                      "0x%08x@0x%08x(boot)" % (BOOT_CNT, 0x50)))
        rc, o = self.run_tool("doctor.py")
        self.assertEqual(rc, 3, o)
        self.assertRegex(o, r"\n  boot +DIFFERS")
        self.assertNotIn("w", self.commands())

    def test_bad_crc(self):
        d = bytearray(self.disk_bytes())
        d[FW * 512 + 20] ^= 1
        open(self.disk, "wb").write(d)
        rc, o = self.run_tool("doctor.py")
        self.assertNotEqual(rc, 0)
        self.assertIn("CRC", o)

    def test_no_usb(self):
        env = dict(self.env, FAKE_RK_NO_USB="1")
        rc, o = self.run_tool("doctor.py", env=env)
        self.assertEqual(rc, 1, o)
        self.assertEqual(self.commands(), [])

    def test_real_board_offline(self):
        """The real board files with the real loader banner (test 20 serial log)."""
        log = os.path.join(ROOT, "data", "serial-test23-test20kernel-uart2.log")
        pf = os.path.join(self.tmp, "parm.bin")
        with open(os.path.join(ROOT, "boards", "kaiboer-kiui-3188", "parameter.txt")) as f:
            open(pf, "wb").write(parm_block(f.read()))
        p = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "safe", "doctor.py"),
                            "--no-usb", "--param-file", pf] + (["--serial-log", log] if os.path.exists(log) else []),
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


# emmc-backup.py accepts a backup only if two reads match.
class TestBackup(SafeToolsBase):
    def test_two_matching_reads(self):
        rc, o, out = self.make_backup()
        self.assertEqual(rc, 0, o)
        info = json.load(open(os.path.join(out, "backup-info.json")))
        self.assertTrue(info["verified"])
        img = open(os.path.join(out, info["image"]), "rb").read()
        self.assertEqual(img, self.disk_bytes()[FW * 512:])
        self.assertEqual(info["sha256_read1"], hashlib.sha256(img).hexdigest())
        self.assertEqual(set(self.commands()), {"r"})

    def test_mismatch_refused(self):
        rc, o, out = self.make_backup(flip=3)   # read 1 = PARM, 2 = image, 3 = second pass
        self.assertEqual(rc, 2, o)
        self.assertIn("FAILED", o)
        info = json.load(open(os.path.join(out, "backup-info.json")))
        self.assertFalse(info["verified"])
        self.assertTrue(os.path.exists(os.path.join(out, info["image"] + ".MISMATCH")))
        self.assertFalse(os.path.exists(os.path.join(out, "SHA256SUMS")))


# flash-boot.py writes only the boot partition, only after its checks.
class TestFlash(SafeToolsBase):
    def setUp(self):
        super().setUp()
        self.img = os.path.join(self.tmp, "boot.img")
        open(self.img, "wb").write(boot_image())

    # Run flash-boot.py with a backup and a boot image.
    def flash(self, backup, *extra, image=None):
        return self.run_tool("flash-boot.py", "--backup", backup, image or self.img, *extra)

    def test_no_backup_refused(self):
        os.makedirs(os.path.join(self.tmp, "nobackup"))
        rc, o = self.flash(os.path.join(self.tmp, "nobackup"), "--confirm", "WRITE")
        self.assertEqual(rc, 2, o)
        self.assertNotIn("w", self.commands())

    def test_failed_backup_refused(self):
        _, _, out = self.make_backup(flip=3)
        open(self.log, "w").close()
        rc, o = self.flash(out, "--confirm", "WRITE")
        self.assertEqual(rc, 2, o)
        self.assertNotIn("w", self.commands())

    def test_tampered_backup_refused(self):
        _, _, out = self.make_backup()
        info = json.load(open(os.path.join(out, "backup-info.json")))
        with open(os.path.join(out, info["image"]), "r+b") as f:
            f.seek(4096)
            f.write(b"X")
        rc, o = self.flash(out, "--confirm", "WRITE")
        self.assertEqual(rc, 2, o)
        self.assertIn("no longer matches", o)
        self.assertNotIn("w", self.commands())

    def test_bad_image_refused(self):
        _, _, out = self.make_backup()
        bad = bytearray(boot_image())
        bad[576] ^= 1          # inside the id field of the header
        open(self.img, "wb").write(bad)
        rc, o = self.flash(out, "--confirm", "WRITE")
        self.assertEqual(rc, 2, o)
        self.assertNotIn("w", self.commands())

    def test_layout_mismatch_refused(self):
        _, _, out = self.make_backup()
        board_conf = BOARD_CONF.replace("BOOT_OFFSET=0x%x" % BOOT_OFF, "BOOT_OFFSET=0x%x" % 0x50)
        open(os.path.join(self.board, "board.conf"), "w").write(board_conf)
        rc, o = self.flash(out, "--confirm", "WRITE")
        self.assertEqual(rc, 2, o)
        self.assertNotIn("w", self.commands())

    def test_dry_run(self):
        _, _, out = self.make_backup()
        before = self.disk_bytes()
        rc, o = self.flash(out, "--dry-run")
        self.assertEqual(rc, 0, o)
        self.assertIn("ROLLBACK", o)
        self.assertIn("rkflashtool w 0x40 0x100 <", o)
        self.assertEqual(self.disk_bytes(), before)
        self.assertNotIn("w", self.commands())

    def test_same_image_is_a_no_op_unless_asked(self):
        _, _, out = self.make_backup()
        self.assertEqual(self.flash(out, "--confirm", "WRITE")[0], 0)
        open(self.log, "w").close()
        rc, o = self.flash(out, "--confirm", "WRITE")
        self.assertEqual(rc, 0, o)
        self.assertIn("already holds exactly this image", o)
        self.assertNotIn("w", self.commands())
        rc, o = self.flash(out, "--confirm", "WRITE", "--write-anyway")
        self.assertEqual(rc, 0, o)
        self.assertLess(o.index("ROLLBACK"), o.index("$ rkflashtool w"))
        self.assertIn("read-back sha256", o)

    def test_odd_read_sizes(self):
        """rkflashtool returns whole 16 KiB blocks; read_range trims."""
        from unittest import mock
        with mock.patch.dict(os.environ, {k: v for k, v in self.env.items() if k.startswith(("FAKE_", "RKFLASH"))}):
            rk = rksafe.Rk(allowed={"r"}, log=lambda *a: None)
            self.assertEqual(rk.read_range(0x3, 0x5), self.disk_bytes()[(FW + 3) * 512:(FW + 8) * 512])

    def test_not_confirmed(self):
        _, _, out = self.make_backup()
        before = self.disk_bytes()
        rc, o = self.flash(out, "--confirm", "no")
        self.assertEqual(rc, 1, o)
        self.assertEqual(self.disk_bytes(), before)

    def test_write_only_boot_and_rollback(self):
        _, _, out = self.make_backup()
        before = self.disk_bytes()
        rc, o = self.flash(out, "--confirm", "WRITE")
        self.assertEqual(rc, 0, o)
        self.assertIn("read-back sha256", o)
        after = self.disk_bytes()
        s, e = (FW + BOOT_OFF) * 512, (FW + BOOT_OFF + BOOT_CNT) * 512
        self.assertEqual(after[:s], before[:s])
        self.assertEqual(after[e:], before[e:])
        img = open(self.img, "rb").read()
        self.assertEqual(after[s:s + len(img)], img)
        self.assertEqual(after[s + len(img):e], b"\0" * (e - s - len(img)))   # rest of boot zeroed
        writes = [l.split() for l in open(self.log) if l.startswith("w ")]
        self.assertEqual(writes, [["w", "0x40", "0x100"]])                    # whole partition
        # the printed rollback puts the old partition back
        line = [l for l in o.splitlines() if "to what is there now" in l][0]
        pre = line.split("< ")[1].strip()
        p = subprocess.run([os.path.join(self.bin, "rkflashtool"), "w", hex(BOOT_OFF), hex(BOOT_CNT)],
                           stdin=open(pre, "rb"), env=self.env)
        self.assertEqual(p.returncode, 0)
        self.assertEqual(self.disk_bytes(), before)


# The rkflashtool allow-list in rksafe.
class TestWrapper(unittest.TestCase):
    def test_allow_list(self):
        os.environ.setdefault("RKFLASHTOOL", sys.executable)   # only needs to exist
        with self.assertRaises(rksafe.SafetyError):
            rksafe.Rk(allowed={"r", "e"})
        with self.assertRaises(rksafe.SafetyError):
            rksafe.Rk(allowed={"w"})                           # no range
        rk = rksafe.Rk(allowed={"r", "w"}, write_range=(0x8000, 0x8000), log=lambda *a: None)
        with self.assertRaises(rksafe.SafetyError):
            rk._check(["w", "0x7fff", "0x10"])
        with self.assertRaises(rksafe.SafetyError):
            rk._check(["w", "0x8000", "0x8001"])
        with self.assertRaises(rksafe.SafetyError):
            rk._check(["P"])
        rk._check(["w", "0x8000", "0x8000"])
        with self.assertRaises(rksafe.SafetyError):
            rk._check(["w", "0x8000", "0x10"])                     # not whole 16 KiB blocks
        with self.assertRaises(rksafe.SafetyError):
            rk._check(["w", "0x8010", "0x20"])
        ro = rksafe.Rk(allowed={"v", "r"}, log=lambda *a: None)
        with self.assertRaises(rksafe.SafetyError):
            ro._check(["w", "0x8000", "0x1"])

    def test_tools_never_name_forbidden_commands(self):
        """No tool passes a forbidden rkflashtool command (e, P, j, M, B, b ...)."""
        import re
        for t in ("doctor.py", "emmc-backup.py", "flash-boot.py"):
            code = open(os.path.join(ROOT, "tools", "safe", t)).read()
            for m in re.finditer(r'allowed=\{([^}]*)\}', code):
                cmds = set(re.findall(r'"(\w)"', m.group(1)))
                self.assertFalse(cmds & rksafe.NEVER_CMDS, t)
                if t != "flash-boot.py":
                    self.assertNotIn("w", cmds, t)


if __name__ == "__main__":
    unittest.main()
