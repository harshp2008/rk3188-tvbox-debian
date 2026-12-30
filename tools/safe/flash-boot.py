#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""flash-boot: write ONE boot image to the boot partition, and nothing else.

Refuses unless ALL of these hold:
  * --backup points at a backup made by tools/safe/emmc-backup.py whose two
    reads matched, whose image file still has that sha256, and which covers
    the boot partition;
  * the image is an Android boot image with a correct Rockchip id (the loader
    checks it) and fits in the boot partition;
  * the box is in loader mode and its parameter block puts the boot partition
    exactly at BOOT_OFFSET / BOOT_SECTORS from boards/<board>/board.conf.

Then it reads the current boot partition and saves it, prints the exact
rollback commands, asks you to type WRITE, writes only that sector range
(the rkflashtool wrapper refuses any other range), reads it back and compares
sha256. It does not reboot the box: you run `rkflashtool b` yourself.

  tools/safe/flash-boot.py --backup backups/emmc-...-loader out/test21-firsttest/plan-b/boot-planB-uart2.img
  tools/safe/flash-boot.py --dry-run --backup ... IMAGE     # every check and read, no write
"""
import argparse
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rksafe  # noqa: E402
from rksafe import SafetyError, SECTOR  # noqa: E402

sys.path.insert(0, os.path.join(rksafe.REPO, "tools"))
import rkimg  # noqa: E402


# Refuse to flash unless the backup passed its double read and is unchanged.
def check_backup(backup_dir, board):
    info = rksafe.read_backup_info(backup_dir)
    if not info.get("verified") or info.get("sha256_read1") != info.get("sha256_read2"):
        raise SafetyError("backup %s did not pass its double read" % backup_dir)
    img = os.path.join(backup_dir, info["image"])
    if not os.path.isfile(img):
        raise SafetyError("backup image %s is missing" % img)
    if os.path.getsize(img) != info["sectors"] * SECTOR:
        raise SafetyError("backup image %s has the wrong size" % img)
    print("[backup] re-hashing %s (%s) ..." % (img, rksafe.human(os.path.getsize(img))), flush=True)
    if rksafe.sha256_file(img) != info["sha256_read1"]:
        raise SafetyError("backup image %s no longer matches its recorded sha256" % img)
    # where the boot partition sits inside the backup image
    rk_first = info["rk_offset_first"]           # rkflashtool offset of the image's first sector
    start = board["BOOT_OFFSET"] - rk_first
    if start < 0 or start + board["BOOT_SECTORS"] > info["sectors"]:
        raise SafetyError("backup %s does not cover the boot partition" % backup_dir)
    print("[backup] OK: two matching reads, sha256 %s, covers boot" % info["sha256_read1"])
    return img, start


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", help="Android boot image to write (e.g. out/test21-firsttest/plan-b/boot-planB-uart2.img)")
    ap.add_argument("--backup", required=True, help="backup folder from tools/safe/emmc-backup.py")
    ap.add_argument("--board", default=rksafe.DEFAULT_BOARD)
    ap.add_argument("--dry-run", action="store_true", help="all checks and reads, no write")
    ap.add_argument("--write-anyway", action="store_true",
                    help="write even if the partition already holds this image (tests the tool)")
    ap.add_argument("--confirm", help=argparse.SUPPRESS)   # tests: skip the typed prompt
    a = ap.parse_args()

    board = rksafe.load_board(a.board)
    boff, bcnt = board["BOOT_OFFSET"], board["BOOT_SECTORS"]
    part_bytes = bcnt * SECTOR

    # 1. backup
    bimg, bstart = check_backup(a.backup, board)

    # 2. image
    with open(a.image, "rb") as f:
        data = f.read()
    if len(data) > part_bytes:
        raise SafetyError("image is %d bytes, boot partition is %d" % (len(data), part_bytes))
    try:
        rkimg.verify_android_bytes(data, partition_size=part_bytes)
    except Exception as e:  # rkimg raises RkImgError with the reason
        raise SafetyError("%s is not a boot image the loader accepts: %s" % (a.image, e))
    img_sha = rksafe.sha256_bytes(data)
    img_len = len(data)
    # always the whole partition (image + zeros): rkflashtool writes whole 16 KiB
    # blocks, and the loader's partition is then exactly what was checked
    data += b"\0" * (part_bytes - len(data))
    nsec = bcnt
    want = rksafe.sha256_bytes(data)
    print("[image] OK: %s, %d bytes, sha256 %s; written as the whole partition (0x%x sectors, sha256 %s)"
          % (a.image, img_len, img_sha, nsec, want))

    # 3. box
    if not rksafe.usb_devices(board["USB_ID"]):
        raise SafetyError("no %s device on USB: put the box in loader mode first" % board["USB_ID"])
    rk = rksafe.Rk(allowed={"r", "w"}, write_range=(boff, bcnt))
    parts = rksafe.parse_mtdparts(rksafe.read_parm(rk))
    bp = [p for p in parts if p[0] == board["BOOT_NAME"]]
    if not bp or bp[0][1:] != (boff, bcnt):
        raise SafetyError("the box's parameter block has %s at %r, not 0x%x+0x%x (run tools/safe/doctor.py)"
                          % (board["BOOT_NAME"], bp[0][1:] if bp else None, boff, bcnt))
    print("[box] OK: loader answers; %s = rkflashtool 0x%x+0x%x (eMMC sector 0x%x)"
          % (board["BOOT_NAME"], boff, bcnt, boff + board["FW_PART_OFFSET"]))

    # 4. save what is there now
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    cur = rk.read_range(boff, bcnt)
    pre = os.path.join(a.backup, "boot-before-%s.img" % stamp)
    with open(pre, "wb") as f:
        f.write(cur)
    print("[box] current boot partition saved: %s (sha256 %s)" % (pre, rksafe.sha256_bytes(cur)))
    if cur == data:
        print("[box] the boot partition already holds exactly this image (a write would change nothing).")
        if not a.write_anyway:
            print("Nothing written. (--write-anyway writes it again, e.g. to test this tool.)")
            return 0

    # 5. rollback, printed BEFORE anything is written
    print()
    print("ROLLBACK (keep this; works while the box can reach loader mode):")
    print("  to what is there now:      rkflashtool w 0x%x 0x%x < %s" % (boff, bcnt, pre))
    print("  to the boot from the backup: dd if=%s bs=512 skip=%d count=%d status=none | rkflashtool w 0x%x 0x%x"
          % (bimg, bstart, bcnt, boff, bcnt))
    print("  then: rkflashtool b")
    print("  If the box no longer reaches loader mode: README.md, 'Recovery' (Mask ROM).")
    print()
    if a.dry_run:
        print("DRY RUN: all checks passed; nothing written.")
        return 0
    answer = a.confirm if a.confirm is not None else input("Type WRITE to write %d sectors at 0x%x: " % (nsec, boff))
    if answer.strip() != "WRITE":
        print("Not confirmed; nothing written.")
        return 1

    # 6. write, read back, compare
    rk.write_range(boff, data)
    back = rk.read_range(boff, nsec)
    got = rksafe.sha256_bytes(back)
    if got != want:
        print("READ-BACK MISMATCH: wrote %s, read %s" % (want, got), file=sys.stderr)
        print("Do NOT reboot. Write the rollback above, read it back, then reboot.", file=sys.stderr)
        return 3
    print("[write] OK: read-back sha256 %s matches" % got)
    print("Now start your serial capture, then: rkflashtool b")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SafetyError as e:
        rksafe.die(str(e))
