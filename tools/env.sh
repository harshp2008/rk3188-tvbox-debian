# Common settings, sourced by the build scripts. Everything stays inside the repo.
REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
KVER=6.18.66
BBVER=1.37.0
TCNAME=arm-gnu-toolchain-14.3.rel1-x86_64-arm-none-linux-gnueabihf
KSRC=$REPO/src/linux-$KVER
BBSRC=$REPO/src/busybox-$BBVER
KOBJ=$REPO/build/kernel-obj
BBOBJ=$REPO/build/busybox-obj
IRFS=$REPO/build/initramfs
LOGS=$REPO/build/logs
OUT=$REPO/out
CROSS_COMPILE=$REPO/toolchain/$TCNAME/bin/arm-none-linux-gnueabihf-
JOBS=3
UARTS="0 1 2 3"
LIKELY_UART=2
# host bison/flex unpacked from Ubuntu .debs (not installed system-wide)
export PATH=$REPO/build/hosttools/usr/bin:$PATH
export BISON_PKGDATADIR=$REPO/build/hosttools/usr/share/bison
export ARCH=arm CROSS_COMPILE
# reproducible-ish build metadata
export KBUILD_BUILD_USER=harsh KBUILD_BUILD_HOST=rk3188-box
export KBUILD_BUILD_TIMESTAMP="2026-12-01"
export SOURCE_DATE_EPOCH=1796083200
mkdir -p "$LOGS"
