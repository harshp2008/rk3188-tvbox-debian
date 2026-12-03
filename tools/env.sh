# Common settings, sourced by the build scripts. Everything stays inside the repo.
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# Per-unit values (this box's MAC, a doc link for os-release) live in a
# git-ignored local.env; see boards/kaiboer-kiui-3188/README.md. Without it the
# build uses neutral defaults (no fixed Ethernet MAC, generic USB gadget MACs).
[ -f "$REPO/local.env" ] && source "$REPO/local.env"
BOARD_MAC=${BOARD_MAC:-}
HOME_URL=${HOME_URL:-https://github.com/harshp2008/rk3188-tvbox-debian}
# Build profile: empty = the normal build (test 20: eMMC root, emmcroot
# writable); "firsttest" = the recommended first build for a new box (every
# eMMC write refused, root only from the USB stick), see docs/first-test-profile.md
PROFILE=${PROFILE:-}
case "$PROFILE" in ""|firsttest) ;; *) echo "unknown PROFILE '$PROFILE' (use: firsttest)"; exit 1 ;; esac
KVER=6.18.66
BBVER=1.37.0
TCNAME=arm-gnu-toolchain-14.3.rel1-x86_64-arm-none-linux-gnueabihf
KSRC=$REPO/src/linux-$KVER
BBSRC=$REPO/src/busybox-$BBVER
KOBJ=$REPO/build/kernel-obj${PROFILE:+-$PROFILE}
BBOBJ=$REPO/build/busybox-obj
IRFS=$REPO/build/initramfs
LOGS=$REPO/build/logs
OUT=${OUT:-$REPO/out}
CROSS_COMPILE=$REPO/toolchain/$TCNAME/bin/arm-none-linux-gnueabihf-
JOBS=${JOBS:-3}
UARTS="0 1 2 3"
LIKELY_UART=2
# host bison/flex unpacked from Ubuntu .debs (not installed system-wide)
export PATH=$REPO/build/hosttools/usr/bin:$PATH
export BISON_PKGDATADIR=$REPO/build/hosttools/usr/share/bison
export ARCH=arm CROSS_COMPILE
# reproducible-ish build metadata
# (these two strings end up in the kernel's version banner; changing them
# changes every image hash, so keep them to reproduce the published hashes)
export KBUILD_BUILD_USER=harsh KBUILD_BUILD_HOST=rk3188-box
export KBUILD_BUILD_TIMESTAMP="2026-12-01"
export SOURCE_DATE_EPOCH=1796083200
mkdir -p "$LOGS"
