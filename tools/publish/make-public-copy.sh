#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Make the publishable copy of this repository: a fresh clone of one branch,
# rewritten with git-filter-repo so that NO commit contains
#   * out/ (built images, vendor rollback copies), backups/, any *.img;
#   * the per-unit and personal strings listed in local.scrub-rules
#     (git-ignored; filter-repo --replace-text format), in files and messages.
# Then audits every blob of the result (tools/publish/audit-sensitive.py with
# local.scrub-literals) and stops if anything is left.
#
#   tools/publish/make-public-copy.sh [branch]      # default: current branch
# Output: build/publish/clean (branch main). Nothing is pushed.
#
# git-filter-repo is deterministic: the same input history and rules give the
# same commit ids, so a later run reproduces the published history.
set -euo pipefail
cd "$(dirname "$0")/../.."
REPO=$PWD
BRANCH=${1:-$(git rev-parse --abbrev-ref HEAD)}
RULES=$REPO/local.scrub-rules
LITERALS=$REPO/local.scrub-literals
PY=${FILTER_PY:-$REPO/build/publish/venv/bin/python3}   # a python with git_filter_repo
DEST=${DEST:-$REPO/build/publish/clean}

[ -s "$RULES" ] || { echo "no $RULES"; exit 1; }
[ -s "$LITERALS" ] || { echo "no $LITERALS"; exit 1; }
"$PY" -c 'import git_filter_repo' 2>/dev/null || { echo "no git_filter_repo for $PY (python3 -m venv build/publish/venv && build/publish/venv/bin/pip install git-filter-repo)"; exit 1; }
[ ! -e "$DEST" ] || { echo "$DEST exists: move it away first"; exit 1; }

git clone -q --no-local --single-branch --branch "$BRANCH" "$REPO" "$DEST"
cd "$DEST"
git remote remove origin
"$PY" "$REPO/tools/publish/filter.py" "$RULES"   # drops out/ backups/ *.img local.env; scrubs every blob
git branch -m "$BRANCH" main
git reflog expire --expire=now --all
git gc -q --prune=now --aggressive

echo "== audit of the rewritten history"
python3 -I "$REPO/tools/publish/audit-sensitive.py" . --literals "$LITERALS" > "$REPO/build/publish/audit-clean.txt" \
  && echo "audit: clean (details: build/publish/audit-clean.txt)" \
  || { echo "audit FOUND something: build/publish/audit-clean.txt"; grep -A3 'FATAL\|over 5 MiB' "$REPO/build/publish/audit-clean.txt" | head -40; exit 1; }
echo "commits: $(git rev-list --count main), size: $(du -sh .git | cut -f1)"
echo "Clean copy: $DEST (branch main). Not pushed."
