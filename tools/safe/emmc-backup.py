#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""emmc-backup: READ-ONLY whole-card backup of YOUR OWN box's eMMC, read twice.

The card is read once into a file and a second time, independently, into a
hash only. The two sha256 values must be equal, or the backup is marked FAILED
and the image renamed *.MISMATCH; tools/safe/flash-boot.py refuses to run
without a backup that passed. Nothing is ever written to the box.

Two ways to read (pick one):

  --via loader   box in loader mode on USB (2207:310b), rkflashtool reads.
                 Covers rkflashtool offset 0 to the end of the card = eMMC
                 sector FW_PART_OFFSET (0x2000) onwards: the parameter block and
                 every partition. The first 4 MiB (IDB / vendor loader) are NOT
                 reachable this way.
  --via ssh HOST box running this project's kernel (first-test profile: eMMC
                 read-only guard on) reachable over ssh; reads /dev/mmcblk1 with
                 dd. Covers the WHOLE card including the IDB/loader area. Refuses
                 unless the eMMC guard is fully on (no writable partition).

  tools/safe/emmc-backup.py --via loader            # -> backups/emmc-<date>-loader/
  tools/safe/emmc-backup.py --via ssh root@192.168.7.2

The backup belongs to THIS box. Restoring it to a different box can brick that
box (other DDR/loader/IDB data, other partition layout, its own MAC).
See docs/backup-and-restore.md.
"""
import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rksafe  # noqa: E402
from rksafe import SafetyError, SECTOR  # noqa: E402

CHUNK = 0x20000  # sectors per rkflashtool read (64 MiB)


def loader_read(rk, first, count, out=None, label=""):
    """Read [first, first+count) in chunks; return sha256; write to out if given."""
    h = hashlib.sha256()
    done = 0
    f = open(out, "wb") if out else None
    try:
        while done < count:
            n = min(CHUNK, count - done)
            data = rk.read_range(first + done, n)
            h.update(data)
            if f:
                f.write(data)
            done += n
            print("  %s %5.1f %%  (%s of %s)" % (label, 100.0 * done / count, rksafe.human(done * SECTOR),
                                                rksafe.human(count * SECTOR)), flush=True)
    finally:
        if f:
            f.close()
    return h.hexdigest()


# Run a command on the box over ssh, without prompts.
def ssh(host, cmd, **kw):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", host, cmd], **kw)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--via", required=True, choices=["loader", "ssh"])
    ap.add_argument("host", nargs="?", help="ssh destination for --via ssh (e.g. root@192.168.7.2)")
    ap.add_argument("--board", default=rksafe.DEFAULT_BOARD)
    ap.add_argument("--sectors", type=lambda s: int(s, 0),
                    help="whole card size in 512-B sectors (default: EMMC_SECTORS from board.conf; "
                         "the loader prints it as UserCapSize, Linux as /sys/block/mmcblk1/size)")
    ap.add_argument("--out", help="backup folder (default: backups/emmc-<date>-<via>)")
    a = ap.parse_args()

    board = rksafe.load_board(a.board)
    fw = board["FW_PART_OFFSET"]
    stamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M")
    out_dir = a.out or os.path.join(rksafe.REPO, "backups", "emmc-%s-%s" % (stamp, a.via))
    if os.path.exists(out_dir) and os.listdir(out_dir):
        rksafe.die("%s exists and is not empty" % out_dir)
    total = a.sectors or board["EMMC_SECTORS"]

    info = {"tool": "tools/safe/emmc-backup.py", "via": a.via, "date": stamp,
            "board": board.get("BOARD_NAME"), "sector_size": SECTOR}

    if a.via == "loader":
        if a.host:
            rksafe.die("--via loader takes no host")
        if not rksafe.usb_devices(board["USB_ID"]):
            rksafe.die("no %s device on USB: put the box in loader mode first" % board["USB_ID"])
        rk = rksafe.Rk(allowed={"r"})
        text = rksafe.read_parm(rk)       # proves the loader answers, and records the table
        count = total - fw
        if count <= 0:
            rksafe.die("card size 0x%x is not above FW_PART_OFFSET 0x%x" % (total, fw))
        info.update({"first_emmc_sector": fw, "rk_offset_first": 0, "sectors": count,
                     "covers": "eMMC sectors 0x%x..0x%x (rkflashtool offsets 0..0x%x); NOT the first 0x%x sectors"
                               % (fw, total - 1, count - 1, fw)})
        os.makedirs(out_dir)
        with open(os.path.join(out_dir, "parameter.txt"), "w") as f:
            f.write(text)
        img = os.path.join(out_dir, "emmc-from-0x%x-%dsectors.img" % (fw, count))
        print("read 1 of 2 -> %s" % img)
        h1 = loader_read(rk, 0, count, out=img, label="read 1")
        print("read 2 of 2 (hash only)")
        h2 = loader_read(rk, 0, count, label="read 2")
    else:
        if not a.host:
            rksafe.die("--via ssh needs a host, e.g. root@192.168.7.2")
        if not shutil.which("ssh"):
            rksafe.die("ssh not found")
        # The guard: either the whole disk is read-only (test 14/15 kernels), or
        # patch 0023's guard is on with NO writable partition (first-test profile).
        st = ssh(a.host, "cat /sys/block/mmcblk1/ro; cat /sys/module/mmcblk/parameters/kiui_force_ro; "
                         "echo \"[$(cat /sys/module/mmcblk/parameters/kiui_rw_part 2>/dev/null)]\"",
                 capture_output=True, text=True)
        lines = st.stdout.split("\n")
        disk_ro = lines[0].strip() == "1" if lines else False
        guard = len(lines) > 2 and lines[1].strip() in ("Y", "1") and lines[2].strip() == "[]"
        if st.returncode != 0 or not (disk_ro or guard):
            rksafe.die("the eMMC guard is not fully on (got %r): boot the first-test profile "
                       "(docs/first-test-profile.md) before taking a backup" % st.stdout.strip())
        sz = ssh(a.host, "cat /sys/block/mmcblk1/size", capture_output=True, text=True)
        count = int(sz.stdout.strip())
        if a.sectors and a.sectors != count:
            rksafe.die("--sectors 0x%x but the box reports 0x%x" % (a.sectors, count))
        info.update({"first_emmc_sector": 0, "rk_offset_first": -fw, "sectors": count,
                     "covers": "the whole card, eMMC sectors 0..0x%x" % (count - 1)})
        os.makedirs(out_dir)
        img = os.path.join(out_dir, "emmc-full-%dsectors.img" % count)
        print("read 1 of 2 -> %s (over ssh)" % img)
        h = hashlib.sha256()
        with open(img, "wb") as f:
            p = subprocess.Popen(["ssh", "-o", "BatchMode=yes", a.host,
                                  "dd if=/dev/mmcblk1 bs=1M iflag=direct status=none"], stdout=subprocess.PIPE)
            while True:
                b = p.stdout.read(1 << 20)
                if not b:
                    break
                f.write(b)
                h.update(b)
            if p.wait() != 0:
                rksafe.die("read 1 failed (ssh/dd exit %d)" % p.returncode)
        h1 = h.hexdigest()
        if os.path.getsize(img) != count * SECTOR:
            rksafe.die("read 1 is %d bytes, expected %d" % (os.path.getsize(img), count * SECTOR))
        print("read 2 of 2 (hashed on the box, after dropping caches)")
        r2 = ssh(a.host, "sync; echo 3 > /proc/sys/vm/drop_caches; "
                         "dd if=/dev/mmcblk1 bs=1M iflag=direct status=none | sha256sum",
                 capture_output=True, text=True)
        if r2.returncode != 0:
            rksafe.die("read 2 failed: %s" % r2.stderr.strip())
        h2 = r2.stdout.split()[0]

    info.update({"image": os.path.basename(img), "sha256_read1": h1, "sha256_read2": h2,
                 "verified": h1 == h2})
    with open(os.path.join(out_dir, "backup-info.json"), "w") as f:
        json.dump(info, f, indent=2)
        f.write("\n")
    if h1 != h2:
        os.rename(img, img + ".MISMATCH")
        print("FAILED: the two reads differ\n  read 1 %s\n  read 2 %s" % (h1, h2), file=sys.stderr)
        print("The backup is NOT usable (renamed *.MISMATCH). Do not flash anything. Check the USB cable/port"
              " and power, then run this again.", file=sys.stderr)
        return 2
    with open(os.path.join(out_dir, "SHA256SUMS"), "w") as f:
        f.write("%s  %s\n" % (h1, os.path.basename(img)))
    print()
    print("VERIFIED: both reads give sha256 %s" % h1)
    print("Backup: %s" % out_dir)
    print("Copy it somewhere off this computer too. It is THIS box's backup: never restore it to another box.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SafetyError as e:
        rksafe.die(str(e))
