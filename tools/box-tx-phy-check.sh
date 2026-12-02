#!/usr/bin/env bash
# box-tx-phy-check.sh NAME OUTDIR P7R16 : one box-tx-check.sh run (20 MB box
# RX + 20 MB box TX over Ethernet) with RTL8201F page 7 reg 16 (RMSR) set to
# P7R16 for the duration, then put back to what it was. Also prints TCP
# OutSegs / RetransSegs deltas of the box. Control over the USB link only.
# Needs on the box: /root/rmii/mii (build/debugkit/mii), /dev/shm/up.bin;
# on the laptop: python3 -m http.server 8077 --bind 192.168.1.32 serving
# 20m.bin; env WANT = sha256 of the box's /dev/shm/up.bin.
set -u
NAME=$1; OUT=$2; VAL=$3
export SSH_AUTH_SOCK=/run/user/1000/keyring/ssh
USB="ssh -o BatchMode=yes -o ConnectTimeout=8 root@192.168.7.2"
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$OUT"
old=$(timeout 30 $USB "/root/rmii/mii -i end0 pr 7 16" 2>/dev/null | sed -n 's/.*= //p')
[ -n "$old" ] || { echo "cannot read p7r16"; exit 1; }
restore() { timeout 30 $USB "/root/rmii/mii -i end0 pw 7 16 $old >/dev/null; /root/rmii/mii -i end0 pr 7 16" 2>/dev/null | sed 's/^/restored: /'; }
trap restore EXIT
timeout 30 $USB "/root/rmii/mii -i end0 pw 7 16 $VAL" 2>/dev/null | tee "$OUT/$NAME-phy.txt"
sleep 2
"$here/box-tx-check.sh" "$NAME" "$OUT"
python3 -I - "$OUT/$NAME-ethtool-before.txt" "$OUT/$NAME-ethtool-after.txt" <<'EOF' | tee -a "$OUT/$NAME-delta.txt"
import sys
def tcp(p):
    l = [x.split() for x in open(p) if x.startswith("Tcp:")]
    return dict(zip(l[0][1:], map(int, l[1][1:])))
a, b = tcp(sys.argv[1]), tcp(sys.argv[2])
o = b["OutSegs"] - a["OutSegs"]; r = b["RetransSegs"] - a["RetransSegs"]
print("TCP OutSegs +%d RetransSegs +%d  retrans %.2f %%" % (o, r, 100.0 * r / max(o, 1)))
EOF
