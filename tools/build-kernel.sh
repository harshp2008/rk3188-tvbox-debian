#!/usr/bin/env bash
# Configure and build the kernel (zImage with the embedded initramfs) and the
# four DTB variants. Output in build/kernel-obj and build/dtb.
set -euo pipefail
source "$(dirname "$0")/env.sh"

[ -f "$IRFS/initramfs.list" ] || { echo "run tools/make-initramfs.sh first"; exit 1; }
mkdir -p "$KOBJ" "$REPO/build/dtb"
FRAG=$REPO/build/kiui-allconfig
cp "$REPO/kernel/rk3188-kiui.config" "$FRAG"
echo "CONFIG_INITRAMFS_SOURCE=\"$IRFS/initramfs.list\"" >> "$FRAG"

cd "$KSRC"
# apply local patches (none at the moment; kernel/patches/ keeps them if needed)
for p in "$REPO"/kernel/patches/*.patch; do
  [ -e "$p" ] || continue
  patch -p1 --forward --dry-run < "$p" >/dev/null && patch -p1 --forward < "$p"
done

nice -n 10 make O="$KOBJ" KCONFIG_ALLCONFIG="$FRAG" allnoconfig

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

nice -n 10 make O="$KOBJ" -j"$JOBS" zImage
ls -l "$KOBJ/arch/arm/boot/zImage"
cp "$KOBJ/.config" "$REPO/kernel/config-$(cat "$KOBJ/include/config/kernel.release")"

# DTBs: preprocess with the kernel's include paths, compile with the kernel's dtc
DTC=$KOBJ/scripts/dtc/dtc
[ -x "$DTC" ] || nice -n 10 make O="$KOBJ" scripts_dtc
for n in $UARTS; do
  src=$REPO/kernel/dts/rk3188-kiui-box-uart$n.dts
  pre=$REPO/build/dtb/rk3188-kiui-box-uart$n.dts.pre
  dtb=$REPO/build/dtb/rk3188-kiui-box-uart$n.dtb
  "${CROSS_COMPILE}gcc" -E -nostdinc -undef -D__DTS__ -x assembler-with-cpp \
     -I "$REPO/kernel/dts" -I "$KSRC/arch/arm/boot/dts/rockchip" \
     -I "$KSRC/scripts/dtc/include-prefixes" -I "$KSRC/include" \
     -o "$pre" "$src"
  "$DTC" -I dts -O dtb -W no-unit_address_vs_reg -o "$dtb" "$pre" 2>&1 | tee "$dtb.warnings"
  ls -l "$dtb"
done
