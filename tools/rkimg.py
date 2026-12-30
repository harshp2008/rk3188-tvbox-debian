#!/usr/bin/env python3
"""rkimg.py - pack/unpack the two container formats used on the KIUI-3188 box.

1. Rockchip "KRNL" container (the NAND/eMMC "kernel" partition):
       0x00  4 bytes  magic  b"KRNL"
       0x04  u32 LE   payload length N
       0x08  N bytes  payload (vendor: uncompressed ARM Image; ours: zImage+DTB)
       8+N   u32 LE   rkcrc32(payload)  (poly 0x04C10DB7, init 0, MSB-first, no xor)
       ...            zero padding up to the partition size (in the backup dump)

2. Android boot image v0 (the "boot" and "recovery" partitions), page size 16384.
   The 32-byte "id" field holds the hash the RK3188 loader checks ("SHA ERROR!"):
       SHA1( kernel || u32 kernel_size || ramdisk || u32 ramdisk_size ||
             second || u32 second_size || header bytes 0x20..0x240 )
   followed by 12 zero bytes. Header bytes 0x20..0x240 are tags_addr, page_size,
   header_version, os_version, name[16], cmdline[512]. This reproduces the stored
   id of the vendor boot.img and recovery.img byte for byte (see docs/formats.md).
   The plain AOSP id (without the header bytes) does NOT, and the loader rejected it.

Sub-commands:
  info FILE
  unpack-krnl FILE OUTDIR          -> payload.bin, meta.json
  pack-krnl PAYLOAD OUT [--pad-to N] [--partition-size N] [--margin N]
  unpack-android FILE OUTDIR       -> header.bin, kernel.bin, ramdisk.bin, second.bin, meta.json
  pack-android OUT --kernel K --ramdisk R [--pad-to N] [--partition-size N]
  verify-android FILE              -> checks the loader's SHA1 id (and the layout)
  verify-krnl FILE [--partition-size N] [--margin N]

Safety rules built in (they raise, they never "fix up" silently):
  * pack-krnl refuses a container larger than partition_size - margin
    (defaults: 8 MiB partition, 256 KiB margin).
  * every packed file is re-read and its CRC re-checked before success is reported.
  * verify-krnl refuses a wrong magic, a length that runs past the file, a bad CRC,
    or non-zero bytes in the padding.
  * every Android image built here gets the Rockchip id recomputed, and is re-verified
    with verify_android_bytes() before it is written; a header whose stored id does not
    match its parts is refused. header_version, os_version, name and cmdline must be
    zero: the vendor images (our only proof) have them zero, so the order in which the
    loader hashes them is not proven for non-zero values.
"""
import argparse
import hashlib
import json
import os
import struct
import sys

KRNL_MAGIC = b"KRNL"
ANDROID_MAGIC = b"ANDROID!"
KERNEL_PARTITION_SIZE = 0x4000 * 512        # 8 MiB  (mtdparts 0x00004000 sectors)
BOOT_PARTITION_SIZE = 0x8000 * 512          # 16 MiB (mtdparts 0x00008000 sectors)
DEFAULT_MARGIN = 256 * 1024
# Largest kernel container the box is PROVEN to load: the vendor one.
VENDOR_KRNL_CONTENT_SIZE = 8 + 0x79C024 + 4  # 7,979,056 bytes


# An image was refused: bad format, CRC or size. Nothing is written.
class RkImgError(Exception):
    pass


def _make_table():
    tbl = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C10DB7) if c & 0x80000000 else (c << 1)
            c &= 0xFFFFFFFF
        tbl.append(c)
    return tbl


_TBL = _make_table()


def rkcrc32(data, crc=0):
    """Rockchip CRC32 (as in rkflashtool's rkcrc): poly 0x04C10DB7, MSB first,
    init 0, no final xor. Pure python; ~2 s for 8 MB."""
    tbl = _TBL
    for b in data:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ tbl[((crc >> 24) ^ b) & 0xFF]
    return crc


