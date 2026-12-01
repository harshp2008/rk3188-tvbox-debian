#!/usr/bin/env bash
# SUPERSEDED 2026-12-01 by tools/build-rootfs.sh (rootless, systemd, test-2 kernel); kept for the record.
# Second-stage root filesystem recipe (OPTIONAL, section 3.8). NOT RUN by the
# experiment: debootstrap and qemu-user-static are not installed on the laptop,
# and installing them needs sudo. This script never uses sudo and never runs as
# root; it only checks for the tools and prints the exact commands for Harsh.
set -euo pipefail
if [ "$(id -u)" = 0 ]; then echo "do not run this as root"; exit 1; fi

have() { command -v "$1" >/dev/null 2>&1; }
missing=""
have debootstrap || missing="$missing debootstrap"
have qemu-arm-static || [ -e /usr/libexec/qemu-binfmt/arm-binfmt-P ] || missing="$missing qemu-user-static"

cat <<'EOF'
=== Debian 13 "trixie" armhf root filesystem for the RK3188 test kernel ===

Everything below needs root, so it is printed, not run. Target: an SD card
or USB stick whose partition 1 is ext4 labelled "rootfs" (the test initramfs
switches to it automatically when it exists).

# 0. tools (one time)
sudo apt install debootstrap qemu-user-static binfmt-support

# 1. build the tree in a scratch dir (not on the card yet)
R=/var/tmp/rk3188-rootfs
sudo debootstrap --arch=armhf --foreign \
     --include=sysvinit-core,ifupdown,isc-dhcp-client,openssh-server,ca-certificates \
     --exclude=systemd-sysv trixie "$R" http://deb.debian.org/debian
sudo chroot "$R" /debootstrap/debootstrap --second-stage

# 2. minimal configuration
echo rk3188-test | sudo tee "$R/etc/hostname"
printf 'LABEL=rootfs / ext4 defaults,noatime 0 1\n' | sudo tee "$R/etc/fstab"
printf 'auto lo\niface lo inet loopback\nauto eth0\niface eth0 inet dhcp\n' | sudo tee "$R/etc/network/interfaces"
# serial login on the console UART found in test 1 (ttyS2 if uart2 was right)
echo 'T0:2345:respawn:/sbin/getty -L 115200 ttyS2 vt100' | sudo tee -a "$R/etc/inittab"
sudo chroot "$R" passwd root        # choose a password interactively

# 3. put it on the card (CHECK the device name with lsblk first!)
#    sudo parted /dev/sdX -- mklabel msdos mkpart primary ext4 1MiB 100%
#    sudo mkfs.ext4 -L rootfs /dev/sdX1
#    sudo mount /dev/sdX1 /mnt && sudo cp -a "$R"/. /mnt/ && sudo umount /mnt

Notes
* sysvinit instead of systemd ON PURPOSE: the test1 kernel has no cgroups,
  no autofs, no fanotify etc.; systemd would refuse to start. A test2 kernel
  config with CONFIG_CGROUPS, CONFIG_FHANDLE, CONFIG_AUTOFS_FS,
  CONFIG_TMPFS_POSIX_ACL, CONFIG_SECCOMP, CONFIG_INOTIFY_USER (already on),
  CONFIG_SIGNALFD/TIMERFD/EPOLL (on), CONFIG_DMIID (n/a on ARM) would be the
  next step if systemd is wanted.
* The kernel stays in the NAND/eMMC "kernel" partition; nothing on the card
  needs a /boot.
* The initramfs mounts the card read-only; Debian's init remounts it rw
  from /etc/fstab.
EOF

if [ -n "$missing" ]; then
  echo
  echo "Not run: missing tools:$missing (installing them needs sudo; not done)."
  exit 0
fi
echo
echo "debootstrap and qemu-user-static are present, but the steps still need root; run them by hand."
