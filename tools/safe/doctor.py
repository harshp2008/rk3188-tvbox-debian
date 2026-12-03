#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""doctor: READ-ONLY check of an RK3188 box before you write anything.

  1. Is a Rockchip device in rockusb mode on USB (lsusb 2207:310b)?
  2. Read the parameter block (partition table) with `rkflashtool r 0 8` and
     check its CRC; print the layout in rkflashtool offsets and eMMC sectors.
  3. Compare it with this project's known layout (boards/<board>/parameter.txt)
     partition by partition: MATCH / DIFFERS / MISSING / EXTRA.
  4. With --serial-log: check the loader banner fields this project relies on
     (boards/<board>/loader-banner.txt).

It never writes: the rkflashtool wrapper is built with read commands only
(v, r) and refuses anything else. Without a box, --param-file checks a saved
parameter block (raw PARM or the text `rkflashtool p` prints) instead.

  tools/safe/doctor.py                          # box in loader mode on USB
  tools/safe/doctor.py --serial-log boot.log    # + loader banner check
  tools/safe/doctor.py --param-file parm.bin --no-usb
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rksafe  # noqa: E402
from rksafe import SafetyError  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--board", default=rksafe.DEFAULT_BOARD, help="board folder (default: %(default)s)")
    ap.add_argument("--serial-log", help="serial console capture of a power-on (loader banner)")
    ap.add_argument("--param-file", help="check this saved parameter block instead of reading the box")
    ap.add_argument("--no-usb", action="store_true", help="do not touch USB at all (needs --param-file)")
    a = ap.parse_args()

    board = rksafe.load_board(a.board)
    fw = board["FW_PART_OFFSET"]
    problems = []
    print("doctor (read-only) - board: %s" % board.get("BOARD_NAME", a.board))
    print()

    # 1. USB
    if a.no_usb:
        if not a.param_file:
            rksafe.die("--no-usb needs --param-file")
        print("[usb] skipped (--no-usb)")
    else:
        devs = rksafe.usb_devices(board["USB_ID"])
        if devs:
            print("[usb] OK: %s" % devs[0].strip())
            print("      (%s = RK3188 boot ROM or loader in rockusb mode. If the reads below fail with the" % board["USB_ID"])
            print("       box on USB, it is in Mask ROM mode: see README.md, 'Recovery'.)")
        else:
            print("[usb] NOT FOUND: no %s device. Put the box in loader mode (README.md, step 0) and re-run." % board["USB_ID"])
            if not a.param_file:
                return 1

    # 2. parameter block
    if a.param_file:
        with open(a.param_file, "rb") as f:
            text, crc_ok, stored, calc = rksafe.parse_parm_block(f.read())
        src = a.param_file
        if crc_ok is False:
            problems.append("parameter block CRC mismatch")
            print("[parm] CRC MISMATCH: stored %08x, computed %08x" % (stored, calc))
        elif crc_ok:
            print("[parm] %s: PARM block, CRC OK" % src)
        else:
            print("[parm] %s: plain text (no CRC to check)" % src)
    else:
        rk = rksafe.Rk(allowed={"v", "r"})
        try:
            ver = rk.read(["v"]).decode(errors="replace").strip()
            print("[chip] %s" % (ver or "(no output)"))
        except SafetyError as e:
            print("[chip] version read failed: %s" % e)
        try:
            text = rksafe.read_parm(rk)
        except SafetyError as e:
            print("[parm] cannot read the parameter block: %s" % e)
            print("       Loader not running (Mask ROM mode?) or another layout. Stop here.")
            return 1
        print("[parm] read from the box (rkflashtool offset 0), CRC OK")

    found = rksafe.parse_mtdparts(text)
    print()
    print("Partition layout on the box (rkflashtool offset = eMMC sector - 0x%x):" % fw)
    for n, o, s in found:
        print("  %-10s %s" % (n, rksafe.fmt_part((o, s), fw)))

    # 3. compare
    print()
    print("Compared with %s:" % os.path.relpath(os.path.join(board["dir"], "parameter.txt"), rksafe.REPO))
    rows = rksafe.compare_layout(found, board["parts"])
    for n, st, f, k in rows:
        line = "  %-10s %-8s" % (n, st)
        if st == "DIFFERS":
            line += " box: %s | known: %s" % (rksafe.fmt_part(f, fw), rksafe.fmt_part(k, fw))
        print(line)
        if st != "MATCH":
            problems.append("partition %s %s" % (n, st))
    ff, kf = rksafe.parameter_fields(text), rksafe.parameter_fields(board["parameter"])
    for key in ("MACHINE_MODEL", "MACHINE", "KERNEL_IMG", "ATAG"):
        if ff.get(key) != kf.get(key):
            print("  %-10s DIFFERS  box: %r | known: %r" % (key, ff.get(key), kf.get(key)))
            problems.append("%s differs" % key)
        else:
            print("  %-10s MATCH    %s" % (key, ff.get(key)))
    bo = [p for p in found if p[0] == board["BOOT_NAME"]]
    boot_ok = bool(bo) and bo[0][1:] == (board["BOOT_OFFSET"], board["BOOT_SECTORS"])
    print("  -> boot partition at the flasher's range 0x%x+0x%x: %s"
          % (board["BOOT_OFFSET"], board["BOOT_SECTORS"], "yes" if boot_ok else "NO"))
    if not boot_ok:
        problems.append("boot partition not where flash-boot.py writes")

    # 4. loader banner
    if a.serial_log:
        print()
        print("Loader banner fields (%s):" % a.serial_log)
        with open(a.serial_log, "rb") as f:
            log = f.read().decode("latin1").replace("\r", "")
        for label, rx, required, why in rksafe.load_banner_rules(a.board):
            m = re.search(rx, log)
            if m:
                print("  %-15s MATCH     %s" % (label, m.group(0)))
            else:
                near = ""
                key = re.split(r"[^A-Za-z]", rx.replace("\\b", ""), maxsplit=1)[0]
                if key:
                    m2 = re.search(re.escape(key) + r"[^\n]{0,40}", log)
                    near = (" (log has: %r)" % m2.group(0)) if m2 else " (not in the log)"
                print("  %-15s %-9s expected /%s/%s -- %s" % (label, "DIFFERS" if required else "info", rx, near, why))
                if required:
                    problems.append("loader banner: %s" % label)

    print()
    if problems:
        print("RESULT: %d difference(s) from this project's box:" % len(problems))
        for p in problems:
            print("  - " + p)
        print("Do not use this project's offsets or images on this box until boards/ is adapted")
        print("(docs/porting.md). Nothing was written.")
        return 3
    print("RESULT: matches this project's box. Nothing was written.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SafetyError as e:
        rksafe.die(str(e))
