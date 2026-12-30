#!/usr/bin/env python3
"""Print the kallsyms symbol table of the vendor Linux 3.0.36 kernel image
(uncompressed ARM Image from `rkimg.py unpack-android _bk/boot.img`), as
"address type name" lines, sorted by address. Read only; laptop only.

    python3 -I tools/vendor-kallsyms.py build/vendor/kernel.bin > syms.txt

Layout of the 3.0 tables (scripts/kallsyms.c), with this build's padding:
kallsyms_addresses[n] (u32), zero padding, kallsyms_num_syms (u32, 16-byte
aligned), zero padding, kallsyms_names (len-prefixed token strings),
kallsyms_markers (u32, first = 0), padding, kallsyms_token_table (256
NUL-terminated strings), kallsyms_token_index (256 u16 offsets).
Check of the result on the KIUI-3188 backup: every __initcall_X entry points
at the address of X (see docs/experiments/2026-12-01_1325_live-debug-kit.md).
"""
import struct
import sys


# Little-endian 32-bit word at off.
def u32(data, off):
    return struct.unpack_from("<I", data, off)[0]


# Locate the kallsyms token table and index in a decompressed vendor kernel.
def find_token_table(data):
    # tokens that are single digits stay single characters: "0\0" ... "9\0"
    pos = data.rfind(b"".join(bytes([c]) + b"\0" for c in b"0123456789"))
    if pos < 0:
        raise SystemExit("no kallsyms token table found")
    for tt in range(pos - 4000, pos):
        if data[tt - 1] != 0 or data[tt] == 0:
            continue
        e, offs = tt, []
        for _ in range(256):
            offs.append(e - tt)
            e = data.index(b"\0", e) + 1
        for d in range(16):
            if list(struct.unpack_from("<256H", data, e + d)) == offs:
                return tt, [data[tt + o:data.index(b"\0", tt + o)] for o in offs]
    raise SystemExit("token index not found")


def main(path):
    data = open(path, "rb").read()
    tt, tokens = find_token_table(data)
    # markers: u32 array ending (before padding) right below the token table, first entry 0
    m = (tt & ~3) - 4
    while u32(data, m) == 0:
        m -= 4
    mend = m + 4
    while u32(data, m) != 0:
        m -= 4
    markers, nmark = m, (mend - m) // 4

    def names_end(start, n):
        o = start
        for _ in range(n):
            if o >= markers:
                return None
            o += data[o] + 1
        return o

    for cand in range(markers - 16, markers - 0x400000, -4):
        n = u32(data, cand)
        if not (nmark - 1) * 256 < n <= nmark * 256:
            continue
        start = cand + 4
        while data[start] == 0:          # padding (a name length is never 0)
            start += 1
        end = names_end(start, n)
        if end is not None and markers - 256 < end <= markers:
            break
    else:
        raise SystemExit("kallsyms_num_syms not found")
    ae = cand - 4
    while u32(data, ae) == 0:
        ae -= 4
    addrs = struct.unpack_from("<%dI" % n, data, ae + 4 - 4 * n)
    o = start
    for i in range(n):
        ln = data[o]
        s = b"".join(tokens[b] for b in data[o + 1:o + 1 + ln])
        o += ln + 1
        print("%08x %s %s" % (addrs[i], chr(s[0]), s[1:].decode("latin1")))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
