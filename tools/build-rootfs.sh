#!/usr/bin/env bash
# Build the Debian 13 "trixie" armhf root filesystem image for the RK3188 box
# WITHOUT root: debootstrap --foreign under fakeroot, then mke2fs -d in the
# same fakeroot session (so owners, modes and device nodes are right).
#
# The package CONFIGURATION (debootstrap --second-stage) cannot run on the
# laptop without root or qemu-user + binfmt; it runs natively on the box at
# first boot (initramfs/init, function first_boot), followed by
# /usr/local/sbin/rk3188-firstboot from rootfs/overlay.
#
# Usage:  tools/build-rootfs.sh tree     # download + first stage + overlay
#         tools/build-rootfs.sh image    # pack build/rootfs/rootfs.img (8 GiB sparse)
#         tools/build-rootfs.sh check    # read-only checks of the image
#         tools/build-rootfs.sh all
# Output (git-ignored): build/rootfs/{tree,fakeroot.state,rootfs.img,ROOTFS-INFO.txt}
# Never uses sudo; never writes outside build/.
set -euo pipefail
source "$(dirname "$0")/env.sh"
if [ "$(id -u)" = 0 ]; then echo "do not run this as root"; exit 1; fi
umask 022   # the image must not inherit a group-writable umask (bug found 2026-12-01)

SUITE=trixie
MIRROR=http://deb.debian.org/debian
TOOLS=$REPO/build/rootfs-tools
RFS=$REPO/build/rootfs
TREE=$RFS/tree
STATE=$RFS/fakeroot.state
IMG=$RFS/rootfs.img
IMG_SIZE=8G
LABEL=rootfs
BUILD_DATE="2026-12-01 13:00:00"
# Depends are resolved by debootstrap; Recommends are NOT installed.
INCLUDE=systemd,systemd-sysv,systemd-resolved,systemd-timesyncd,udev,dbus,libpam-systemd,\
openssh-server,samba,iproute2,iputils-ping,ethtool,i2c-tools,usbutils,procps,\
e2fsprogs,ca-certificates,less,nano,netbase

DEBOOTSTRAP=$TOOLS/root/usr/sbin/debootstrap
KEYRING=$TOOLS/root/usr/share/keyrings/debian-archive-keyring.gpg

