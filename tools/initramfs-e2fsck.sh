#!/usr/bin/env bash
# Test 5: Debian's own e2fsck (e2fsprogs 1.47.2, the version on the pen drive)
# for the initramfs, so that /init can check the root filesystem BEFORE it is
# mounted. Under systemd the root check never worked (fsck.ext4 "Device or
# resource busy" on the already-mounted /dev/sda, bug 7 of the test-4 record).
#
# Source: tools/fetch-initramfs-debs.sh (build/debs/initramfs, Debian pool or
# snapshot.debian.org), or else the .debs that build-rootfs.sh's debootstrap
# first stage downloaded into the rootfs tree's apt cache. Their sha256 is
# pinned below either way. Extracted with dpkg-deb -x into build/ (no
# install, no root). Prints gen_init_cpio lines on stdout; everything else
# goes to stderr.
set -euo pipefail
source "$(dirname "$0")/env.sh"

ARCH_DIR=$REPO/build/rootfs/tree/var/cache/apt/archives
FETCH_DIR=$REPO/build/debs/initramfs
X=$REPO/build/initramfs/e2fsck
DEBS="
5fb2e333d5fc2c4fdc45318124c52c1d39013a9f9714496e60abfc9a85e2d1ce e2fsprogs_1.47.2-3+b12_armhf.deb
c29e2ea1ba6db003466fe51c8388ec7ad1d7ea9a9501072161facd5cdd87ed8c libext2fs2t64_1.47.2-3+b12_armhf.deb
684cf84d3c6d5da50952119aaeaa1be1a853d8de794589d8313a0680dd683f24 libcom-err2_1.47.2-3+b12_armhf.deb
6372515565c97d522eed8e732e70b58501e27ca626b29fcdbcccc9ac0fbb6142 libblkid1_2.41.5-0+deb13u1_armhf.deb
a33526c90db21b85b700d72a979dac8c515449fe0f621b0bf76ed112aa60a397 libuuid1_2.41.5-0+deb13u1_armhf.deb
2061abc005d078226a3be33e11e2e422f712827833eedd81fae55b203f792604 libc6_2.41-12+deb13u5_armhf.deb
"

mkdir -p "$X"
echo "$DEBS" | while read -r sum deb; do
  [ -n "$deb" ] || continue
  f=$FETCH_DIR/$deb
  [ -f "$f" ] || f=$ARCH_DIR/$deb
  [ -f "$f" ] || { echo "missing $deb (run tools/fetch-initramfs-debs.sh)" >&2; exit 1; }
  echo "$sum  $f" | sha256sum -c --quiet - >&2 || { echo "sha256 mismatch: $f" >&2; exit 1; }
  dpkg-deb -x "$f" "$X"
done

L=$X/usr/lib/arm-linux-gnueabihf
# soname -> real file (gen_init_cpio copies the file it is given)
LIBS="ld-linux-armhf.so.3 libc.so.6 libext2fs.so.2 libcom_err.so.2 libblkid.so.1 libuuid.so.1 libe2p.so.2"
for so in $LIBS; do
  [ -e "$L/$so" ] || { echo "missing $L/$so" >&2; exit 1; }
done
[ -x "$X/usr/sbin/e2fsck" ] || { echo "missing e2fsck" >&2; exit 1; }

echo "dir /lib 755 0 0"
echo "dir /usr/lib 755 0 0"
echo "dir /usr/lib/arm-linux-gnueabihf 755 0 0"
for so in $LIBS; do
  echo "file /usr/lib/arm-linux-gnueabihf/$so $(readlink -f "$L/$so") 755 0 0"
done
# the ELF interpreter path of Debian armhf binaries
echo "slink /lib/ld-linux-armhf.so.3 /usr/lib/arm-linux-gnueabihf/ld-linux-armhf.so.3 777 0 0"
echo "file /usr/sbin/e2fsck $X/usr/sbin/e2fsck 755 0 0"
echo "file /etc/e2fsck.conf $REPO/initramfs/e2fsck.conf 644 0 0"
