#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""compare-backups: compare two eMMC backups of the SAME box range by range.

Ranges: the loader area (eMMC sectors 0..FW_PART_OFFSET, only if both images
cover it), the parameter area (rkflashtool offset 0 up to the first partition)
and every partition of boards/<board>/parameter.txt. Each range is hashed in
both images: MATCH, DIFFERS, or not covered. Reads files only.

  tools/safe/compare-backups.py OLD NEW
  OLD / NEW: a backup folder from emmc-backup.py (backup-info.json says where
  the image starts), or IMAGE@FIRST_EMMC_SECTOR for a plain image, e.g.
  backups/emmc-2026-12-03/emmc-full-15140864s.img@0
"""
import argparse
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rksafe  # noqa: E402
from rksafe import SECTOR  # noqa: E402


# (image path, first eMMC sector) from a backup folder or IMAGE@SECTOR.
def open_backup(spec):
    if os.path.isdir(spec):
        info = rksafe.read_backup_info(spec)
        return os.path.join(spec, info["image"]), info["first_emmc_sector"]
    path, _, first = spec.rpartition("@")
    if not path:
        sys.exit("give a backup folder or IMAGE@FIRST_EMMC_SECTOR: %s" % spec)
    return path, int(first, 0)


def range_hash(path, first, start, count):
    """sha256 of eMMC sectors [start, start+count) inside an image starting at first, or None."""
    nsec = os.path.getsize(path) // SECTOR
    if start < first or start + count > first + nsec:
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek((start - first) * SECTOR)
        left = count * SECTOR
        while left:
            b = f.read(min(left, 1 << 22))
            if not b:
                return None
            h.update(b)
            left -= len(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--board", default=rksafe.DEFAULT_BOARD)
    a = ap.parse_args()
    board = rksafe.load_board(a.board)
    fw, total = board["FW_PART_OFFSET"], board["EMMC_SECTORS"]
    (po, fo), (pn, fn) = open_backup(a.old), open_backup(a.new)
    parts = board["parts"]
    ranges = [("loader area", 0, fw), ("parameter area", fw, parts[0][1])]
    for n, o, s in parts:
        ranges.append((n, fw + o, (total - fw - o) if s is None else s))
    print("%-15s %-12s %-12s %-9s %s" % ("range", "eMMC sector", "sectors", "result", "sha256 (old / new)"))
    differ = 0
    for name, start, count in ranges:
        ho, hn = range_hash(po, fo, start, count), range_hash(pn, fn, start, count)
        if ho is None or hn is None:
            st = "not in " + ("both" if ho is None and hn is None else ("old" if ho is None else "new"))
        elif ho == hn:
            st = "MATCH"
        else:
            st = "DIFFERS"
            differ += 1
        print("%-15s 0x%-10x 0x%-10x %-9s %s / %s" % (name, start, count, st,
                                                      (ho or "-")[:12], (hn or "-")[:12]))
    print("%d range(s) differ" % differ)
    return 1 if differ else 0


if __name__ == "__main__":
    sys.exit(main())
