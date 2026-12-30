#!/usr/bin/env bash
# READ-ONLY safety check before writing the rootfs image to a USB pen drive.
# It writes nothing and needs no root. If every check passes it prints the
# single sudo dd command to run; otherwise it explains what is wrong.
#
#   tools/pendrive-guard.sh /dev/sdX [image]
#
# Checks: whole-disk block device, on USB, about 32 GB (28..34 GB), not the
# disk holding /, /home or /boot, nothing on it mounted, image present and
# smaller than the drive. A drive that does not report itself removable only
# gets a note.
set -euo pipefail
REPO=$(cd "$(dirname "$0")/.." && pwd)
DEV=${1:?usage: $0 /dev/sdX [image]}
IMG=${2:-$REPO/build/rootfs/rootfs.img}
MIN=28000000000
MAX=34000000000
fail() { echo "REFUSED: $*"; exit 1; }

[ -b "$DEV" ] || fail "$DEV is not a block device"
[ -f "$IMG" ] || fail "image $IMG not found (tools/build-rootfs.sh all)"
type=$(lsblk -dno TYPE "$DEV")
[ "$type" = disk ] || fail "$DEV is a '$type', give the WHOLE disk (e.g. /dev/sdb, not /dev/sdb1)"
tran=$(lsblk -dno TRAN "$DEV" | tr -d ' ')
[ "$tran" = usb ] || fail "$DEV is not on USB (transport '$tran')"
rm_=$(lsblk -dno RM "$DEV" | tr -d ' ')
[ "$rm_" = 1 ] || echo "note: $DEV does not report itself removable (some sticks do not); continuing"
size=$(lsblk -dbno SIZE "$DEV" | tr -d ' ')
{ [ "$size" -ge "$MIN" ] && [ "$size" -le "$MAX" ]; } || fail "$DEV is $size bytes, not about 32 GB ($MIN..$MAX)"
for m in / /home /boot; do
	src=$(findmnt -no SOURCE --target "$m" 2>/dev/null || true)
	case "$src" in "$DEV"*) fail "$DEV holds $m of THIS laptop" ;; esac
done
mounted=$(lsblk -nro NAME,MOUNTPOINTS "$DEV" | awk 'NF > 1 {print "/dev/" $1 " on " $2}')
[ -z "$mounted" ] || fail "something on $DEV is mounted: $mounted  -> unmount it first: udisksctl unmount -b /dev/<partition>"
isz=$(stat -c %s "$IMG")
[ "$isz" -lt "$size" ] || fail "image ($isz bytes) is not smaller than $DEV ($size bytes)"
pttype=$(lsblk -dno PTTYPE "$DEV" | tr -d ' ')

echo "== $DEV passes the checks:"
lsblk -o NAME,SIZE,TYPE,TRAN,RM,MODEL,VENDOR,PTTYPE,FSTYPE,LABEL,MOUNTPOINTS "$DEV"
echo "size $size bytes; image $isz bytes ($IMG)"
if [ "$pttype" = gpt ]; then
	echo
	echo "NOTE: $DEV has a GPT. dd overwrites the start of the disk only; the backup GPT at the"
	echo "end would survive. Remove all old signatures first (destroys everything on $DEV):"
	echo "    sudo wipefs -a $DEV"
fi
echo
echo "Everything on $DEV ($(lsblk -dno MODEL "$DEV" | sed 's/ *$//'), $size bytes) will be DESTROYED. Command:"
echo
echo "    sudo dd if=$IMG of=$DEV bs=4M conv=fsync status=progress && sync"
echo
