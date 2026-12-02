#!/usr/bin/env bash
# box-tx-pull.sh NAME OUTDIR REMOTE_FILE SHA256 : the laptop pulls one file
# from the box over Ethernet (ssh cat via 192.168.1.11 = box TX), checks its
# sha256 and prints the time; `ethtool -S end0` before and after over the USB
# link (192.168.7.2), and the TX deltas. Read only on the box. Test 7.
# The box's nftables only lets 22/139/445 in from the LAN, so ssh is the
# transport: the throughput includes the box's ssh encryption.
set -u
NAME=$1; OUT=$2; FILE=$3; WANT=$4
export SSH_AUTH_SOCK=${SSH_AUTH_SOCK:-/run/user/1000/keyring/ssh}
USB="ssh -o BatchMode=yes -o ConnectTimeout=8 root@192.168.7.2"
mkdir -p "$OUT"
snap() { timeout 30 $USB "ip link show end0 | head -1; ethtool -S end0" 2>/dev/null > "$OUT/$NAME-ethtool-$1.txt"; }
snap before
echo "== $NAME: laptop pulls $FILE from the box (box TX), $(date +%T)"
t0=$(date +%s.%N)
timeout 1200 ssh -o BatchMode=yes -o ConnectTimeout=8 root@192.168.1.11 "cat $FILE" 2>/dev/null \
  | python3 -I -c '
import hashlib, sys
h=hashlib.sha256(); n=0
while True:
    b=sys.stdin.buffer.read(1<<20)
    if not b: break
    h.update(b); n+=len(b)
print(n, h.hexdigest())' > "$OUT/$NAME-up.raw"
rc=${PIPESTATUS[0]}
t1=$(date +%s.%N)
read -r n sum < "$OUT/$NAME-up.raw"
python3 -I -c "import sys; n=int(sys.argv[1]); dt=float(sys.argv[3])-float(sys.argv[2]); print('up bytes %d seconds %.1f MB/s %.2f ssh-rc %s sha256-ok %s' % (n, dt, n/dt/1e6, sys.argv[4], sys.argv[5]==sys.argv[6]))" "$n" "$t0" "$t1" "$rc" "$sum" "$WANT" | tee "$OUT/$NAME-up.txt"
snap after
python3 -I - "$OUT/$NAME-ethtool-before.txt" "$OUT/$NAME-ethtool-after.txt" <<'EOF' | tee "$OUT/$NAME-delta.txt"
import sys
def rd(p):
    d={}
    for l in open(p):
        k,_,v=l.strip().partition(": ")
        if v.strip().lstrip("-").isdigit(): d[k]=int(v)
    return d
a,b=rd(sys.argv[1]),rd(sys.argv[2])
for k in ("tx_bd_uflo","tx_ok_gt1280","tx_err_gt1280","tx_err_le1280","tx_timeout_restarts","stall_restarts","tx_uflo_lost","tx_uflo_retried"):
    print("%-20s %8d -> %8d  delta %d" % (k, a.get(k,-1), b.get(k,-1), b.get(k,-1)-a.get(k,-1)))
d_err=b.get("tx_err_gt1280",0)-a.get("tx_err_gt1280",0); d_ok=b.get("tx_ok_gt1280",0)-a.get("tx_ok_gt1280",0)
if d_ok+d_err: print("UFLO share of frames > 1280 B: %.2f %%" % (100.0*d_err/(d_ok+d_err)))
EOF
