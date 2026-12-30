# Experiment: codebase cleanup (branch `cleanup/2026-12`)

**Result: IN PROGRESS.** Dead code, layout, comments and docs. No behaviour
changes. **The box is not touched** (no ssh, no flash, no USB).

| | |
|---|---|
| Date | 2026-12-30, started 14:51 IST (unattended work-queue run `cleanup-rk3188`, attempt 1, Claude Code, Claude Sonnet 5.6) |
| Repo | the working repository (local only, no remote); public copy `harshp2008/rk3188-tvbox-debian` |
| Branch | `cleanup/2026-12`, a worktree under `build/worktrees/` |
| Base | `df25e06` (branch `rk3188-publish`, the open draft pull request #1, itself on `master` `5a6b85d`) |
| Laptop | hostname `harsh`, HP Laptop 15-fd1xxx, Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM, Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic |
| Tools | git 2.43.0, Python 3.12.3, git-filter-repo 2.47.0, gitleaks 8.30.1, gh 2.45.0; for this run only, in a throwaway venv: ruff 0.17.8, pyflakes 4.1.0, vulture 2.16, shellcheck 0.12.0.1, mypy 2.5.0 |
| Load at start | 3.5 to 6.9 (1-min to 15-min), 12 `claude` processes; no timing measured |

## Why based on PR #1's branch

The only open pull request on the public copy is
[#1](https://github.com/harshp2008/rk3188-tvbox-debian/pull/1) (`rk3188-publish`
into `main`, draft). It changes the README, `docs/`, several tests and
`tools/publish`, all of which this cleanup touches, so the cleanup is stacked
on it: the new pull request's base is `rk3188-publish`, not `main`.

## Fixed rules for this run

Files that go into the images (`initramfs/`, `kernel/`, `rootfs/`) are not
edited, not even their comments: one changed byte changes the reference hashes.

## Baseline (before any change)

| run (`tests/run-all.sh`) | tests | failed | errors | skipped |
|---|---|---|---|---|
| no build inputs | 343 | 0 | 0 | 91 |
| build inputs linked into the worktree | 343 | 1 | 0 | 5 |

The one failure with linked inputs (`test_list_has_e2fsck`) is caused by the
linking (the generated initramfs list holds the main checkout's absolute
paths). Run by itself in the main checkout it passes. Without inputs the 8
`publish-sync` tests skip too (no `git-filter-repo` venv in a fresh worktree).

| lint (no lint configuration in the repo) | findings |
|---|---|
| `ruff check --isolated --select E4,E7,E9,F`, all `.py` | 87 |
| `pyflakes`, all `.py` | 2 |
| `shellcheck`, the shell scripts | 68 |
| `mypy --ignore-missing-imports tools/*.py` | 1 |

## Commits and how to revert each

(filled in as the work goes)

## NEEDS_DECISION (found, not changed)

(filled in as the work goes)

## Choices made, and how to undo each

(filled in as the work goes)

## Done / To do / Bugs

**Done:** baseline; worktree.

**To do:** 1 dead code, 2 layout, 3 comments, 4 organisation-audit fixes,
5 docs, 6 final checks, publish copy, draft pull request.

**Bugs found:** none yet.
