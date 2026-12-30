#!/usr/bin/env bash
# All laptop-side checks in one go. Nothing here touches the box.
set -euo pipefail
cd "$(dirname "$0")/.."
echo "== shell syntax (bash -n, dash -n)"
for f in initramfs/init initramfs/udhcpc.script initramfs/diag tools/*.sh tools/box/*.sh tests/run-all.sh; do bash -n "$f"; done
dash -n initramfs/init
dash -n initramfs/udhcpc.script
dash -n initramfs/diag
dash -n rootfs/overlay/usr/local/sbin/rk3188-firstboot
if command -v shellcheck >/dev/null; then
  shellcheck -s sh initramfs/init initramfs/udhcpc.script
else
  echo "(shellcheck not installed: skipped)"
fi
echo "== python tests (round trip, CRC, size limits, out/ checksums, DTB sanity)"
python3 -W error::ResourceWarning -m unittest discover -s tests -v
echo "== out/ checksums"
if [ -f out/SHA256SUMS ]; then
  (cd out && sha256sum -c --quiet SHA256SUMS && echo "out/SHA256SUMS: all OK")
else
  echo "(no out/ yet: nothing built, checksum check skipped)"
fi
echo "ALL CHECKS PASSED"
