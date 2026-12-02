#!/usr/bin/env bash
# (copied from the 2026-12-02 test-6 prechecks; needs the laptop http.server:
#  cd <dir with 20m.bin> && python3 -m http.server 8077 --bind 192.168.1.32
#  and the same file as /dev/shm/up.bin on the box)
# run-check.sh NAME OUTDIR : one measurement on the box (test 6 running).
#  1. ethtool -S end0 (over the USB link)
#  2. box downloads 20 MB from the laptop's http.server over Ethernet (box RX)
#  3. laptop pulls 20 MB from the box over Ethernet via ssh cat (box TX)
#  4. ethtool -S end0 again
# Control and counters always go over 192.168.7.2 (USB), never over Ethernet.
set -u
NAME=$1; OUT=$2
export SSH_AUTH_SOCK=/run/user/1000/keyring/ssh
USB="ssh -o BatchMode=yes -o ConnectTimeout=8 root@192.168.7.2"
WANT=${WANT:-313fff73163f86cfabe1ea4bcb3866da9eaf593062ee1a1e111a7703471e7a85}
mkdir -p "$OUT"
snap() { timeout 30 $USB "ip link show end0 | head -1; ethtool -S end0; grep -A1 ^Tcp: /proc/net/snmp" 2>/dev/null > "$OUT/$NAME-ethtool-$1.txt"; }

snap before
echo "== $NAME: box downloads (box RX), $(date +%T)"
timeout 200 $USB 'python3 - <<EOF
import hashlib, time, urllib.request
t=time.time(); h=hashlib.sha256(); n=0
try:
    r=urllib.request.urlopen("http://192.168.1.32:8077/20m.bin", timeout=30)
    while True:
        b=r.read(65536)
        if not b: break
        h.update(b); n+=len(b)
    res="done"
except Exception as e:
    res="ERROR %r" % e
dt=time.time()-t
print("down bytes %d seconds %.1f MB/s %.2f %s sha256 %s" % (n, dt, n/dt/1e6, res, h.hexdigest()))
EOF' 2>/dev/null | tee "$OUT/$NAME-down.txt"
echo "== $NAME: laptop pulls from the box (box TX), $(date +%T)"
t0=$(date +%s.%N)
timeout 200 ssh -o BatchMode=yes -o ConnectTimeout=8 root@192.168.1.11 'cat /dev/shm/up.bin' 2>/dev/null \
  | python3 -I -c '
import hashlib, sys
h=hashlib.sha256(); n=0
while True:
    b=sys.stdin.buffer.read(65536)
    if not b: break
    h.update(b); n+=len(b)
print(n, h.hexdigest())' > "$OUT/$NAME-up.raw"
rc=${PIPESTATUS[0]}
t1=$(date +%s.%N)
read -r n sum < "$OUT/$NAME-up.raw"
python3 -I -c "import sys; n=int(sys.argv[1]); dt=float(sys.argv[3])-float(sys.argv[2]); print('up bytes %d seconds %.1f MB/s %.2f ssh-rc %s sha256-ok %s' % (n, dt, n/dt/1e6, sys.argv[4], sys.argv[5]=='$WANT'))" "$n" "$t0" "$t1" "$rc" "$sum" | tee "$OUT/$NAME-up.txt"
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
for k in ("tx_bd_uflo","tx_ok_gt1280","tx_err_gt1280","tx_ok_le1280","tx_err_le1280","tx_ok_le128","rx_ok_gt1280","tx_repolls","tx_timeout_restarts","stall_restarts","tx_bd_ltcl","tx_bd_defr","tx_bd_drop","tx_bd_crls"):
    print("%-20s %8d -> %8d  delta %d" % (k, a.get(k,-1), b.get(k,-1), b.get(k,-1)-a.get(k,-1)))
d_err=b.get("tx_err_gt1280",0)-a.get("tx_err_gt1280",0); d_ok=b.get("tx_ok_gt1280",0)-a.get("tx_ok_gt1280",0)
if d_ok+d_err: print("UFLO share of frames > 1280 B: %.2f %%" % (100.0*d_err/(d_ok+d_err)))
EOF
