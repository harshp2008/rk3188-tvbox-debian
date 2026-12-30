#!/usr/bin/env python3
"""Tests for tools/rkimg.py. Run: python3 -m unittest discover -s tests -v

The backed-up images are read from data/images/ (git-ignored copies) or, if
absent, read-only from Harsh's backup folder. Nothing is ever written there.
"""
import hashlib
import os
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import rkimg  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "tests"))
from repo_helpers import local_env  # noqa: E402

# this box's vendor partition dumps (optional, VENDOR_BACKUP_DIR in local.env)
BACKUP = local_env("VENDOR_BACKUP_DIR")

# sha256 of the backups as recorded on 2026-12-01 (docs/formats.md)
KNOWN = {
    "kernel.img": "b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293",
    "boot.img": "c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856",
    "recovery.img": "d628315c5bf513a13eb35271e973c9fdedea0706a72380143893b8062d08e499",
}


# A vendor image from data/images or the backup folder, hash-checked; skips if absent.
def load(name):
    for d in (os.path.join(ROOT, "data", "images"), BACKUP):
        if not d:
            continue
        p = os.path.join(d, name)
        if os.path.exists(p) and os.path.getsize(p) > 0:
            with open(p, "rb") as f:
                data = f.read()
            assert hashlib.sha256(data).hexdigest() == KNOWN[name], "backup %s changed!" % p
            return data
    raise unittest.SkipTest("%s not available" % name)


# The Rockchip CRC32 (as rkcrc).
class TestCrc(unittest.TestCase):
    def test_check_value(self):
        # Rockchip's polynomial is 0x04C10DB7 (NOT the standard 0x04C11DB7), so there
        # is no published check value. This pins our own value as a regression guard;
        # correctness against the real thing is test_vendor_kernel_crc below.
        self.assertEqual(rkimg.rkcrc32(b"123456789"), 0x889A9615)

    def test_vendor_kernel_crc(self):
        d = load("kernel.img")
        i = rkimg.parse_krnl(d)
        self.assertEqual(i["crc_stored"], i["crc_calc"])
        self.assertEqual(i["crc_stored"], 0xC92A62AB)


# Unpacking and repacking the vendor kernel image gives the same bytes.
class TestKrnlRoundTrip(unittest.TestCase):
    def test_byte_identical(self):
        orig = load("kernel.img")
        self.assertEqual(len(orig), rkimg.KERNEL_PARTITION_SIZE)
        i = rkimg.parse_krnl(orig)
        self.assertTrue(i["pad_all_zero"])
        self.assertEqual(i["length"], 0x79C024)
        rebuilt = rkimg.build_krnl(i["payload"], pad_to=len(orig))
        self.assertEqual(hashlib.sha256(rebuilt).hexdigest(), KNOWN["kernel.img"])
        self.assertEqual(rebuilt, orig)

    def test_cli_round_trip(self):
        orig = load("kernel.img")
        with tempfile.TemporaryDirectory(dir=os.path.join(ROOT, "build")) as t:
            src = os.path.join(t, "k.img")
            with open(src, "wb") as f:
                f.write(orig)
            self.assertEqual(rkimg.main(["unpack-krnl", src, os.path.join(t, "u")]), 0)
            out = os.path.join(t, "k2.img")
            self.assertEqual(rkimg.main(["pack-krnl", os.path.join(t, "u", "payload.bin"), out,
                                         "--pad-to", str(len(orig))]), 0)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), orig)


# rkimg refuses bad or oversized KRNL images.
class TestKrnlSafety(unittest.TestCase):
    def test_refuses_too_big(self):
        limit = rkimg.KERNEL_PARTITION_SIZE - rkimg.DEFAULT_MARGIN
        ok = b"\x55" * (limit - 12)
        rkimg.build_krnl(ok)  # exactly at the limit: allowed
        with self.assertRaises(rkimg.RkImgError):
            rkimg.build_krnl(ok + b"\x55")

    def test_refuses_pad_beyond_partition(self):
        with self.assertRaises(rkimg.RkImgError):
            rkimg.build_krnl(b"abc", pad_to=rkimg.KERNEL_PARTITION_SIZE + 512)

    def test_refuses_bad_crc(self):
        img = bytearray(rkimg.build_krnl(b"hello world" * 100, pad_to=8192))
        rkimg.verify_krnl_bytes(bytes(img))
        img[20] ^= 0x01  # corrupt payload
        with self.assertRaises(rkimg.RkImgError):
            rkimg.verify_krnl_bytes(bytes(img))

    def test_refuses_bad_magic_and_length(self):
        img = bytearray(rkimg.build_krnl(b"x" * 64))
        bad = bytearray(img); bad[0:4] = b"KRNX"
        with self.assertRaises(rkimg.RkImgError):
            rkimg.verify_krnl_bytes(bytes(bad))
        bad = bytearray(img); bad[4:8] = struct.pack("<I", 10 ** 6)
        with self.assertRaises(rkimg.RkImgError):
            rkimg.verify_krnl_bytes(bytes(bad))

    def test_refuses_dirty_padding(self):
        img = bytearray(rkimg.build_krnl(b"x" * 64, pad_to=4096))
        img[-1] = 0xFF
        with self.assertRaises(rkimg.RkImgError):
            rkimg.verify_krnl_bytes(bytes(img))