# ----------------------------------------------------------------- KRNL
def parse_krnl(data):
    if len(data) < 12 or data[:4] != KRNL_MAGIC:
        raise RkImgError("not a KRNL container (magic %r)" % data[:4])
    n = struct.unpack_from("<I", data, 4)[0]
    end = 8 + n + 4
    if end > len(data):
        raise RkImgError("length field %d runs past end of file (%d bytes)" % (n, len(data)))
    payload = data[8:8 + n]
    stored = struct.unpack_from("<I", data, 8 + n)[0]
    calc = rkcrc32(payload)
    pad = data[end:]
    return {
        "payload": payload,
        "length": n,
        "crc_stored": stored,
        "crc_calc": calc,
        "content_size": end,
        "file_size": len(data),
        "pad_all_zero": pad.count(0) == len(pad),
    }


# Wrap a payload in the Rockchip KRNL header and CRC, refusing one too big
# for the partition.
def build_krnl(payload, pad_to=None, partition_size=KERNEL_PARTITION_SIZE,
               margin=DEFAULT_MARGIN):
    content = KRNL_MAGIC + struct.pack("<I", len(payload)) + payload + \
        struct.pack("<I", rkcrc32(payload))
    limit = partition_size - margin
    if len(content) > limit:
        raise RkImgError(
            "REFUSED: KRNL container is %d bytes, limit is %d (partition %d - margin %d)"
            % (len(content), limit, partition_size, margin))
    if pad_to is not None:
        if pad_to > partition_size:
            raise RkImgError("REFUSED: pad-to %d is larger than the partition (%d)"
                             % (pad_to, partition_size))
        if len(content) > pad_to:
            raise RkImgError("content (%d) larger than pad-to (%d)" % (len(content), pad_to))
        content += b"\0" * (pad_to - len(content))
    return content


def verify_krnl_bytes(data, partition_size=KERNEL_PARTITION_SIZE, margin=DEFAULT_MARGIN):
    """Raise RkImgError unless data is a sane, flashable KRNL container."""
    info = parse_krnl(data)
    if info["crc_stored"] != info["crc_calc"]:
        raise RkImgError("REFUSED: CRC mismatch stored=%08x calc=%08x"
                         % (info["crc_stored"], info["crc_calc"]))
    if len(data) > partition_size:
        raise RkImgError("REFUSED: file %d bytes > partition %d" % (len(data), partition_size))
    if info["content_size"] > partition_size - margin:
        raise RkImgError("REFUSED: content %d > partition - margin %d"
                         % (info["content_size"], partition_size - margin))
    if not info["pad_all_zero"]:
        raise RkImgError("REFUSED: padding after the CRC is not all zero")
    return info


# ----------------------------------------------------------------- Android boot image v0
HDR_FMT = "<8s10I16s512s32s1024s"  # the header struct, 1632 bytes
HDR_FIELDS = ["magic", "kernel_size", "kernel_addr", "ramdisk_size", "ramdisk_addr",
              "second_size", "second_addr", "tags_addr", "page_size", "header_version",
              "os_version", "name", "cmdline", "id", "extra_cmdline"]


def _pages(n, page):
    return (n + page - 1) // page


# Split an Android boot image (v0) into its header fields and parts.
def parse_android(data):
    if data[:8] != ANDROID_MAGIC:
        raise RkImgError("not an Android boot image")
    vals = struct.unpack_from(HDR_FMT, data, 0)
    h = dict(zip(HDR_FIELDS, vals))
    page = h["page_size"]
    if page not in (2048, 4096, 8192, 16384):
        raise RkImgError("odd page size %d" % page)
    koff = page
    roff = koff + _pages(h["kernel_size"], page) * page
    soff = roff + _pages(h["ramdisk_size"], page) * page
    end = soff + _pages(h["second_size"], page) * page
    if end > len(data):
        raise RkImgError("image truncated: needs %d bytes, have %d" % (end, len(data)))
    return h, {
        "header_page": data[:page],
        "kernel": data[koff:koff + h["kernel_size"]],
        "ramdisk": data[roff:roff + h["ramdisk_size"]],
        "second": data[soff:soff + h["second_size"]],
        "end": end,
        "file_size": len(data),
    }


def aosp_id(kernel, ramdisk, second):
    """Plain AOSP mkbootimg id. NOT what the RK3188 loader checks (kept only to
    explain and pin the plan-B bug of 2026-12-01: the loader said 'SHA ERROR!')."""
    s = hashlib.sha1()
    for blob in (kernel, ramdisk, second):
        s.update(blob)
        s.update(struct.pack("<I", len(blob)))
    return s.digest() + b"\0" * 12


