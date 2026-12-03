#!/usr/bin/env bash
# Pack zImage + DTB into plan-B Android boot images (one per console UART,
# the likely UART first) for the build in build/, and write them to
# out/<tag>/ where <tag> comes from the kernel release (6.18.66-kiui-test3 ->
# out/test3/). Earlier builds in out/ (test 2: out/plan-b, out/dtb,
# out/kernel-uart*.img) are NOT touched: only out/<tag>/ and out/SHA256SUMS
# are written (lines for unchanged files stay the same).
#
# No KRNL images for the "kernel" partition any more: test 1 on the box showed
# the loader ignores that partition and boots "boot".
set -euo pipefail
source "$(dirname "$0")/env.sh"

ZIMAGE=$KOBJ/arch/arm/boot/zImage
RELEASE=$(cat "$KOBJ/include/config/kernel.release")
TAG=${RELEASE##*-kiui-}
case "$TAG" in test[0-9]*) ;; *) echo "unexpected kernel release $RELEASE"; exit 1 ;; esac
[ "$TAG" != test2 ] || { echo "test2 images are kept as built (out/plan-b); refusing to overwrite"; exit 1; }
# Optional: the folder with this box's vendor partition dumps (kernel.img,
# boot.img) from its own backup. Only used to keep vendor rollback copies in
# out/ next to the test images; set VENDOR_BACKUP_DIR in local.env. Not needed
# to build, and never published.
VENDOR_BACKUP_DIR=${VENDOR_BACKUP_DIR:-}
ORIG_KERNEL_SHA=b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293
ORIG_BOOT_SHA=c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856
RK="python3 -I $REPO/tools/rkimg.py"
STAGE=$REPO/build/package
DEST=$OUT/$TAG
mkdir -p "$STAGE" "$DEST/dtb" "$DEST/plan-b"   # files in it are overwritten, nothing deleted

# --- vendor rollback copies (only with VENDOR_BACKUP_DIR; this box's hashes)
if [ -n "$VENDOR_BACKUP_DIR" ]; then
  mkdir -p "$OUT/plan-b"
  echo "$ORIG_KERNEL_SHA  $OUT/ORIGINAL-kernel.img" | sha256sum -c --status - 2>/dev/null \
    || cp "$VENDOR_BACKUP_DIR/kernel.img" "$OUT/ORIGINAL-kernel.img"
  echo "$ORIG_KERNEL_SHA  $OUT/ORIGINAL-kernel.img" | sha256sum -c -
  echo "$ORIG_BOOT_SHA  $OUT/plan-b/ORIGINAL-boot.img" | sha256sum -c --status - 2>/dev/null \
    || cp "$VENDOR_BACKUP_DIR/boot.img" "$OUT/plan-b/ORIGINAL-boot.img"
  echo "$ORIG_BOOT_SHA  $OUT/plan-b/ORIGINAL-boot.img" | sha256sum -c -
else
  echo "(no VENDOR_BACKUP_DIR: vendor rollback copies not placed in out/; your own backup is the rollback)"
fi

# --- plan B: Android boot images for the "boot" partition, one per console UART.
# The id field must be the Rockchip SHA1 (rkimg.py rk_id), or the loader prints
# "SHA ERROR!" and restores "boot" from the "backup" partition.
# Ramdisk = an empty gzip'd cpio (the kernel ignores the loader's initrd anyway).
python3 -I - "$STAGE/empty-ramdisk.cpio.gz" <<'EOF'
import gzip, io, sys
def newc(name, mode=0, nlink=1):
    n = name.encode() + b"\0"
    hdr = "070701" + "".join("%08X" % v for v in
          (0, mode, 0, 0, nlink, 0, 0, 0, 0, 0, 0, len(n), 0))
    data = hdr.encode() + n
    return data + b"\0" * ((4 - len(data) % 4) % 4)
raw = newc("TRAILER!!!")
raw += b"\0" * ((512 - len(raw) % 512) % 512)
buf = io.BytesIO()
with gzip.GzipFile(fileobj=buf, mode="wb", mtime=0) as g:
    g.write(raw)
open(sys.argv[1], "wb").write(buf.getvalue())
EOF
for n in $LIKELY_UART $(echo $UARTS | tr ' ' '\n' | grep -vx "$LIKELY_UART"); do
  dtb=$REPO/build/dtb/rk3188-kiui-box-uart$n.dtb
  cat "$ZIMAGE" "$dtb" > "$STAGE/payload-uart$n.bin"
  cp "$dtb" "$DEST/dtb/"
  $RK pack-android "$DEST/plan-b/boot-planB-uart$n.img" \
      --kernel "$STAGE/payload-uart$n.bin" \
      --ramdisk "$STAGE/empty-ramdisk.cpio.gz" --pad-to 0x1000000
  $RK verify-android "$DEST/plan-b/boot-planB-uart$n.img"
done

# --- metadata
{
  echo "kernel: Linux $KVER (kernel.org longterm), release $RELEASE"
  echo "zImage: $(stat -c %s "$ZIMAGE") bytes, sha256 $(sha256sum "$ZIMAGE" | cut -d' ' -f1)"
  echo "toolchain: $("${CROSS_COMPILE}gcc" --version | head -1)"
  echo "busybox: $BBVER (static, $(stat -c %s "$BBOBJ/busybox") bytes)"
  echo "mii (debug kit): static, $(stat -c %s "$REPO/build/debugkit/mii") bytes"
  echo "built: $(date -u +%Y-%m-%dT%H:%MZ) on the laptop."
  echo "plan-b boot images: Rockchip SHA1 id. This $TAG build is NOT tried on the box."
} > "$DEST/VERSION.txt"
{
  printf '%-36s %10s %16s\n' file file_bytes payload_bytes
  for n in $UARTS; do
    f=plan-b/boot-planB-uart$n.img
    printf '%-36s %10s %16s\n' "$f" "$(stat -c %s "$DEST/$f")" "$(stat -c %s "$STAGE/payload-uart$n.bin")"
  done
  for f in "$DEST"/dtb/*.dtb; do
    printf '%-36s %10s %16s\n' "dtb/${f##*/}" "$(stat -c %s "$f")" "-"
  done
} > "$DEST/SIZES.txt"
tail -n 30 "$LOGS/kernel.log" > "$DEST/build-log-tail.txt" 2>/dev/null || true

cd "$OUT"
find . -type f ! -name SHA256SUMS ! -name README.md -printf '%P\n' | LC_ALL=C sort | xargs sha256sum > SHA256SUMS
sha256sum -c --quiet SHA256SUMS && echo "out/SHA256SUMS: all OK"
cat "$DEST/SIZES.txt"