# Vendor boot and recovery images survive unpack and repack.
class TestAndroidRoundTrip(unittest.TestCase):
    def _rt(self, name):
        orig = load(name)
        h, parts = rkimg.parse_android(orig)
        # 1) reuse the original header page verbatim
        r1 = rkimg.build_android(parts["kernel"], parts["ramdisk"], parts["second"],
                                 header_page=parts["header_page"], pad_to=len(orig),
                                 partition_size=len(orig))
        self.assertEqual(r1, orig)
        # 2) regenerate the header from the parsed fields (proves the layout is understood)
        meta = {k: h[k] for k in ("kernel_addr", "ramdisk_addr", "second_addr", "tags_addr",
                                  "page_size")}
        r2 = rkimg.build_android(parts["kernel"], parts["ramdisk"], parts["second"], meta=meta,
                                 id_bytes=h["id"], pad_to=len(orig), partition_size=len(orig))
        self.assertEqual(r2, orig)
        return h, parts

    def test_boot(self):
        h, parts = self._rt("boot.img")
        self.assertEqual(h["page_size"], 16384)
        self.assertEqual(h["kernel_addr"], 0x60408000)
        self.assertEqual(h["ramdisk_addr"], 0x62000000)
        self.assertEqual(h["tags_addr"], 0x60088000)

    def test_recovery(self):
        self._rt("recovery.img")

    def test_embedded_kernel_equals_kernel_partition(self):
        k = rkimg.parse_krnl(load("kernel.img"))["payload"]
        for n in ("boot.img", "recovery.img"):
            _, parts = rkimg.parse_android(load(n))
            self.assertEqual(parts["kernel"], k, n)


