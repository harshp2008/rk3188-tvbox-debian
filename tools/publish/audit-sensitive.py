#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Scan EVERY blob in a git repository's history (all refs) for personal or
sensitive data before publishing it. Prints one block per category with the
paths, a count and a few samples, then a short summary. Exit 1 if any
"must be zero" category has hits.

  tools/publish/audit-sensitive.py REPO [--literals FILE] [--skip-binary]

--literals FILE: one literal string per line (your Wi-Fi name, serial number,
MAC ...): kept in a git-ignored file, never in the repo. Each hit is fatal.
"""
import argparse
import collections
import ipaddress
import re
import subprocess
import sys

PATTERNS = {
    # fatal: must be zero in a published copy
    "private-key": (rb"-----BEGIN [A-Z ]*PRIVATE KEY-----", True),
    "ssh-public-key": (rb"(?:ssh-(?:rsa|ed25519|dss)|ecdsa-sha2-nistp\d+) AAAA[0-9A-Za-z+/]{20,}", True),
    "token": (rb"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|xox[abp]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{32,})\b", True),
    "android-serial": (rb"ro\.(?:boot\.)?serialno\]?: ?\[?[A-Za-z0-9]{6,}", True),
    "android-id-hostname": (rb"android-[0-9a-f]{16}\b", True),
    "ipv6-global": (rb"(?<![0-9a-fA-F:])(?:2[0-9a-fA-F]{3}|3[0-9a-fA-F]{3}):[0-9a-fA-F]{1,4}:[0-9a-fA-F]{1,4}:[0-9a-fA-F:]+", None),
    "wifi-ssid": (rb"(?i)(?:set ssid \[[^\]]*\]|\bssid[=:]\s*\S+|wpa_passphrase|psk=)", True),
    "home-path": (rb"/home/[a-z_][a-z0-9_-]*", True),
    # review: listed, judged by a person
    "password-word": (rb"(?i)(?:passw(?:or)?d|passwd|secret|api[_-]?key)\s*[:=]\s*\S+", False),
    "mac": (rb"(?<![0-9a-fA-F:])(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}(?![0-9a-fA-F:])", False),
    "ipv4": (rb"\b(?:\d{1,3}\.){3}\d{1,3}\b", None),
    "email": (rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,}\b", False),
}
HARMLESS_MACS = {b"00:00:00:00:00:00", b"ff:ff:ff:ff:ff:ff"}
# well-known resolvers, a version number, and 192.168.7.2 (the box on the USB
# link) with leading characters lost in two serial captures: exact strings only
HARMLESS_IPV4 = {b"1.1.1.1", b"8.8.8.8", b"9.9.9.9", b"49.0.0.0", b"92.168.7.2", b"2.168.7.2"}
# the placeholders tools/publish/filter.py puts in (not personal data)
PLACEHOLDERS = (b"XXXXXXXXXX", b"android-0000000000000000", b"example-ssid", b"<home>", b"<repo>",
                b"<vendor-backup")


def classify_ip(cat, s):
    """ipv4/ipv6: fatal only for public (global) addresses, except well-known resolvers."""
    try:
        a = ipaddress.ip_address(s.decode().split("/")[0])
    except ValueError:
        return None
    if cat == "ipv4":
        if not a.is_global or s in HARMLESS_IPV4:
            return False
        return True
    return a.is_global and not s.lower().startswith(b"2001:db8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo")
    ap.add_argument("--literals")
    ap.add_argument("--skip-binary", action="store_true", help="skip blobs with NUL bytes")
    a = ap.parse_args()

    pats = dict(PATTERNS)
    if a.literals:
        with open(a.literals, "rb") as f:
            for i, line in enumerate(f.read().splitlines()):
                if line.strip():
                    pats["literal-%d" % i] = (re.escape(line.strip()), True)
    rx = {k: re.compile(v[0]) for k, v in pats.items()}

    objs = subprocess.run(["git", "-C", a.repo, "rev-list", "--objects", "--all"],
                          capture_output=True, check=True).stdout.decode().splitlines()
    paths = collections.defaultdict(set)
    for line in objs:
        sha, _, path = line.partition(" ")
        if path:
            paths[sha].add(path)
    p = subprocess.Popen(["git", "-C", a.repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    hits = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, set()]))
    fatal = collections.Counter()
    big = []
    for sha in paths:
        p.stdin.write(sha.encode() + b"\n")
        p.stdin.flush()
        typ, size = p.stdout.readline().split()[1:3]
        data = p.stdout.read(int(size))
        p.stdout.read(1)
        if typ != b"blob":
            continue
        if int(size) > 5 << 20:
            big.extend((int(size), x) for x in paths[sha])
        if a.skip_binary and b"\0" in data:
            continue
        if paths[sha] <= {"tools/publish/audit-sensitive.py"}:
            continue   # its own search patterns
        for k, r in rx.items():
            for m in r.finditer(data):
                s = m.group(0)
                is_fatal = pats[k][1]
                if k == "mac" and s.lower() in HARMLESS_MACS:
                    continue
                if any(x in s for x in PLACEHOLDERS):
                    continue
                if is_fatal is None:
                    is_fatal = classify_ip(k, s)
                    if is_fatal is None:
                        continue
                    if not is_fatal and k == "ipv6-global":
                        continue
                key = k + (" (FATAL)" if is_fatal else "")
                for path in paths[sha]:
                    h = hits[key][path]
                    h[0] += 1
                    if len(h[1]) < 4:
                        h[1].add(s[:70].decode("latin1"))
                if is_fatal:
                    fatal[k] += 1
    for k in sorted(hits):
        print("=== %s" % k)
        for path, (n, samples) in sorted(hits[k].items()):
            print("  %s  n=%d  e.g. %s" % (path, n, sorted(samples)))
    if big:
        print("=== blobs over 5 MiB")
        for size, path in sorted(set(big), reverse=True)[:50]:
            print("  %s  %d bytes" % (path, size))
    print()
    print("SUMMARY: %d fatal categories: %s" % (len(fatal), dict(fatal) or "none"))
    return 1 if fatal or big else 0


if __name__ == "__main__":
    sys.exit(main())
