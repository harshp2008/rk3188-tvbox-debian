#!/usr/bin/env python3
"""Compare two directory trees on one filesystem each (read only): for every
path, type, mode, uid, gid, size, mtime (ns), link count, symlink target,
device numbers, xattrs (incl. POSIX ACLs), and sha256 of regular files.
Hard links are compared as groups (same set of paths sharing an inode).
Usage: box-tree-compare.py A B   (run on the box, e.g. the pen drive bind
mount and the eMMC copy). Prints differences and a summary; exit 0 always."""
import hashlib
import os
import stat
import sys


# Metadata and content hash of everything on one filesystem under root,
# plus the groups of hard-linked files.
def walk(root):
    out, inodes = {}, {}
    dev = os.lstat(root).st_dev
    for d, dirs, files in os.walk(root):
        keep = []
        for n in dirs:
            p = os.path.join(d, n)
            if os.lstat(p).st_dev == dev:
                keep.append(n)
            files.append(n)  # record the directory entry itself
        dirs[:] = keep
        for n in files:
            p = os.path.join(d, n)
            rel = os.path.relpath(p, root)
            st = os.lstat(p)
            if st.st_dev != dev and not stat.S_ISDIR(st.st_mode):
                continue
            rec = {
                "mode": oct(st.st_mode), "uid": st.st_uid, "gid": st.st_gid,
                "mtime": st.st_mtime_ns,
            }
            try:
                rec["xattr"] = {k: os.getxattr(p, k, follow_symlinks=False).hex()
                                for k in sorted(os.listxattr(p, follow_symlinks=False))}
            except OSError as e:
                rec["xattr"] = "ERR %s" % e
            if stat.S_ISREG(st.st_mode):
                rec["size"] = st.st_size
                h = hashlib.sha256()
                with open(p, "rb") as f:
                    for b in iter(lambda: f.read(1 << 20), b""):
                        h.update(b)
                rec["sha256"] = h.hexdigest()
                if st.st_nlink > 1:
                    inodes.setdefault(st.st_ino, []).append(rel)
            elif stat.S_ISLNK(st.st_mode):
                rec["target"] = os.readlink(p)
            elif stat.S_ISCHR(st.st_mode) or stat.S_ISBLK(st.st_mode):
                rec["rdev"] = st.st_rdev
            if not stat.S_ISDIR(st.st_mode):
                rec["nlink"] = st.st_nlink
            out[rel] = rec
    groups = sorted(tuple(sorted(v)) for v in inodes.values())
    return out, groups


def main(a, b):
    ta, ga = walk(a)
    tb, gb = walk(b)
    only_a = sorted(set(ta) - set(tb))
    only_b = sorted(set(tb) - set(ta))
    diff = []
    for k in sorted(set(ta) & set(tb)):
        fa, fb = ta[k], tb[k]
        keys = sorted(set(fa) | set(fb))
        d = [x for x in keys if fa.get(x) != fb.get(x)]
        if d:
            diff.append((k, d, {x: (fa.get(x), fb.get(x)) for x in d if x != "xattr"}))
    print("entries: A %d, B %d; regular files A %d (%d bytes)" % (
        len(ta), len(tb), sum(1 for v in ta.values() if "sha256" in v),
        sum(v.get("size", 0) for v in ta.values())))
    print("xattrs on A: %d entries carry xattrs (%s)" % (
        sum(1 for v in ta.values() if isinstance(v["xattr"], dict) and v["xattr"]),
        ", ".join(sorted({k for v in ta.values() if isinstance(v["xattr"], dict) for k in v["xattr"]})) or "none"))
    print("hard-link groups: A %d, B %d, identical: %s" % (len(ga), len(gb), ga == gb))
    print("only in A (%d):" % len(only_a))
    for k in only_a:
        print("  -", k)
    print("only in B (%d):" % len(only_b))
    for k in only_b:
        print("  +", k)
    print("differing (%d):" % len(diff))
    for k, d, v in diff:
        print("  ~", k, d, v)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
