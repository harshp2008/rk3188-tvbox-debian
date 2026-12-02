#!/bin/sh
# box-rmii-loop.sh: runs ON THE BOX as root, from the directory that holds
# ./mii (build/debugkit/mii), ./busybox (build/busybox-obj/busybox, for
# devmem) and box-rmii-loop.py.
#   box-rmii-loop.sh COUNT SIZES [PPS] [SETTING ...]
# Puts the RTL8201F into digital loopback (forced 100/Full, BMCR 0x6100),
# applies each SETTING, runs box-rmii-loop.py, then ALWAYS restores every
# SETTING to the value read before, BMCR 0x2100 and autoneg on.
# SETTING forms:
#   P:R:V         RTL8201F page P register R = V   (e.g. 7:16:0x0dfa, 7:24:1)
#   grf:OFF:M:V   GRF (0x20008000) + OFF, masked write of V under mask M
#                 (e.g. grf:0x100:0xf:0xa = GRF_IO_CON3 bits 3:0 = 0xa)
# Control must be over the USB link: Ethernet is unusable while this runs.
set -u
IF=end0
COUNT=$1; SIZES=$2; PPS=${3:-2000}
shift 2; [ $# -gt 0 ] && shift
cd "$(dirname "$0")"
RESTORE=""
rd_phy() { ./mii -i $IF pr "$1" "$2" | sed -n 's/.*= //p'; }
restore() {
	trap - EXIT INT TERM
	./mii -i $IF w 0 0x2100 >/dev/null
	for r in $RESTORE; do
		case $r in
		grf:*)	off=$(echo "$r" | cut -d: -f2); m=$(echo "$r" | cut -d: -f3); v=$(echo "$r" | cut -d: -f4)
			./busybox devmem $((0x20008000 + off)) 32 $(( (m << 16) | (v & m) )) ;;
		*)	./mii -i $IF pw $(echo "$r" | tr : ' ') >/dev/null ;;
		esac
	done
	ethtool -s $IF autoneg on
	echo "restored: BMCR $(./mii -i $IF r 0 | sed -n 's/.*= \(0x[0-9a-f]*\).*/\1/p') p7r16 $(rd_phy 7 16) p7r24 $(rd_phy 7 24) IO_CON3 $(./busybox devmem 0x20008100 32) autoneg on"
}
trap restore EXIT INT TERM
ethtool -s $IF autoneg off speed 100 duplex full
sleep 3
for s in "$@"; do
	case $s in
	grf:*)	off=$(echo "$s" | cut -d: -f2); m=$(echo "$s" | cut -d: -f3); v=$(echo "$s" | cut -d: -f4)
		old=$(./busybox devmem $((0x20008000 + off)) 32)
		RESTORE="grf:$off:$m:$((old & m)) $RESTORE"
		./busybox devmem $((0x20008000 + off)) 32 $(( (m << 16) | (v & m) ))
		echo "GRF+$off: $old -> $(./busybox devmem $((0x20008000 + off)) 32)" ;;
	*)	p=$(echo "$s" | cut -d: -f1); r=$(echo "$s" | cut -d: -f2); v=$(echo "$s" | cut -d: -f3)
		old=$(rd_phy "$p" "$r")
		RESTORE="$p:$r:$old $RESTORE"
		./mii -i $IF pw "$p" "$r" "$v" >/dev/null
		echo "phy p$p r$r: $old -> $(rd_phy "$p" "$r")" ;;
	esac
done
./mii -i $IF w 0 0x6100 >/dev/null
sleep 3
echo "BMCR $(./mii -i $IF r 0 | sed -n 's/.*= \(0x[0-9a-f]*\).*/\1/p') carrier $(cat /sys/class/net/$IF/carrier)"
python3 ./box-rmii-loop.py $IF "$COUNT" "$SIZES" "$PPS"
