#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Fetch (pinned, hash-checked), build and package the boot images, then compare
# them with boards/kaiboer-kiui-3188/reference-hashes.txt. No sudo; everything
# stays in this folder (src/, toolchain/, build/, out/). Writes nothing to a box.
#
#   tools/build-all.sh                    # normal build (test 20)  -> out/test20/
#   PROFILE=firsttest tools/build-all.sh  # recommended FIRST build -> out/test20-firsttest/
#   NO_FETCH=1 tools/build-all.sh         # sources already fetched
#
# Without local.env the images must equal the "public" reference hashes; with
# this project's box MAC in local.env, test 20 must equal the "flashed" ones
# (6bba3d04...6cc6 for uart2). Any other result is reported as DIFFERENT.
set -euo pipefail
cd "$(dirname "$0")/.."
source tools/env.sh
REF=boards/kaiboer-kiui-3188/reference-hashes.txt

[ -n "${NO_FETCH:-}" ] || tools/fetch-sources.sh
[ -x "$BBOBJ/busybox" ] || tools/build-busybox.sh
tools/make-initramfs.sh
tools/build-kernel.sh > "$LOGS/kernel.log" 2>&1 || { tail -40 "$LOGS/kernel.log"; exit 1; }
tools/package.sh

RELEASE=$(cat "$KOBJ/include/config/kernel.release")
TAG=${RELEASE##*-kiui-}
echo
echo "== $RELEASE: comparing out/$TAG with $REF"
match=0; differ=0
for f in "$OUT/$TAG"/plan-b/boot-planB-uart*.img; do
  rel=$TAG/plan-b/${f##*/}
  got=$(sha256sum "$f" | cut -d' ' -f1)
  hit=$(awk -v s="$got" -v r="$rel" '$2==s && $3==r {print $1}' "$REF" | head -1)
  if [ -n "$hit" ]; then
    echo "  MATCH ($hit)  $rel  $got"; match=$((match + 1))
  else
    echo "  DIFFERENT       $rel  $got"; differ=$((differ + 1))
  fi
done
if [ "$differ" = 0 ]; then
  echo "All $match images equal a reference build."
else
  echo "$differ image(s) differ from every reference build in $REF."
  echo "Expected only if you changed something (or set your own BOARD_MAC in local.env:"
  echo "then only the MAC bytes in the DTB and the USB gadget values in /init differ)."
  echo "Explain the difference before you flash it (docs/porting.md, 'Checking a change')."
fi
