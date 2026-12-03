#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Download the six Debian 13 armhf packages whose e2fsck goes into the
# initramfs (tools/initramfs-e2fsck.sh), pinned by sha256. Tries the live
# Debian pool first, then snapshot.debian.org by the file's sha1 (so the build
# still works after Debian moves on to newer point releases).
# Output: build/debs/initramfs/*.deb. No root, nothing installed.
set -euo pipefail
cd "$(dirname "$0")/.."
D=build/debs/initramfs
mkdir -p "$D"
# sha256 sha1 pool-path
PKGS="
5fb2e333d5fc2c4fdc45318124c52c1d39013a9f9714496e60abfc9a85e2d1ce b726bfc02907c5aadaf689b2934985cfeb0f0cb1 e/e2fsprogs/e2fsprogs_1.47.2-3+b12_armhf.deb
c29e2ea1ba6db003466fe51c8388ec7ad1d7ea9a9501072161facd5cdd87ed8c 5fe5565428873cc6fdf2f8dcdb14374887ebec03 e/e2fsprogs/libext2fs2t64_1.47.2-3+b12_armhf.deb
684cf84d3c6d5da50952119aaeaa1be1a853d8de794589d8313a0680dd683f24 d1627d9d1603cf5da23c5bdf014112acdacd6963 e/e2fsprogs/libcom-err2_1.47.2-3+b12_armhf.deb
6372515565c97d522eed8e732e70b58501e27ca626b29fcdbcccc9ac0fbb6142 192763361c61d57929f548d91965b5c0158a5087 u/util-linux/libblkid1_2.41.5-0+deb13u1_armhf.deb
a33526c90db21b85b700d72a979dac8c515449fe0f621b0bf76ed112aa60a397 b5cd107f6f9a8db47d40219c840919ea39e3532f u/util-linux/libuuid1_2.41.5-0+deb13u1_armhf.deb
2061abc005d078226a3be33e11e2e422f712827833eedd81fae55b203f792604 a76f90875bdb733ae850c9734d9bc1c56863bc4f g/glibc/libc6_2.41-12+deb13u5_armhf.deb
"
echo "$PKGS" | while read -r sum sha1 path; do
  [ -n "$path" ] || continue
  f=$D/${path##*/}
  if [ -s "$f" ] && echo "$sum  $f" | sha256sum -c --status -; then continue; fi
  for url in "https://deb.debian.org/debian/pool/main/$path" "https://snapshot.debian.org/file/$sha1"; do
    echo "GET $url"
    curl -fsSL --retry 3 -o "$f.part" "$url" || continue
    if echo "$sum  $f.part" | sha256sum -c --status -; then mv "$f.part" "$f"; break; fi
    echo "sha256 mismatch from $url"
  done
  rm -f "$f.part"
  echo "$sum  $f" | sha256sum -c --quiet - || { echo "could not get ${path##*/} with sha256 $sum"; exit 1; }
done
echo "initramfs debs OK ($D)"
