#!/usr/bin/env bash
# Build the QEMU "virt" smoke-test kernel (NOT for the box) and run the smoke
# scenarios of tools/qemu-smoke.py. Same source tree and local patches (run
# tools/build-kernel.sh first: it applies them), same fragment
# kernel/rk3188-kiui.config, same embedded initramfs, plus the overlay
# kernel/qemu-virt.config. Everything stays under build/qemu/ (git-ignored).
#
# qemu-system-arm is not installed on the laptop; like bison/flex it is taken
# as the Ubuntu .deb (apt-get download, checked against the signed index) and
# unpacked into build/hosttools/qemu. Nothing is installed.
#
# usage: tools/qemu-smoke.sh build | run <scenario> [disk image]
set -euo pipefail
source "$(dirname "$0")/env.sh"

QOBJ=$REPO/build/qemu/kernel-obj
QEMU=$REPO/build/hosttools/qemu/usr/bin/qemu-system-arm

build() {
	[ -f "$IRFS/initramfs.list" ] || { echo "run tools/make-initramfs.sh first"; exit 1; }
	mkdir -p "$QOBJ"
	FRAG=$REPO/build/qemu/allconfig
	{
		cat "$REPO/kernel/rk3188-kiui.config"
		echo "CONFIG_INITRAMFS_SOURCE=\"$IRFS/initramfs.list\""
		cat "$REPO/kernel/qemu-virt.config"
	} > "$FRAG"
	cd "$KSRC"
	nice -n 10 make O="$QOBJ" KCONFIG_ALLCONFIG="$FRAG" allnoconfig
	# every symbol as asked (the last assignment of a symbol wins)
	python3 -I - "$FRAG" "$QOBJ/.config" <<'EOF'
import re, sys
want = {}
for l in open(sys.argv[1]):
    m = re.match(r'^(CONFIG_\w+)=(.*)$', l.rstrip('\n'))
    if m: want[m.group(1)] = m.group(2)
    m = re.match(r'^# (CONFIG_\w+) is not set$', l.rstrip('\n'))
    if m: want[m.group(1)] = 'n'
got = {}
for l in open(sys.argv[2]):
    m = re.match(r'^(CONFIG_\w+)=(.*)$', l.rstrip('\n'))
    if m: got[m.group(1)] = m.group(2)
bad = [(k, v, got.get(k, 'n')) for k, v in want.items() if got.get(k, 'n') != v]
for b in bad: print("CONFIG MISMATCH: %s wanted %s got %s" % b)
sys.exit(1 if bad else 0)
EOF
	nice -n 10 make O="$QOBJ" -j"$JOBS" zImage
	ls -l "$QOBJ/arch/arm/boot/zImage"
	cat "$QOBJ/include/config/kernel.release"
}

case "${1:-}" in
build) build ;;
run)
	shift
	[ -x "$QEMU" ] || { echo "no $QEMU (see the comment at the top)"; exit 1; }
	python3 -I "$REPO/tools/qemu-smoke.py" --qemu "$QEMU" \
		--kernel "$QOBJ/arch/arm/boot/zImage" "$@"
	;;
*) echo "usage: $0 build | run <scenario> [--disk image] [--log file]"; exit 2 ;;
esac
