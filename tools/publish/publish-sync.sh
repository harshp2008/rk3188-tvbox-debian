#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Sync the scrubbed copy of this repository to its GitHub repo, so the published
# history never diverges from the local one.
#
#   tools/publish/publish-sync.sh            # scrub master, audit, push (fast-forward only)
#   tools/publish/publish-sync.sh --dry-run  # everything except the push
#   BRANCH=x tools/publish/publish-sync.sh   # scrub branch x, push it as branch x
#                                            # (for a pull request; main is not touched)
#   PUSH_AS=name REMOTE=https://github.com/... tools/publish/publish-sync.sh
#
# Only BRANCH=master goes to the remote main by default. Any other branch is
# pushed under its own name; PUSH_AS overrides the remote branch name.
#
# How it stays in step: tools/publish/make-public-copy.sh rewrites the local
# branch with git-filter-repo and the same git-ignored rules every time.
# filter-repo is deterministic, so commits that were already published come
# out with the same ids, and the new ones sit on top. This script refuses to
# push unless the remote's main is an ancestor of the new main (never a force
# push). It never changes the repo's visibility.
#
# Needs: local.scrub-rules, local.scrub-literals (git-ignored), the venv with
# git-filter-repo (build/publish/venv), gh or git credentials for the push.
set -euo pipefail
cd "$(dirname "$0")/../.."
REPO=$PWD
BRANCH=${BRANCH:-master}
if [ "$BRANCH" = master ]; then PUSH_AS=${PUSH_AS:-main}; else PUSH_AS=${PUSH_AS:-$BRANCH}; fi
REMOTE=${REMOTE:-https://github.com/harshp2008/rk3188-tvbox-debian.git}
DEST=$REPO/build/publish/sync
DRY=0
[ "${1:-}" = "--dry-run" ] && DRY=1

[ -z "$(git status --porcelain --untracked-files=no -- . ':!data')" ] \
  || { echo "uncommitted changes to tracked files (outside data/): commit first"; git status --short --untracked-files=no; exit 1; }

# the previous sync's work folder (only this exact folder, only if it is ours)
if [ -e "$DEST" ]; then
  [ -f "$DEST/.publish-sync" ] && [ -d "$DEST/.git" ] || { echo "$DEST exists and is not a sync folder"; exit 1; }
  [ "$(findmnt -n -o TARGET -T "$DEST")" != "$DEST" ] || { echo "$DEST is a mount point"; exit 1; }
  rm -rf -- "$DEST"
fi

DEST=$DEST tools/publish/make-public-copy.sh "$BRANCH"
touch "$DEST/.publish-sync"
cd "$DEST"
git remote add origin "$REMOTE"
if git ls-remote --exit-code origin refs/heads/main >/dev/null 2>&1; then
  git fetch -q origin main
  old=$(git rev-parse origin/main)
  if ! git merge-base --is-ancestor "$old" main; then
    echo "REFUSED: the remote main ($old) is not part of the new history."
    echo "The rules, the filter or already-published history changed. Nothing pushed."
    echo "Compare: git -C $DEST log --oneline origin/main -3; git -C $DEST log --oneline main -3"
    exit 1
  fi
  echo "remote main $old -> new main $(git rev-parse main): $(git rev-list --count "$old"..main) new commit(s)"
else
  echo "remote has no main yet: first push"
fi
echo "push: $BRANCH -> remote branch $PUSH_AS"
if command -v gh >/dev/null && [ "${REMOTE#https://github.com/}" != "$REMOTE" ]; then
  echo "visibility: $(gh repo view "${REMOTE%.git}" --json visibility -q .visibility 2>/dev/null || echo unknown)"
fi
if [ "$DRY" = 1 ]; then echo "DRY RUN: not pushed"; exit 0; fi
git push origin "main:refs/heads/$PUSH_AS"
echo "pushed: $(git rev-parse main) to $PUSH_AS"
