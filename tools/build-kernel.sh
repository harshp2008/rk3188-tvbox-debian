#!/usr/bin/env bash
# Configure and build the kernel (zImage with the embedded initramfs) and the
# four DTB variants. Output in build/kernel-obj and build/dtb.
set -euo pipefail
source "$(dirname "$0")/env.sh"

[ -f "$IRFS/initramfs.list" ] || { echo "run tools/make-initramfs.sh first"; exit 1; }
mkdir -p "$KOBJ" "$REPO/build/dtb"
FRAG=$REPO/build/kiui-allconfig
cp "$REPO/kernel/rk3188-kiui.config" "$FRAG"
if [ "$PROFILE" = firsttest ]; then
  # First test on a new box: no eMMC partition may be written (the guard's
  # one writable partition name is set to nothing) and there is no partition
  # called "emmcroot", so /init never picks the eMMC as root: USB stick only.
  # Same patches, same DT, same initramfs as the normal build.
  FRAG=$REPO/build/kiui-allconfig-$PROFILE
  sed -e '/^CONFIG_CMDLINE=/s/-@2824M(emmcroot)"/-@2824M(user)ro mmcblk.kiui_force_ro=1 mmcblk.kiui_rw_part="/' \
      -e '/^CONFIG_LOCALVERSION=/s/"$/-firsttest"/' "$REPO/kernel/rk3188-kiui.config" > "$FRAG"
  grep -q '(user)ro mmcblk.kiui_force_ro=1 mmcblk.kiui_rw_part="$' "$FRAG" || { echo "firsttest: CONFIG_CMDLINE not changed"; exit 1; }
  grep -q '^CONFIG_LOCALVERSION=".*-firsttest"$' "$FRAG" || { echo "firsttest: LOCALVERSION not changed"; exit 1; }
  if grep '^CONFIG_CMDLINE=' "$FRAG" | grep -q 'emmcroot'; then echo "firsttest: emmcroot still in CONFIG_CMDLINE"; exit 1; fi
fi
echo "CONFIG_INITRAMFS_SOURCE=\"$IRFS/initramfs.list\"" >> "$FRAG"

cd "$KSRC"
# apply the local patches in kernel/patches/; one whose dry run fails (normally
# because it is already applied) is skipped
for p in "$REPO"/kernel/patches/*.patch; do
  [ -e "$p" ] || continue
  patch -p1 --forward --dry-run < "$p" >/dev/null && patch -p1 --forward < "$p"
done

# Rust is not used; hide any host rustc (e.g. ~/.cargo/bin) from Kconfig, or its
# version ends up as CONFIG_RUSTC_* lines and the saved config differs per machine.
NORUST=(RUSTC=rustc-not-used-by-this-build)
nice -n 10 make O="$KOBJ" "${NORUST[@]}" KCONFIG_ALLCONFIG="$FRAG" allnoconfig

# every symbol of the fragment must have ended up as asked
bad=0
while IFS= read -r line; do
  case "$line" in
    CONFIG_*=*) sym=${line%%=*}
                if ! grep -qxF "$line" "$KOBJ/.config"; then
                  echo "CONFIG MISMATCH: wanted '$line', got '$(grep -E "^(# )?$sym[= ]" "$KOBJ/.config" || echo absent)'"
                  bad=1
                fi ;;
    "# CONFIG_"*" is not set") sym=${line#\# }; sym=${sym%% *}
                if grep -q "^$sym=" "$KOBJ/.config"; then
                  echo "CONFIG MISMATCH: wanted $sym off, got $(grep "^$sym=" "$KOBJ/.config")"
                  bad=1
                fi ;;
  esac
done < "$FRAG"
[ "$bad" = 0 ] || { echo "fix kernel/rk3188-kiui.config"; exit 1; }

# Pin the kernel's build counter ("#22" in the version banner). The kernel
# bumps build/kernel-obj*/.version on every link, so without this two builds of
# the same tree differ. 22 is what test 20 (6bba3d04...6cc6) was built with.
echo $(( ${KBUILD_NUMBER:-22} - 1 )) > "$KOBJ/.version"
nice -n 10 make O="$KOBJ" "${NORUST[@]}" -j"$JOBS" zImage
ls -l "$KOBJ/arch/arm/boot/zImage"
# saved without this checkout's absolute path, so the file is the same for everyone
sed "s|$REPO/|<repo>/|g" "$KOBJ/.config" > "$REPO/kernel/config-$(cat "$KOBJ/include/config/kernel.release")"

# DTBs: preprocess with the kernel's include paths, compile with the kernel's dtc
DTC=$KOBJ/scripts/dtc/dtc
[ -x "$DTC" ] || nice -n 10 make O="$KOBJ" "${NORUST[@]}" scripts_dtc
# the box's own MAC (local.env), as DT bytes, e.g. "02 11 22 33 44 55"
MACDEF=()
if [ -n "$BOARD_MAC" ]; then
  echo "$BOARD_MAC" | grep -qiE '^([0-9a-f]{2}:){5}[0-9a-f]{2}$' || { echo "BOARD_MAC '$BOARD_MAC' is not six colon-separated hex bytes"; exit 1; }
  MACDEF=(-D"BOARD_MAC_BYTES=$(echo "$BOARD_MAC" | tr 'A-F:' 'a-f ')")
fi
for n in $UARTS; do
  src=$REPO/kernel/dts/rk3188-kiui-box-uart$n.dts
  pre=$REPO/build/dtb/rk3188-kiui-box-uart$n.dts.pre
  dtb=$REPO/build/dtb/rk3188-kiui-box-uart$n.dtb
  "${CROSS_COMPILE}gcc" -E -nostdinc -undef -D__DTS__ "${MACDEF[@]}" -x assembler-with-cpp \
     -I "$REPO/kernel/dts" -I "$KSRC/arch/arm/boot/dts/rockchip" \
     -I "$KSRC/scripts/dtc/include-prefixes" -I "$KSRC/include" \
     -o "$pre" "$src"
  "$DTC" -I dts -O dtb -W no-unit_address_vs_reg -o "$dtb" "$pre" 2>&1 | tee "$dtb.warnings"
  ls -l "$dtb"
done