RK_ID_REGION = (0x20, 0x240)       # tags_addr .. end of cmdline in the header
RK_ID_ZERO_FIELDS = ("header_version", "os_version", "name", "cmdline")


def rk_id(header, kernel, ramdisk, second):
    """The id the RK3188 loader (Boot ver 2013-11-21#1.28) verifies: AOSP SHA1
    extended with header bytes 0x20..0x240, then 12 zero bytes. `header` is the
    header page (or at least its first 0x240 bytes); its sizes must match the parts."""
    s = hashlib.sha1()
    for blob in (kernel, ramdisk, second):
        s.update(blob)
        s.update(struct.pack("<I", len(blob)))
    s.update(bytes(header[RK_ID_REGION[0]:RK_ID_REGION[1]]))
    return s.digest() + b"\0" * 12


def verify_android_bytes(data, partition_size=BOOT_PARTITION_SIZE):
    """Raise RkImgError unless data is an Android v0 boot image whose id is the one
    the RK3188 loader accepts. Returns (header dict, parts)."""
    h, parts = parse_android(data)
    if len(data) > partition_size:
        raise RkImgError("REFUSED: file %d bytes > partition %d" % (len(data), partition_size))
    for f in RK_ID_ZERO_FIELDS:
        v = h[f]
        if (v.count(0) != len(v)) if isinstance(v, bytes) else v != 0:
            raise RkImgError("REFUSED: header field %s is not zero; the loader's hash is only "
                             "proven for zero %s" % (f, "/".join(RK_ID_ZERO_FIELDS)))
    want = rk_id(data, parts["kernel"], parts["ramdisk"], parts["second"])
    if h["id"] != want:
        hint = " (this is the plain AOSP id: the loader rejects it)" if \
            h["id"] == aosp_id(parts["kernel"], parts["ramdisk"], parts["second"]) else ""
        raise RkImgError("REFUSED: id mismatch stored=%s rockchip=%s%s"
                         % (h["id"][:20].hex(), want[:20].hex(), hint))
    tail = data[parts["end"]:]
    if tail.count(0) != len(tail):
        raise RkImgError("REFUSED: bytes after the last part are not all zero")
    return h, parts


def build_android(kernel, ramdisk, second=b"", meta=None, header_page=None, id_bytes=None,
                  pad_to=None, partition_size=BOOT_PARTITION_SIZE, margin=DEFAULT_MARGIN,
                  verify=True):
    """Build an Android v0 boot image. If header_page is given (round trip), the
    original header page bytes are reused verbatim after checking the sizes match.
    Otherwise the header is generated and the id is the Rockchip id (rk_id) unless
    id_bytes is given. With verify=True (the default; only tests turn it off) the
    result must pass verify_android_bytes(), so a stale or wrong id is refused."""
    m = dict(meta or {})
    page = m.get("page_size", 16384)
    if header_page is not None:
        h = dict(zip(HDR_FIELDS, struct.unpack_from(HDR_FMT, header_page, 0)))
        if (h["kernel_size"], h["ramdisk_size"], h["second_size"]) != \
                (len(kernel), len(ramdisk), len(second)):
            raise RkImgError("header page sizes do not match the parts")
        out = bytearray(header_page)
    else:
        def _hdr(idb):
            return struct.pack(
                HDR_FMT, ANDROID_MAGIC, len(kernel), m.get("kernel_addr", 0x60408000),
                len(ramdisk), m.get("ramdisk_addr", 0x62000000), len(second),
                m.get("second_addr", 0x60F00000), m.get("tags_addr", 0x60088000), page,
                0, 0, b"", b"", idb, b"")
        idb = id_bytes if id_bytes is not None else \
            rk_id(_hdr(b""), kernel, ramdisk, second)
        hdr = _hdr(idb)
        out = bytearray(hdr + b"\0" * (page - len(hdr)))
    for blob in (kernel, ramdisk, second):
        if blob:
            out += blob + b"\0" * (_pages(len(blob), page) * page - len(blob))
    if len(out) > partition_size - margin:
        raise RkImgError("REFUSED: boot image %d bytes > partition %d - margin %d"
                         % (len(out), partition_size, margin))
    if pad_to is not None:
        if pad_to > partition_size or len(out) > pad_to:
            raise RkImgError("bad pad-to %d" % pad_to)
        out += b"\0" * (pad_to - len(out))
    out = bytes(out)
    if verify:
        verify_android_bytes(out, partition_size)
    return out


