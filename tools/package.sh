#!/usr/bin/env bash
# Pack zImage + DTB into Rockchip KRNL containers (one per console UART),
# plus the plan-B Android boot image for the likely UART, and write out/.
set -euo pipefail
source "$(dirname "$0")/env.sh"

ZIMAGE=$KOBJ/arch/arm/boot/zImage
BACKUP=<vendor-backup>
ORIG_KERNEL_SHA=b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293
ORIG_BOOT_SHA=c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856
RK="python3 -I $REPO/tools/rkimg.py"
STAGE=$REPO/build/package
mkdir -p "$STAGE" "$OUT/dtb" "$OUT/plan-b"   # files in it are overwritten, nothing deleted

# --- test kernels for the "kernel" partition (plan A)
for n in $UARTS; do
  dtb=$REPO/build/dtb/rk3188-kiui-box-uart$n.dtb
  cat "$ZIMAGE" "$dtb" > "$STAGE/payload-uart$n.bin"
  $RK pack-krnl "$STAGE/payload-uart$n.bin" "$OUT/kernel-uart$n.img" --pad-to 0x800000
  $RK verify-krnl "$OUT/kernel-uart$n.img"
  cp "$dtb" "$OUT/dtb/"
done

# --- rollback copy of the original kernel partition (byte-identical, checked)
# copied only when missing/different, so an existing good copy is never rewritten
echo "$ORIG_KERNEL_SHA  $OUT/ORIGINAL-kernel.img" | sha256sum -c --status - 2>/dev/null \
  || cp "$BACKUP/kernel.img" "$OUT/ORIGINAL-kernel.img"
echo "$ORIG_KERNEL_SHA  $OUT/ORIGINAL-kernel.img" | sha256sum -c -

# --- plan B: Android boot images for the "boot" partition, one per console UART.
# Test 1 (2026-12-01) showed the loader ignores the kernel partition and boots
# from "boot". The id field must be the Rockchip SHA1 (rkimg.py rk_id), or the
# loader prints "SHA ERROR!" and restores "boot" from the "backup" partition.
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
  $RK pack-android "$OUT/plan-b/boot-planB-uart$n.img" \
      --kernel "$STAGE/payload-uart$n.bin" \
      --ramdisk "$STAGE/empty-ramdisk.cpio.gz" --pad-to 0x1000000
  $RK verify-android "$OUT/plan-b/boot-planB-uart$n.img"
done
echo "$ORIG_BOOT_SHA  $OUT/plan-b/ORIGINAL-boot.img" | sha256sum -c --status - 2>/dev/null \
  || cp "$BACKUP/boot.img" "$OUT/plan-b/ORIGINAL-boot.img"
echo "$ORIG_BOOT_SHA  $OUT/plan-b/ORIGINAL-boot.img" | sha256sum -c -

# --- metadata
cd "$OUT"
{
  echo "kernel: Linux $KVER (kernel.org longterm), localversion -kiui-test2"
  echo "kernel release: $(cat "$KOBJ/include/config/kernel.release")"
  echo "zImage: $(stat -c %s "$ZIMAGE") bytes, sha256 $(sha256sum "$ZIMAGE" | cut -d' ' -f1)"
  echo "toolchain: $("${CROSS_COMPILE}gcc" --version | head -1)"
  echo "busybox: $BBVER (static, $(stat -c %s "$BBOBJ/busybox") bytes)"
  echo "built: $(date -u +%Y-%m-%dT%H:%MZ) on the laptop."
  echo "plan-b boot images: Rockchip SHA1 id. test-1 build booted on the box 2026-12-01; this test-2 build is NOT tried on the box."
} > VERSION.txt
{
  printf '%-40s %10s %10s\n' file file_bytes content_bytes
  for f in kernel-uart*.img ORIGINAL-kernel.img; do
    c=$(python3 -I -c "import struct,sys;d=open(sys.argv[1],'rb').read(12);print(12+struct.unpack('<I',d[4:8])[0])" "$f")
    printf '%-40s %10s %10s\n' "$f" "$(stat -c %s "$f")" "$c"
  done
  for f in plan-b/*.img dtb/*.dtb; do
    printf '%-40s %10s %10s\n' "$f" "$(stat -c %s "$f")" "-"
  done
} > SIZES.txt
tail -n 30 "$LOGS/kernel.log" > build-log-tail.txt
find . -type f ! -name SHA256SUMS ! -name README.md -printf '%P\n' | LC_ALL=C sort | xargs sha256sum > SHA256SUMS
sha256sum -c SHA256SUMS
cat SIZES.txt
