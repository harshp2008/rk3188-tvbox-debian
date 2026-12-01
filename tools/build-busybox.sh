#!/usr/bin/env bash
# Build a static busybox for 32-bit ARM hard-float. Output: build/busybox-obj/busybox
set -euo pipefail
source "$(dirname "$0")/env.sh"

mkdir -p "$BBOBJ"
cd "$BBSRC"
nice -n 10 make O="$BBOBJ" defconfig
cfg=$BBOBJ/.config
# static binary; drop applets that do not build against new kernel headers (tc)
# or that we do not want in a test image.
sed -i \
  -e 's/^# CONFIG_STATIC is not set/CONFIG_STATIC=y/' \
  -e 's/^CONFIG_TC=y/# CONFIG_TC is not set/' \
  -e 's/^CONFIG_FEATURE_TC_INGRESS=y/# CONFIG_FEATURE_TC_INGRESS is not set/' \
  -e 's/^CONFIG_HTTPD=y/# CONFIG_HTTPD is not set/' \
  -e 's/^CONFIG_FTPD=y/# CONFIG_FTPD is not set/' \
  -e 's/^CONFIG_TFTPD=y/# CONFIG_TFTPD is not set/' \
  -e 's/^CONFIG_INETD=y/# CONFIG_INETD is not set/' \
  -e 's/^CONFIG_SHA1_HWACCEL=y/# CONFIG_SHA1_HWACCEL is not set/' \
  -e 's/^CONFIG_SHA256_HWACCEL=y/# CONFIG_SHA256_HWACCEL is not set/' \
  "$cfg"
# (yes gets SIGPIPE when oldconfig finishes; that is expected, so no pipefail here)
set +o pipefail
yes "" | nice -n 10 make O="$BBOBJ" oldconfig >/dev/null
set -o pipefail
grep -q '^CONFIG_STATIC=y' "$cfg"
grep -q '^# CONFIG_TC is not set' "$cfg"
nice -n 10 make O="$BBOBJ" -j"$JOBS"
nice -n 10 make O="$BBOBJ" busybox.links
file "$BBOBJ/busybox"
"${CROSS_COMPILE}readelf" -h "$BBOBJ/busybox" | grep -E 'Class|Machine|Flags'
if "${CROSS_COMPILE}readelf" -l "$BBOBJ/busybox" | grep -q INTERP; then
  echo "ERROR: busybox is not static"; exit 1
fi
ls -l "$BBOBJ/busybox"
cp "$cfg" "$REPO/initramfs/busybox-$BBVER.config"