# ----------------------------------------------------------------- CLI
def _read(path):
    with open(path, "rb") as f:
        return f.read()


def _write_checked(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)
    if _read(path) != data:
        raise RkImgError("read-back of %s differs" % path)


# 'info': print what an image file is.
def cmd_info(a):
    data = _read(a.file)
    print("file: %s  size %d  sha256 %s" % (a.file, len(data), hashlib.sha256(data).hexdigest()))
    if data[:4] == KRNL_MAGIC:
        i = parse_krnl(data)
        print("format: Rockchip KRNL")
        print("payload length: %d (0x%x)" % (i["length"], i["length"]))
        print("crc stored %08x calc %08x -> %s" % (i["crc_stored"], i["crc_calc"],
              "OK" if i["crc_stored"] == i["crc_calc"] else "BAD"))
        print("content size %d, trailing padding %d bytes, all zero: %s"
              % (i["content_size"], len(data) - i["content_size"], i["pad_all_zero"]))
        p = i["payload"]
        print("payload sha256 %s" % hashlib.sha256(p).hexdigest())
        if len(p) > 0x30 and struct.unpack_from("<I", p, 0x24)[0] == 0x016F2818:
            zs, ze = struct.unpack_from("<II", p, 0x28)
            print("payload: ARM zImage, zImage start 0x%x end 0x%x, appended %d bytes"
                  % (zs, ze, len(p) - ze))
            if p[ze:ze + 4] == b"\xd0\x0d\xfe\xed":
                print("payload: appended DTB present, totalsize %d"
                      % struct.unpack_from(">I", p, ze + 4)[0])
        else:
            print("payload: not a zImage (vendor payload is an uncompressed Image)")
    elif data[:8] == ANDROID_MAGIC:
        h, parts = parse_android(data)
        print("format: Android boot image v0")
        for k in HDR_FIELDS:
            v = h[k]
            if isinstance(v, bytes):
                v = v.rstrip(b"\0")
                v = v.hex() if k == "id" else v.decode("latin-1")
            elif isinstance(v, int):
                v = "%d (0x%x)" % (v, v)
            print("  %-14s %s" % (k, v))
        for k in ("kernel", "ramdisk", "second"):
            print("  %s sha256 %s" % (k, hashlib.sha256(parts[k]).hexdigest()))
        want = rk_id(data, parts["kernel"], parts["ramdisk"], parts["second"])
        print("  rockchip id   %s -> %s" % (want[:20].hex(),
              "OK" if want == h["id"] else "BAD (loader will say SHA ERROR!)"))
        print("  used %d of %d bytes; tail all zero: %s" % (
            parts["end"], len(data), data[parts["end"]:].count(0) == len(data) - parts["end"]))
    else:
        raise RkImgError("unknown format, magic %r" % data[:8])


