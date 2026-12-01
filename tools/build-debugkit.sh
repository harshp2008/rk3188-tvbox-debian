#!/usr/bin/env bash
# Build the live debug kit tool for the initramfs with the project toolchain:
# build/debugkit/mii (static ARM, stripped). No root needed.
set -euo pipefail
source "$(dirname "$0")/env.sh"

DK=$REPO/build/debugkit
mkdir -p "$DK"
"${CROSS_COMPILE}gcc" -std=gnu11 -Os -Wall -Wextra -Werror -static -s \
  -o "$DK/mii.tmp" "$REPO/initramfs/mii.c"
mv "$DK/mii.tmp" "$DK/mii"
ls -l "$DK/mii"
