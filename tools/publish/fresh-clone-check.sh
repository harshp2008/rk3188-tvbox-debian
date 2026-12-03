#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Dry run of what a stranger does: clone, fetch (pinned), build, compare with
# the reference hashes, run the tests. Minimal environment (env -i), an empty
# HOME, a different absolute path. Never touches a box (no rkflashtool use).
#
#   tools/publish/fresh-clone-check.sh [SOURCE]   # default: build/publish/clean
# Work folder: build/publish/freshclone (must not exist); log on stdout.
# BOARD_MAC (+ HOME_URL) in the env add a third build: with this project's box
# values it must give the flashed test 21 hashes.
set -euo pipefail
cd "$(dirname "$0")/../.."
SRC=${1:-$PWD/build/publish/clean}
W=$PWD/build/publish/freshclone
[ ! -e "$W" ] || { echo "$W exists: move it away first"; exit 1; }
mkdir -p "$W/home"
git clone -q "$SRC" "$W/repo"
cd "$W/repo"
E=(env -i HOME="$W/home" PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 TERM=dumb JOBS="${JOBS:-8}")

echo "== clone: $(git log --oneline -1), $(git ls-files | wc -l) files"
echo "== absolute paths of the build machine in tracked files (expect none)"
git grep -n -I -E "/home/[a-z]|/Users/[A-Za-z]" -- . ':!data' ':!docs/experiments' || echo "none"

echo "== 1. public build (no local.env)"
"${E[@]}" tools/build-all.sh 2>&1 | grep -E 'GET |MISMATCH|PINNED|ALL SOURCES|initramfs debs|MATCH|DIFFERENT|equal|differ|rror' || true
echo "== 2. first-test profile"
"${E[@]}" PROFILE=firsttest NO_FETCH=1 tools/build-all.sh 2>&1 | grep -E 'MATCH|DIFFERENT|equal|differ|rror' || true
if [ -n "${BOARD_MAC:-}" ]; then
  echo "== 3. with the box MAC from the environment (expect the flashed test 21)"
  "${E[@]}" BOARD_MAC="$BOARD_MAC" HOME_URL="${HOME_URL:-}" NO_FETCH=1 tools/build-all.sh 2>&1 | grep -E 'MATCH|DIFFERENT|equal|differ|rror' || true
fi
echo "== 4. tests"
"${E[@]}" tests/run-all.sh 2>&1 | tail -6 || true
echo "== 5. tracked files changed by building (expect none)"
git status --short --untracked-files=no
echo "== 6. untracked files outside the ignored build folders (expect none)"
git status --short | grep -v '^ M' || echo "none"
echo "== done"