# 'unpack-krnl': write the payload of a KRNL image.
def cmd_unpack_krnl(a):
    data = _read(a.file)
    i = parse_krnl(data)
    if i["crc_stored"] != i["crc_calc"]:
        raise RkImgError("CRC mismatch in input")
    os.makedirs(a.outdir, exist_ok=True)
    _write_checked(os.path.join(a.outdir, "payload.bin"), i["payload"])
    meta = {"format": "KRNL", "length": i["length"], "crc": "%08x" % i["crc_stored"],
            "file_size": i["file_size"], "pad_all_zero": i["pad_all_zero"],
            "sha256": hashlib.sha256(data).hexdigest()}
    with open(os.path.join(a.outdir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print(json.dumps(meta))


# 'pack-krnl': build a KRNL image and verify what was written.
def cmd_pack_krnl(a):
    payload = _read(a.payload)
    out = build_krnl(payload, a.pad_to, a.partition_size, a.margin)
    verify_krnl_bytes(out, a.partition_size, a.margin)
    _write_checked(a.out, out)
    verify_krnl_bytes(_read(a.out), a.partition_size, a.margin)
    content = 12 + len(payload)
    print("packed %s: content %d bytes, file %d bytes, crc %08x, sha256 %s"
          % (a.out, content, len(out), rkcrc32(payload), hashlib.sha256(out).hexdigest()))
    if content > VENDOR_KRNL_CONTENT_SIZE:
        print("WARNING: larger than the vendor kernel (%d), the loader has never been "
              "seen loading something this big" % VENDOR_KRNL_CONTENT_SIZE)


# 'verify-krnl': check magic, length, CRC and size.
def cmd_verify_krnl(a):
    data = _read(a.file)
    i = verify_krnl_bytes(data, a.partition_size, a.margin)
    print("OK %s: payload %d, crc %08x, file %d" % (a.file, i["length"], i["crc_calc"], len(data)))


# 'unpack-android': write the parts and header of a boot image.
def cmd_unpack_android(a):
    data = _read(a.file)
    h, parts = parse_android(data)
    os.makedirs(a.outdir, exist_ok=True)
    for k in ("header_page", "kernel", "ramdisk", "second"):
        _write_checked(os.path.join(a.outdir, k + ".bin"), parts[k])
    meta = {k: (v.hex() if isinstance(v, bytes) else v) for k, v in h.items()}
    meta["file_size"] = len(data)
    meta["used_size"] = parts["end"]
    meta["sha256"] = hashlib.sha256(data).hexdigest()
    with open(os.path.join(a.outdir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
    print("unpacked to %s" % a.outdir)


# 'pack-android': build a boot image and verify what was written.
def cmd_pack_android(a):
    kernel = _read(a.kernel)
    ramdisk = _read(a.ramdisk)
    second = _read(a.second) if a.second else b""
    header_page = _read(a.header_page) if a.header_page else None
    out = build_android(kernel, ramdisk, second, header_page=header_page, pad_to=a.pad_to,
                        partition_size=a.partition_size, margin=a.margin)
    h, _ = verify_android_bytes(out, a.partition_size)
    _write_checked(a.out, out)
    verify_android_bytes(_read(a.out), a.partition_size)
    print("packed %s: %d bytes, rockchip id %s, sha256 %s"
          % (a.out, len(out), h["id"][:20].hex(), hashlib.sha256(out).hexdigest()))


# 'verify-android': check the Rockchip id and size.
def cmd_verify_android(a):
    data = _read(a.file)
    h, parts = verify_android_bytes(data, a.partition_size)
    print("OK %s: rockchip id %s, kernel %d, ramdisk %d, second %d, file %d"
          % (a.file, h["id"][:20].hex(), h["kernel_size"], h["ramdisk_size"],
             h["second_size"], len(data)))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("info"); s.add_argument("file"); s.set_defaults(fn=cmd_info)
    s = sub.add_parser("unpack-krnl"); s.add_argument("file"); s.add_argument("outdir")
    s.set_defaults(fn=cmd_unpack_krnl)
    for name, fn in (("pack-krnl", cmd_pack_krnl), ("verify-krnl", cmd_verify_krnl)):
        s = sub.add_parser(name)
        if name == "pack-krnl":
            s.add_argument("payload"); s.add_argument("out")
            s.add_argument("--pad-to", type=lambda x: int(x, 0))
        else:
            s.add_argument("file")
        s.add_argument("--partition-size", type=lambda x: int(x, 0), default=KERNEL_PARTITION_SIZE)
        s.add_argument("--margin", type=lambda x: int(x, 0), default=DEFAULT_MARGIN)
        s.set_defaults(fn=fn)
    s = sub.add_parser("unpack-android"); s.add_argument("file"); s.add_argument("outdir")
    s.set_defaults(fn=cmd_unpack_android)
    s = sub.add_parser("pack-android"); s.add_argument("out")
    s.add_argument("--kernel", required=True); s.add_argument("--ramdisk", required=True)
    s.add_argument("--second"); s.add_argument("--header-page")
    s.add_argument("--pad-to", type=lambda x: int(x, 0))
    s.add_argument("--partition-size", type=lambda x: int(x, 0), default=BOOT_PARTITION_SIZE)
    s.add_argument("--margin", type=lambda x: int(x, 0), default=DEFAULT_MARGIN)
    s.set_defaults(fn=cmd_pack_android)
    s = sub.add_parser("verify-android"); s.add_argument("file")
    s.add_argument("--partition-size", type=lambda x: int(x, 0), default=BOOT_PARTITION_SIZE)
    s.set_defaults(fn=cmd_verify_android)
    a = p.parse_args(argv)
    try:
        a.fn(a)
    except RkImgError as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