tools() {
	mkdir -p "$TOOLS/debs"
	if [ ! -x "$DEBOOTSTRAP" ] || [ ! -s "$KEYRING" ]; then
		# plain .deb downloads from the laptop's own (Ubuntu) apt sources,
		# extracted into build/ - nothing is installed on the laptop
		( cd "$TOOLS/debs" && apt-get download debootstrap debian-archive-keyring )
		for d in "$TOOLS"/debs/*.deb; do dpkg-deb -x "$d" "$TOOLS/root"; done
	fi
	sha256sum "$TOOLS"/debs/*.deb
	command -v fakeroot >/dev/null || { echo "fakeroot missing"; exit 1; }
}

tree() {
	tools
	if [ -e "$TREE" ]; then
		echo "$TREE exists; remove build/rootfs first for a clean build"; exit 1
	fi
	mkdir -p "$RFS"
	echo "== first stage: debootstrap --foreign (download + verify + unpack the required set)"
	# The bookworm archive key in the keyring signs trixie's InRelease (checked 2026-12-01).
	DEBOOTSTRAP_DIR=$TOOLS/root/usr/share/debootstrap \
	fakeroot -s "$STATE" -- "$DEBOOTSTRAP" --foreign --arch=armhf --variant=minbase \
		--keyring="$KEYRING" --include="$INCLUDE" \
		"$SUITE" "$TREE" "$MIRROR" 2>&1 | tee "$RFS/debootstrap-first-stage.log"
	[ -x "$TREE/debootstrap/debootstrap" ] || { echo "first stage failed"; exit 1; }

	echo "== overlay (rootfs/overlay) + local settings"
	fakeroot -i "$STATE" -s "$STATE" -- bash -euo pipefail -c '
		TREE=$1 REPO=$2 BUILD_DATE=$3
		umask 022
		# debootstrap copied the LAPTOP hostname and resolv.conf: drop them
		rm -f "$TREE/etc/hostname" "$TREE/etc/resolv.conf"
		cp -a --no-preserve=ownership "$REPO/rootfs/overlay/." "$TREE/"
		# git checkouts carry the user umask: force 644/755 on what we copied
		( cd "$REPO/rootfs/overlay" && find . -mindepth 1 ) | while read -r f; do
			chmod go-w "$TREE/$f"
		done
		chown -R 0:0 "$TREE/etc/hostname" "$TREE/etc/hosts" "$TREE/etc/fstab" \
			"$TREE/etc/systemd/network" "$TREE/etc/ssh" "$TREE/etc/systemd/system" \
			"$TREE/etc/systemd/journald.conf.d" "$TREE/usr/local/sbin/rk3188-firstboot" \
			"$TREE/usr/local/sbin/rk3188-tty-hangup"
		chmod 755 "$TREE/usr/local/sbin/rk3188-firstboot" "$TREE/usr/local/sbin/rk3188-tty-hangup"
		chmod 644 "$TREE/etc/ssh/sshd_config.d/10-rk3188.conf"
		echo "$BUILD_DATE" > "$TREE/etc/rk3188-build-date"
		# a placeholder resolv.conf until systemd-resolved takes over
		echo "nameserver 1.1.1.1" > "$TREE/etc/resolv.conf"
		# laptop PUBLIC keys only (never a private key)
		mkdir -p "$TREE/root/.ssh"
		chmod 700 "$TREE/root/.ssh"
		: > "$TREE/root/.ssh/authorized_keys"
		for k in "$HOME"/.ssh/*.pub; do
			[ -f "$k" ] || continue
			case "$k" in *.pub) ;; *) continue ;; esac
			head -c 16 "$k" | grep -q "^ssh-\|^ecdsa-\|^sk-" || continue
			cat "$k" >> "$TREE/root/.ssh/authorized_keys"
		done
		if [ -s "$TREE/root/.ssh/authorized_keys" ]; then
			chmod 600 "$TREE/root/.ssh/authorized_keys"
		else
			rm -f "$TREE/root/.ssh/authorized_keys"
		fi
	' _ "$TREE" "$REPO" "$BUILD_DATE"
	if [ -s "$TREE/root/.ssh/authorized_keys" ]; then
		echo "authorized_keys: $(grep -c . "$TREE/root/.ssh/authorized_keys") public key(s) from ~/.ssh/*.pub"
	else
		echo "NOTE: no ~/.ssh/*.pub on this laptop: the image has NO authorized key."
		echo "      Add one later without root: tools/rootfs-add-key.sh ~/.ssh/<key>.pub"
	fi
	du -sh "$TREE"
	ls "$TREE/var/cache/apt/archives" | grep -c '\.deb$' | sed 's/^/debs waiting for the second stage: /'
}

image() {
	[ -x "$TREE/debootstrap/debootstrap" ] || { echo "run: $0 tree"; exit 1; }
	rm -f "$IMG"
	truncate -s "$IMG_SIZE" "$IMG"
	echo "== mke2fs -d (ext4, label $LABEL, $IMG_SIZE sparse) under the same fakeroot state"
	fakeroot -i "$STATE" -- /usr/sbin/mke2fs -q -F -t ext4 -L "$LABEL" -m 1 \
		-E root_owner=0:0 -d "$TREE" "$IMG"
	ls -ls "$IMG"
}

check() {
	[ -f "$IMG" ] || { echo "no image"; exit 1; }
	echo "== e2fsck -fn (read-only)"
	/usr/sbin/e2fsck -fn "$IMG"
	echo "== debugfs spot checks (read-only)"
	/usr/sbin/debugfs -R "stat /debootstrap/debootstrap" "$IMG" 2>/dev/null | grep -E "Mode|User" | head -2
	/usr/sbin/debugfs -R "stat /usr/bin/passwd" "$IMG" 2>/dev/null | grep -E "Mode|User" | head -2 || true
	/usr/sbin/debugfs -R "stat /dev/null" "$IMG" 2>/dev/null | grep -E "Type|Mode|User|Device" | head -3
	/usr/sbin/debugfs -R "ls -l /usr/local/sbin" "$IMG" 2>/dev/null
	/usr/sbin/debugfs -R "cat /etc/hostname" "$IMG" 2>/dev/null
	/usr/sbin/dumpe2fs -h "$IMG" 2>/dev/null | grep -E "volume name|Block count|Block size|Filesystem features|Free blocks"
	{
		echo "image: build/rootfs/rootfs.img"
		echo "apparent size: $(stat -c %s "$IMG") bytes; allocated on disk: $(du -k "$IMG" | cut -f1) KiB"
		echo "sha256: $(sha256sum "$IMG" | cut -d' ' -f1)"
		echo "label: $(/usr/sbin/dumpe2fs -h "$IMG" 2>/dev/null | sed -n 's/^Filesystem volume name: *//p')"
		echo "uuid:  $(/usr/sbin/dumpe2fs -h "$IMG" 2>/dev/null | sed -n 's/^Filesystem UUID: *//p')"
		echo "suite: $SUITE armhf (debootstrap first stage only; second stage runs on the box)"
		echo "debs in /var/cache/apt/archives: $(ls "$TREE/var/cache/apt/archives" | grep -c '\.deb$')"
		echo "tree size: $(du -sb "$TREE" | cut -f1) bytes"
		echo "built: $(date -u +%Y-%m-%dT%H:%MZ) on the laptop with tools/build-rootfs.sh"
	} | tee "$RFS/ROOTFS-INFO.txt"
}

case "${1:-all}" in
	tree) tree ;;
	image) image ;;
	check) check ;;
	all) tree; image; check ;;
	*) echo "usage: $0 tree|image|check|all"; exit 1 ;;
esac
