# root-choice.sh - sourced by /init (busybox ash). Test 17: which root to boot.
#
# Order:
#   1. the pen drive (LABEL=rootfs on /dev/sda or /dev/sda1), if it carries the
#      override file /rk3188-boot-from-pen (checked with a read-only, no-journal-
#      replay mount, so the pen drive is not written);
#   2. else the eMMC: /dev/mmcblk1p10 with partition name "emmcroot" (kernel
#      cmdline blkdevparts) and filesystem label "emmcroot";
#   3. else, or if the eMMC fails (missing, e2fsck errors left, mount fails, no
#      /sbin/init): the pen drive as before test 17.
# Every decision is logged ("[init] root: ...") and kept in $RC_RUN/root-choice
# (visible from Debian as /run/rk3188/root-choice).
#
# Needs from /init: say, tick, stay_requested, check_rootfs, has_init, usb_cap,
# finish_image, $R. All other system access goes through the rc_* helpers below
# so that tests/test_test17.py can run this file on the laptop with stubs.

RC_SYS=${RC_SYS:-/sys}
RC_RUN=${RC_RUN:-/run/rk3188}
RC_OVERRIDE=rk3188-boot-from-pen
PEN_CANDIDATES=${PEN_CANDIDATES:-"/dev/sda /dev/sda1"}
EMMC_DEV=${EMMC_DEV:-/dev/mmcblk1p10}
EMMC_PART=${EMMC_PART:-mmcblk1p10}
EMMC_NAME=emmcroot
PEN_WAIT=${PEN_WAIT:-30}
EMMC_WAIT=${EMMC_WAIT:-10}

rc_is_blk() { [ -b "$1" ]; }
rc_blkid() { blkid "$1" 2>/dev/null; }
rc_mount() { mount "$@"; }
rc_umount() { umount "$1"; }

rc_note() {
	say "root: $*"
	mkdir -p "$RC_RUN" 2>/dev/null
	echo "$*" >> "$RC_RUN/root-choice.log" 2>/dev/null
}

# the pen drive's root device, or nothing
find_pen() {
	for dev in $PEN_CANDIDATES; do
		rc_is_blk "$dev" || continue
		case "$(rc_blkid "$dev")" in
		*'LABEL="rootfs"'*) echo "$dev"; return 0 ;;
		esac
	done
	return 1
}

# the eMMC root device, or nothing; both names must match
find_emmc() {
	rc_is_blk "$EMMC_DEV" || return 1
	grep -qx "PARTNAME=$EMMC_NAME" "$RC_SYS/class/block/$EMMC_PART/uevent" 2>/dev/null || return 1
	case "$(rc_blkid "$EMMC_DEV")" in
	*'LABEL="'$EMMC_NAME'"'*) echo "$EMMC_DEV"; return 0 ;;
	esac
	return 1
}

# override file on the pen drive? read only, no journal replay
pen_override() {
	m=$RC_RUN/pencheck
	mkdir -p "$m" || return 1
	rc_mount -t ext4 -o ro,noload "$1" "$m" 2>/dev/null || { rc_note "could not look for /$RC_OVERRIDE on $1 (mount failed): treated as absent"; return 1; }
	found=1
	[ -e "$m/$RC_OVERRIDE" ] && found=0
	rc_umount "$m"
	return $found
}

# wait for the pen drive (as before test 17); sets PEN
wait_pen() {
	PEN=""
	say "looking for the pen drive (LABEL=rootfs on: $PEN_CANDIDATES, up to $PEN_WAIT s)"
	say "press ENTER within that time to stay in this initramfs shell instead"
	i=0
	while [ "$i" -lt "$PEN_WAIT" ]; do
		PEN=$(find_pen) && return 0
		PEN=""
		stay_requested && return 1
		tick
		i=$((i + 1))
		[ $((i % 5)) = 0 ] && say "  still waiting for the pen drive (${i}s)"
	done
	return 1
}

# wait for the eMMC root partition; sets EMMC
wait_emmc() {
	EMMC=""
	i=0
	while [ "$i" -lt "$EMMC_WAIT" ]; do
		EMMC=$(find_emmc) && return 0
		EMMC=""
		stay_requested && return 1
		tick
		i=$((i + 1))
	done
	return 1
}

# decide the order; sets ROOT_ORDER ("pen" or "emmc pen" or "emmc" or "")
choose_root_order() {
	ROOT_ORDER=""
	wait_pen
	if [ -n "$PEN" ]; then
		if pen_override "$PEN"; then
			rc_note "override /$RC_OVERRIDE found on the pen drive $PEN: booting the pen drive"
			ROOT_ORDER="pen"
			return 0
		fi
		rc_note "pen drive $PEN present, no /$RC_OVERRIDE on it"
	else
		rc_note "no pen drive (LABEL=rootfs) after $PEN_WAIT s"
	fi
	if wait_emmc; then
		rc_note "eMMC root $EMMC (partition $EMMC_NAME, label $EMMC_NAME) found: trying it first"
		ROOT_ORDER="emmc"
	else
		rc_note "no eMMC root ($EMMC_DEV with partition and label $EMMC_NAME) after $EMMC_WAIT s"
	fi
	[ -n "$PEN" ] && ROOT_ORDER="${ROOT_ORDER:+$ROOT_ORDER }pen"
	return 0
}

# check + mount one candidate read-only on $R, ready to switch; 0 = ready
try_root() {
	kind=$1 dev=$2
	ROOTDEV=$dev	# finish_image's messages name it
	rm -f "$RC_RUN/fsck-root-done" /run/systemd/system/systemd-fsck-root.service.d/10-rk3188-initramfs.conf 2>/dev/null
	[ "$kind" = pen ] && usb_cap "$dev"
	mkdir -p "$R"
	if ! check_rootfs "$dev"; then
		rc_note "$kind $dev: e2fsck left errors, not used"
		return 1
	fi
	if ! rc_mount -t ext4 -o ro "$dev" "$R"; then
		rc_note "$kind $dev: read-only mount failed, not used"
		return 1
	fi
	if ! finish_image; then
		rc_note "$kind $dev: image not finished, not used"
		rc_umount "$R"
		return 1
	fi
	if ! has_init; then
		rc_note "$kind $dev: no /sbin/init, not used"
		rc_umount "$R"
		return 1
	fi
	echo "root=$kind dev=$dev" > "$RC_RUN/root-choice"
	rc_note "$kind $dev: checked and mounted read-only on $R"
	return 0
}

# try the candidates in ROOT_ORDER; sets ROOTDEV and ROOT_KIND of the one mounted
mount_chosen_root() {
	ROOTDEV="" ROOT_KIND=""
	for kind in $ROOT_ORDER; do
		stay_requested && return 1
		case $kind in
		emmc) dev=$EMMC ;;
		pen) dev=$PEN ;;
		*) continue ;;
		esac
		if try_root "$kind" "$dev"; then
			ROOTDEV=$dev ROOT_KIND=$kind
			return 0
		fi
		rc_note "falling back from $kind"
	done
	return 1
}