class TestRockchipId(unittest.TestCase):
    """The hash the RK3188 loader checks ("SHA ERROR!" on 2026-12-01, test 2)."""

    STORED = {"boot.img": "457708c85a9690146c89233b4421eaf9e4cd3bb5",
              "recovery.img": "040c1143ac4a6f6e952487e17532674f50780785"}
    # out/plan-b/boot-planB-uart2.img as built in commit 6769a66 and flashed in
    # test 2; the box read it back identical (build/rbB-after.img) and rejected it.
    OLD_PLANB_SHA = "19ea3834483f50e04bf2c4d1c0eb50467c9174c29e060084daa7b6dc74234c84"

    def test_reproduces_vendor_ids(self):
        for name, want in self.STORED.items():
            d = load(name)
            h, p = rkimg.parse_android(d)
            self.assertEqual(h["id"].hex(), want + "00" * 12, name)
            self.assertEqual(rkimg.rk_id(d, p["kernel"], p["ramdisk"], p["second"]), h["id"], name)
            # the plain AOSP rule does not reproduce it (rejected hypothesis)
            self.assertNotEqual(rkimg.aosp_id(p["kernel"], p["ramdisk"], p["second"]), h["id"])
            rkimg.verify_android_bytes(d, partition_size=len(d))

    def test_a_unmodified_repack_is_identical(self):
        orig = load("boot.img")
        h, p = rkimg.parse_android(orig)
        meta = {k: h[k] for k in ("kernel_addr", "ramdisk_addr", "second_addr", "tags_addr",
                                  "page_size")}
        # no id given: the packer recomputes it, and must land on the vendor bytes
        r = rkimg.build_android(p["kernel"], p["ramdisk"], p["second"], meta=meta,
                                pad_to=len(orig))
        self.assertEqual(hashlib.sha256(r).hexdigest(), KNOWN["boot.img"])
        self.assertEqual(r, orig)
        with tempfile.TemporaryDirectory(dir=os.path.join(ROOT, "build")) as t:
            for k in ("kernel", "ramdisk"):
                with open(os.path.join(t, k), "wb") as f:
                    f.write(p[k])
            out = os.path.join(t, "boot.img")
            self.assertEqual(rkimg.main(["pack-android", out, "--kernel", os.path.join(t, "kernel"),
                                         "--ramdisk", os.path.join(t, "ramdisk"),
                                         "--pad-to", "0x1000000"]), 0)
            with open(out, "rb") as f:
                self.assertEqual(f.read(), orig)
            self.assertEqual(rkimg.main(["verify-android", out]), 0)

    def test_b_changed_kernel_gets_valid_id(self):
        orig = load("boot.img")
        h, p = rkimg.parse_android(orig)
        k2 = bytearray(p["kernel"]); k2[1000] ^= 0xFF; k2 += b"extra"
        r = rkimg.build_android(bytes(k2), p["ramdisk"], b"", pad_to=len(orig))
        h2, _ = rkimg.verify_android_bytes(r)
        self.assertNotEqual(h2["id"], h["id"])
        # independent recomputation, written out longhand
        s = hashlib.sha1()
        for blob in (bytes(k2), p["ramdisk"], b""):
            s.update(blob); s.update(struct.pack("<I", len(blob)))
        s.update(struct.pack("<II", 0x60088000, 16384) + b"\0" * (8 + 16 + 512))
        self.assertEqual(h2["id"], s.digest() + b"\0" * 12)
        # a stale id (the original header page with the new kernel) is refused
        bad = bytearray(r)
        bad[576:608] = h["id"]   # id field: offset 0x240, 32 bytes
        with self.assertRaises(rkimg.RkImgError):
            rkimg.verify_android_bytes(bytes(bad))
        # an explicit wrong id is refused at build time
        with self.assertRaises(rkimg.RkImgError):
            rkimg.build_android(bytes(k2), p["ramdisk"], b"", id_bytes=h["id"])

    # the test-1 plan-B image (fixed id; it booted on the box 2026-12-01),
    # committed in 147c1bb. Its kernel/ramdisk are the parts the OLD (bad)
    # image was made from, independent of whatever kernel is built now.
    TEST1_PLANB_COMMIT = "147c1bb"
    TEST1_PLANB_SHA = "d764f22783e5a2591cc6f1f8d088c69cf2268215c9316581405ecf04f1bf8041"

    # Kernel and ramdisk of the test-1 image, from git history (skips if absent).
    def test1_parts(self):
        import subprocess
        try:
            d = subprocess.run(["git", "-C", ROOT, "show",
                                self.TEST1_PLANB_COMMIT + ":out/plan-b/boot-planB-uart2.img"],
                               check=True, capture_output=True).stdout
        except (OSError, subprocess.CalledProcessError):
            raise unittest.SkipTest("git history with the test-1 image not available")
        self.assertEqual(hashlib.sha256(d).hexdigest(), self.TEST1_PLANB_SHA)
        rkimg.verify_android_bytes(d)
        _, p = rkimg.parse_android(d)
        return p["kernel"], p["ramdisk"]

    def test_c_old_planb_image_fails(self):
        k, r = self.test1_parts()
        # rebuild exactly what the old packer made (plain AOSP id)
        old = rkimg.build_android(k, r, b"", id_bytes=rkimg.aosp_id(k, r, b""),
                                  pad_to=rkimg.BOOT_PARTITION_SIZE, verify=False)
        self.assertEqual(hashlib.sha256(old).hexdigest(), self.OLD_PLANB_SHA)
        with self.assertRaisesRegex(rkimg.RkImgError, "plain AOSP id"):
            rkimg.verify_android_bytes(old)
        # the box's own read-back of the flashed image, if it is on the laptop
        rb = os.path.join(ROOT, "build", "rbB-after.img")
        if os.path.exists(rb):
            with open(rb, "rb") as f:
                d = f.read()
            self.assertEqual(hashlib.sha256(d).hexdigest(), self.OLD_PLANB_SHA)
            with self.assertRaises(rkimg.RkImgError):
                rkimg.verify_android_bytes(d)
        # and the same parts packed by the fixed packer pass
        rkimg.verify_android_bytes(rkimg.build_android(k, r, b"", pad_to=rkimg.BOOT_PARTITION_SIZE))

    def test_refuses_nonzero_unproven_fields(self):
        img = bytearray(rkimg.build_android(b"K" * 100, b"R" * 50))
        img[0x40:0x44] = b"abcd"   # cmdline
        with self.assertRaisesRegex(rkimg.RkImgError, "not zero"):
            rkimg.verify_android_bytes(bytes(img))


class TestOutImages(unittest.TestCase):
    """Checks the built images in out/ (skipped before the build step)."""

    def test_out(self):
        out = os.path.join(ROOT, "out")
        sums = os.path.join(out, "SHA256SUMS")
        if not os.path.exists(sums):
            raise unittest.SkipTest("out/ not built yet")
        with open(sums) as f:
            lines = f.read().splitlines()
        for line in lines:
            digest, name = line.split()
            name = name.lstrip("*")
            with open(os.path.join(out, name), "rb") as f:
                data = f.read()
            self.assertEqual(hashlib.sha256(data).hexdigest(), digest, name)
            if name.startswith("kernel-") and name.endswith(".img"):
                i = rkimg.verify_krnl_bytes(data)
                self.assertEqual(len(data), rkimg.KERNEL_PARTITION_SIZE)
                p = i["payload"]
                self.assertEqual(struct.unpack_from("<I", p, 0x24)[0], 0x016F2818, "zImage magic")
                ze = struct.unpack_from("<I", p, 0x2C)[0]
                self.assertEqual(p[ze:ze + 4], b"\xd0\x0d\xfe\xed", "appended DTB missing")
            if name.startswith("plan-b/") and name.endswith(".img"):
                h, p = rkimg.verify_android_bytes(data)
                self.assertEqual(len(data), rkimg.BOOT_PARTITION_SIZE)
                if name == "plan-b/ORIGINAL-boot.img":
                    self.assertEqual(digest, KNOWN["boot.img"])
                else:
                    self.assertEqual(struct.unpack_from("<I", p["kernel"], 0x24)[0], 0x016F2818)
            if name == "ORIGINAL-kernel.img":
                self.assertEqual(digest, KNOWN["kernel.img"])


if __name__ == "__main__":
    unittest.main()
