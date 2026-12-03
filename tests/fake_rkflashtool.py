#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""A stand-in for rkflashtool, for tests/test_safe_tools.py. The "eMMC" is the
file $FAKE_RK_DISK (absolute 512-B sectors); rkflashtool offset 0 is sector
$FAKE_RK_FWOFF. Every call is appended to $FAKE_RK_LOG. $FAKE_RK_FLIP_READ=N
flips one byte in the output of the N-th 'r' call (to fake a bad read).
Installed under the names rkflashtool and lsusb (the latter prints one
2207:310b line, or nothing with FAKE_RK_NO_USB=1)."""
import os
import sys

name = os.path.basename(sys.argv[0])
if name.startswith("lsusb"):
    if os.environ.get("FAKE_RK_NO_USB") != "1":
        print("Bus 001 Device 042: ID 2207:310b Fuzhou Rockchip Electronics Company RK3188 in Mask ROM mode")
    sys.exit(0)

disk = os.environ["FAKE_RK_DISK"]
fw = int(os.environ.get("FAKE_RK_FWOFF", "0"), 0)
args = sys.argv[1:]
with open(os.environ["FAKE_RK_LOG"], "a") as log:
    log.write(" ".join(args) + "\n")

cmd = args[0] if args else ""
if cmd == "v":
    print("chip version: 31 38 31 33 (fake RK3188)")
elif cmd == "r":
    off, cnt = int(args[1], 0), int(args[2], 0)
    cnt = -(-cnt // 0x20) * 0x20     # like rkflashtool 5.2 on the box: whole 16 KiB blocks
    with open(disk, "rb") as f:
        f.seek((fw + off) * 512)
        data = bytearray(f.read(cnt * 512))
    if len(data) != cnt * 512:
        sys.exit("fake: read past end")
    cntf = os.environ.get("FAKE_RK_LOG") + ".reads"
    n = int(open(cntf).read()) + 1 if os.path.exists(cntf) else 1
    open(cntf, "w").write(str(n))
    if os.environ.get("FAKE_RK_FLIP_READ") == str(n):
        data[len(data) // 2] ^= 0xFF
    sys.stdout.buffer.write(data)
elif cmd == "w":
    off, cnt = int(args[1], 0), int(args[2], 0)
    if off % 0x20 or cnt % 0x20:
        sys.exit("fake: unaligned write (real rkflashtool behaviour unknown)")
    data = sys.stdin.buffer.read()
    if len(data) != cnt * 512:
        sys.exit("fake: short write input")
    with open(disk, "r+b") as f:
        f.seek((fw + off) * 512)
        f.write(data)
else:
    sys.exit("fake rkflashtool: unsupported command %r" % cmd)
