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

BACKUP = "<vendor-backup>"

# sha256 of the backups as recorded on 2026-12-01 (docs/formats.md)
KNOWN = {
    "kernel.img": "b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293",
    "boot.img": "c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856",
    "recovery.img": "d628315c5bf513a13eb35271e973c9fdedea0706a72380143893b8062d08e499",
}


def load(name):
    for d in (os.path.join(ROOT, "data", "images"), BACKUP):
        p = os.path.join(d, name)
        if os.path.exists(p) and os.path.getsize(p) > 0:
            with open(p, "rb") as f:
                data = f.read()
            assert hashlib.sha256(data).hexdigest() == KNOWN[name], "backup %s changed!" % p
            return data
    raise unittest.SkipTest("%s not available" % name)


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
            if name == "ORIGINAL-kernel.img":
                self.assertEqual(digest, KNOWN["kernel.img"])


if __name__ == "__main__":
    unittest.main()
