#!/usr/bin/env bash
# Download and verify the kernel, toolchain, busybox and two host build tools.
# Everything lands under this repo (src/, toolchain/, build/) and is git-ignored.
# No sudo, no system-wide installs. Re-runnable: existing verified files are kept.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=$PWD

KVER=6.18.66
TCVER=14.3.rel1
BBVER=1.37.0

# Pinned sha256 of the exact files this project was built and tested with.
# The download must match these, whatever the mirror's own checksum file says.
KSHA=ec20b4abccab56c0656ae93aa869d650b3436edb6a88cf557b66fb44911811a9
TCSHA=3ec0113af5154a2573b3851d74d9e9501a805abf9dfa0f82b04ef26fa0e6fc35
BBSHA=3311dff32e746499f4df0d5df04d7eb396382d7e108bb9250e7b519b837043a4

KURL=https://cdn.kernel.org/pub/linux/kernel/v6.x
TCURL=https://developer.arm.com/-/media/Files/downloads/gnu/$TCVER/binrel
TCNAME=arm-gnu-toolchain-$TCVER-x86_64-arm-none-linux-gnueabihf
BBURL=https://busybox.net/downloads

mkdir -p src/dl toolchain build/hosttools/debs build/gnupg
chmod 700 build/gnupg
export GNUPGHOME=$REPO/build/gnupg   # never touch ~/.gnupg

fetch() { # url outfile
  if [ ! -s "$2" ]; then
    echo "GET $1"
    curl -fL --retry 3 -o "$2" "$1"
  fi
}

### Linux kernel ###########################################################
fetch "$KURL/linux-$KVER.tar.xz"  src/dl/linux-$KVER.tar.xz
fetch "$KURL/linux-$KVER.tar.sign" src/dl/linux-$KVER.tar.sign
fetch "$KURL/sha256sums.asc"       src/dl/kernel-sha256sums.asc

# Signing keys from kernel.org's WKD into the repo-local keyring
gpg --batch --quiet --auto-key-locate clear,wkd --locate-keys \
    torvalds@kernel.org gregkh@kernel.org >/dev/null 2>&1 || echo "WARN: WKD key fetch failed"

echo "== kernel sha256sums.asc signature"
gpg --batch --verify src/dl/kernel-sha256sums.asc 2>&1 | grep -E 'Good signature|BAD|Primary key|using' || true
want=$(grep " linux-$KVER.tar.xz\$" src/dl/kernel-sha256sums.asc | awk '{print $1}')
got=$(sha256sum src/dl/linux-$KVER.tar.xz | awk '{print $1}')
echo "kernel tar.xz sha256 want=$want"
echo "kernel tar.xz sha256 got =$got"
[ -n "$want" ] && [ "$want" = "$got" ] || { echo "KERNEL CHECKSUM MISMATCH"; exit 1; }
[ "$got" = "$KSHA" ] || { echo "KERNEL TARBALL IS NOT THE PINNED ONE ($KSHA)"; exit 1; }

echo "== kernel tarball detached signature (over the uncompressed tar)"
xz -dc src/dl/linux-$KVER.tar.xz | gpg --batch --verify src/dl/linux-$KVER.tar.sign - 2>&1 \
  | grep -E 'Good signature|BAD|Primary key|using' || true

if [ ! -d src/linux-$KVER ]; then
  tar -C src -xf src/dl/linux-$KVER.tar.xz
fi

### Arm GNU toolchain ######################################################
fetch "$TCURL/$TCNAME.tar.xz"           src/dl/$TCNAME.tar.xz
fetch "$TCURL/$TCNAME.tar.xz.sha256asc" src/dl/$TCNAME.tar.xz.sha256asc
want=$(awk '{print $1}' src/dl/$TCNAME.tar.xz.sha256asc)
got=$(sha256sum src/dl/$TCNAME.tar.xz | awk '{print $1}')
echo "toolchain sha256 want=$want"
echo "toolchain sha256 got =$got"
[ "$want" = "$got" ] || { echo "TOOLCHAIN CHECKSUM MISMATCH"; exit 1; }
[ "$got" = "$TCSHA" ] || { echo "TOOLCHAIN IS NOT THE PINNED ONE ($TCSHA)"; exit 1; }
if [ ! -d toolchain/$TCNAME ]; then
  tar -C toolchain -xf src/dl/$TCNAME.tar.xz
fi

### BusyBox ################################################################
fetch "$BBURL/busybox-$BBVER.tar.bz2"        src/dl/busybox-$BBVER.tar.bz2
fetch "$BBURL/busybox-$BBVER.tar.bz2.sha256" src/dl/busybox-$BBVER.tar.bz2.sha256
fetch "$BBURL/busybox-$BBVER.tar.bz2.sig"    src/dl/busybox-$BBVER.tar.bz2.sig || true
want=$(awk '{print $1}' src/dl/busybox-$BBVER.tar.bz2.sha256)
got=$(sha256sum src/dl/busybox-$BBVER.tar.bz2 | awk '{print $1}')
echo "busybox sha256 want=$want"
echo "busybox sha256 got =$got"
[ "$want" = "$got" ] || { echo "BUSYBOX CHECKSUM MISMATCH"; exit 1; }
[ "$got" = "$BBSHA" ] || { echo "BUSYBOX IS NOT THE PINNED ONE ($BBSHA)"; exit 1; }
gpg --batch --auto-key-locate clear,wkd --locate-keys vda.linux@googlemail.com >/dev/null 2>&1 || true
gpg --batch --verify src/dl/busybox-$BBVER.tar.bz2.sig src/dl/busybox-$BBVER.tar.bz2 2>&1 \
  | grep -E 'Good signature|BAD|using|No public key|Primary key' || true
if [ ! -d src/busybox-$BBVER ]; then
  tar -C src -xf src/dl/busybox-$BBVER.tar.bz2
fi

### bison + flex (host tools the kernel build needs; not installed system-wide)
# 'apt-get download' fetches the .deb from the configured Ubuntu mirror and
# checks it against the GPG-signed package index; dpkg-deb -x unpacks it into
# build/hosttools only. Nothing is installed.
# Skipped when bison and flex are already installed on the computer.
if command -v bison >/dev/null && command -v flex >/dev/null; then
  echo "host bison/flex: $(command -v bison), $(command -v flex) (installed; not downloaded)"
elif [ ! -x build/hosttools/usr/bin/bison ] || [ ! -x build/hosttools/usr/bin/flex ]; then
  command -v apt-get >/dev/null || { echo "need bison and flex: install them, or run this on Debian/Ubuntu"; exit 1; }
  ( cd build/hosttools/debs && apt-get download bison flex libfl2 )
  for d in build/hosttools/debs/*.deb; do dpkg-deb -x "$d" build/hosttools; done
  sha256sum build/hosttools/debs/*.deb
fi

### Debian armhf packages for the initramfs e2fsck (pinned) #################
tools/fetch-initramfs-debs.sh
echo "ALL SOURCES OK"
