#!/bin/bash
# Install the ttyGS0 shutdown fix on a RUNNING box's root filesystem over ssh
# (for a root that was built before the fix, e.g. emmcroot copied 2026-12-03).
# A new rootfs build gets the same files from rootfs/overlay.
#
#   tools/box/box-install-ttygs0-stop.sh [root@192.168.7.2]
#
# Copies 4 files from rootfs/overlay, sets modes, reloads systemd and starts
# the helper unit. Writes only to the box's running root (/etc/systemd/system,
# /usr/local/sbin); check `findmnt /` first if that matters (the pen drive is
# the rescue system: do not run this against it unless you mean to).
# Why: docs/experiments/2026-12-04_1300_gadget-console-and-pendrive-resets.md
set -euo pipefail
BOX=${1:-root@192.168.7.2}
OV=$(cd "$(dirname "$0")/../../rootfs/overlay" && pwd)
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=5 "$BOX")
files=(
	"etc/systemd/system/serial-getty@ttyGS0.service.d/20-rk3188-stop-session.conf"
	"etc/systemd/system/rk3188-ttyGS0-hangup.service"
	"etc/systemd/system/session-.scope.d/20-rk3188-ttyGS0-order.conf"
	"usr/local/sbin/rk3188-tty-hangup"
)
echo "box root: $("${SSH[@]}" 'findmnt -no SOURCE /')"
"${SSH[@]}" "mkdir -p '/etc/systemd/system/serial-getty@ttyGS0.service.d' /etc/systemd/system/session-.scope.d /usr/local/sbin"
for f in "${files[@]}"; do
	scp -q -o BatchMode=yes "$OV/$f" "$BOX:/$f"
done
"${SSH[@]}" "chmod 644 '/etc/systemd/system/serial-getty@ttyGS0.service.d/20-rk3188-stop-session.conf' \
	/etc/systemd/system/rk3188-ttyGS0-hangup.service /etc/systemd/system/session-.scope.d/20-rk3188-ttyGS0-order.conf
	chmod 755 /usr/local/sbin/rk3188-tty-hangup
	sync; systemctl daemon-reload; systemctl start rk3188-ttyGS0-hangup.service
	systemctl is-active rk3188-ttyGS0-hangup.service
	systemctl show -p DropInPaths --value serial-getty@ttyGS0.service"
for f in "${files[@]}"; do
	l=$(sha256sum "$OV/$f" | cut -d' ' -f1)
	r=$("${SSH[@]}" "sha256sum '/$f'" | cut -d' ' -f1)
	[ "$l" = "$r" ] && echo "OK   /$f" || { echo "DIFF /$f"; exit 1; }
done
