#!/usr/bin/env bash
# Build the live debug kit tools for the initramfs with the project toolchain:
# build/debugkit/mii (static ARM, stripped) and, since test 6,
# build/debugkit/kuser-check (freestanding, no libc). No root needed.
set -euo pipefail
source "$(dirname "$0")/env.sh"

DK=$REPO/build/debugkit
mkdir -p "$DK"
"${CROSS_COMPILE}gcc" -std=gnu11 -Os -Wall -Wextra -Werror -static -s \
  -o "$DK/mii.tmp" "$REPO/initramfs/mii.c"
mv "$DK/mii.tmp" "$DK/mii"
ls -l "$DK/mii"
# test 6: kuser helper check (see initramfs/kuser-check.c)
"${CROSS_COMPILE}gcc" -std=gnu11 -Os -Wall -Wextra -Werror -static -s \
  -nostdlib -ffreestanding -fno-stack-protector -fno-builtin \
  -o "$DK/kuser-check.tmp" "$REPO/initramfs/kuser-check.c"
mv "$DK/kuser-check.tmp" "$DK/kuser-check"
ls -l "$DK/kuser-check"
