# Experiment: codebase cleanup (branch `cleanup/2026-12`)

**Result: DONE, not merged.** Dead code, layout, comments and docs. No behaviour
changes; test results equal the baseline. **The box was not touched** (no ssh,
no flash, no USB).

| | |
|---|---|
| Date | 2026-12-30, 14:51 IST to about 15:15 IST (unattended work-queue run `cleanup-rk3188`, attempt 1, Claude Code, Claude Sonnet 5.6) |
| Repo | the working repository (local only, no remote); public copy `harshp2008/rk3188-tvbox-debian` |
| Branch | `cleanup/2026-12`, a worktree under `build/worktrees/` |
| Base | `df25e06` (branch `rk3188-publish`, the open draft pull request #1, itself on `master` `5a6b85d`) |
| Head | the commit that last changed this record; the work commits are listed below |
| Laptop | hostname `harsh`, HP Laptop 15-fd1xxx, Intel Core Ultra 7 155H (16 cores, 22 threads), 22 GiB RAM, Ubuntu 24.04.5 LTS, GNOME Shell 46.0, kernel 7.0.0-56-generic |
| Tools | git 2.43.0, Python 3.12.3, git-filter-repo 2.47.0, gitleaks 8.30.1, gh 2.45.0; for this run only, in a throwaway venv: ruff 0.17.8, pyflakes 4.1.0, vulture 2.16, shellcheck 0.12.0.1, mypy 2.5.0 |
| Load at start | 3.5 to 6.9 (1-min to 15-min), 12 `claude` processes |

## Why based on PR #1's branch

The only open pull request on the public copy is
[#1](https://github.com/harshp2008/rk3188-tvbox-debian/pull/1) (`rk3188-publish`
into `main`, draft). It changes the README, `docs/`, several tests and
`tools/publish`, all of which this cleanup touches, so the cleanup is stacked
on it: the new pull request's base is `rk3188-publish`, not `main`.

## Fixed rule for this run

Files that go into the images (`initramfs/`, `kernel/`, `rootfs/`) are not
edited, not even their comments: one changed byte changes the reference hashes.

## Tests (`tests/run-all.sh`, laptop only)

| run | tests | failed | errors | skipped |
|---|---|---|---|---|
| before, no build inputs | 343 | 0 | 0 | 91 |
| before, build inputs linked into the worktree | 343 | 1 | 0 | 5 |
| after, fresh clone, no build inputs | 343 | 0 | 0 | 91 |
| after, build inputs linked in | 343 | 1 | 0 | 5 |

The one failure with linked inputs (`test_list_has_e2fsck`) is the same before
and after and is caused by the linking (the generated initramfs list holds the
main checkout's absolute paths). Run by itself in the main checkout it passed.
Without inputs the 8 `publish-sync` tests skip too (no `git-filter-repo` venv
in a fresh clone). The suite was also run after each part, with the linked
baseline's counts each time. It took 5.8 s without inputs and 26.7 s with them
at the end, with other work running (load 1.9 to 4.7); not a measurement.

| lint (no lint configuration in the repo) | before | after |
|---|---|---|
| `ruff check --isolated --select E4,E7,E9,F`, all `.py` | 87 | 85 |
| `pyflakes`, all `.py` | 2 | 0 |
| `shellcheck`, the shell scripts | 68 | 67 |
| `mypy --ignore-missing-imports tools/*.py` | 1 | 1 |

The remaining `ruff` findings are one-letter names (`l`) and several statements
on one line. Rewriting them is restyling, not cleanup, so they were left.
No formatter is configured in the repo, so none was run.

Other checks:

* `initramfs/`, `kernel/`, `rootfs/`, `boards/` and `data/` are unchanged from
  the base, so every reference hash stands. No image was rebuilt.
* The comment commits only add lines: all 36 files parsed to the same syntax
  tree before and after.
* Over the whole branch, ignoring comments and docstrings, the Python code
  differs only by the unused names removed and the two `tools/box` paths in
  `tests/test_test8.py`. The shell code differs only by the removed script and
  variable, the two `tools/box` paths and the syntax-check glob.
* The `tools/box` scripts were not run (they need the box); they pass the shell
  syntax check.

## What was done

| part | result |
|---|---|
| 1. dead code | `tools/rootfs-recipe.sh`; 2 unused imports; 3 unused constants; 1 unused shell variable. Every other script has a referrer. `tools/qemu-smoke.py`'s `scenario_*` functions look unused but are called by name through `globals()` |
| 2. layout | the ten `box-*` scripts to `tools/box/`. No code file is over 600 lines, so nothing was split |
| 3. comments | 224 of 305 counted items (modules, classes, public functions) had none; all have one now. Test methods, `setUp`, `main` and `_private` helpers were not counted. Every module already had a header. 6 files with stale or wrong comments fixed. No commented-out code and no TODOs found |
| 4. organisation audit, rk3188 list | all 5 items were already marked done on 2026-12-25 (PR #1). Re-checked: still so; 3 of the 6 old test papers still stay because files inside the images name them. Nothing new to mark, so the audit file was not edited |
| 5. docs | new `docs/ARCHITECTURE.md`; README and `docs/INDEX.md` point at it and at `tools/box/` |

## Commits and how to revert each

Undo newest first.

| local commit | what | revert |
|---|---|---|
| `dd8e378` | this record (first version) | `git revert dd8e378` |
| `5ea3136` | remove `tools/rootfs-recipe.sh` | `git revert 5ea3136` |
| `8456b89` | remove two unused imports | `git revert 8456b89` |
| `c44090c` | remove three unused constants | `git revert c44090c` |
| `91f0920` | `pendrive-guard`: unused variable | `git revert 91f0920` |
| `9551816` | move `box-*` to `tools/box/` | `git revert 9551816` (after the later commits that touch those files) |
| `931206d` | comments in `tools/` | `git revert 931206d` |
| `4a81a0b` | comments in `tests/` | `git revert 4a81a0b` |
| `705120c` | stale comment fixes | `git revert 705120c` |
| `2bf221a` | docs | `git revert 2bf221a` |

Everything at once: the work is only on branch `cleanup/2026-12`;
`git worktree remove --force build/worktrees/cleanup-2026-12`, then
`git branch -D cleanup/2026-12`, leaves `master` and `rk3188-publish` as they
were. `--force` is needed because the worktree still holds links to the main
checkout's build inputs (`src`, `toolchain`, `out`, `build/*`, `local.*`,
`data/images/*.img`); removing it deletes the links, not what they point at.
They were left because the laptop's command guard refused a bulk delete.

## The public copy and pull request

Draft pull request
[rk3188-tvbox-debian#2](https://github.com/harshp2008/rk3188-tvbox-debian/pull/2),
base `rk3188-publish`, not merged. Made with
`tools/publish/make-public-copy.sh cleanup/2026-12` into a temporary folder.

| check on the scrubbed copy | result |
|---|---|
| the tool's own audit | clean |
| scrub literals (27), tree and every object in history, also ignoring case | 0 hits |
| `gitleaks git` and `gitleaks dir` 8.30.1 | clean |
| `trufflehog git` and `filesystem` 3.101.0 (release checksum verified, `--no-verification`) | 0 secrets |
| blobs over 10 MB | none (largest 2,457,600 bytes) |
| `backups/`, `build/`, `out/`, `toolchain/`, `src/`, `local.env`, `local.scrub-*`, `*.img` in any commit | none |
| head of PR #1 (`daacbee`) is an ancestor (no force push) | yes |
| `tests/run-all.sh` in the copy | 343 run, 0 failed, 101 skipped (more than locally: tests that look up commit ids skip on rewritten history) |

The checks are repeated for every later push.

| local | public |
|---|---|
| `dd8e378` | `119d1dc` |
| `5ea3136` | `3f2d790` |
| `8456b89` | `2b48162` |
| `c44090c` | `3fb44fd` |
| `91f0920` | `f2be984` |
| `9551816` | `8ecb252` |
| `931206d` | `3ed31a1` |
| `4a81a0b` | `b12ce78` |
| `705120c` | `105574b` |
| `2bf221a` | `774d0de` |
| `ad529f8` | `b9bb5f7` |

## NEEDS_DECISION (found, not changed)

1. **`tools/build-kernel.sh` skips a patch that does not apply.** The loop runs
   `patch --dry-run ... && patch ...`; a patch that fails for any reason, not
   only because it is already applied, is passed over and the build goes on
   without it (`set -e` does not act inside an `&&` list). Suggested: when the
   dry run fails, check with `patch -R --dry-run` that the patch is already
   applied, and stop otherwise.
2. **`tools/pendrive-guard.sh` does not require a removable drive**, it only
   prints a note; the header comment said it did. The comment was corrected.
   Decide whether the note is enough (the USB, size and "not this laptop's
   disk" checks still apply).

## Bugs found

| bug | state |
|---|---|
| `build-kernel.sh` silently skips a failing patch | not fixed (behaviour change), NEEDS_DECISION 1 |
| stale comments: "no local patches" (there are 27), a method `Rk.run()` that does not exist, `removable` as a requirement, `run-check.sh`, "test-4/5/6" | fixed |
| tooling, not the repo: a `gortex` edit given relative paths wrote into the main checkout instead of this worktree | caught at once; the four edits were moved here as a patch and reversed in the main checkout, which then showed only the earlier `data/` change |

## Choices made, and how to undo each

| choice | why | undo |
|---|---|---|
| stacked on `rk3188-publish`; the pull request's base is that branch | PR #1 changes files this work edits | change the base to `main` after #1 is merged |
| image inputs not edited, not even comments | one byte changes the reference hashes | nothing to undo |
| `tools/box/` keeps the `box-` prefix | the scripts are copied to the box by name and call each other | `git mv` |
| older experiment records keep the old `tools/box-*` paths | they are a dated notebook; `ARCHITECTURE.md` maps old to new | edit the records |
| `#` comments, not docstrings, for new comments | several tools print `__doc__` | nothing to undo |
| test methods get no comment | their names say what they check | add them |
| `rootfs-recipe.sh` removed, not archived | its own header said superseded; git keeps it | `git revert 5ea3136` |
| `tools/box/*.sh` added to the syntax check in `run-all.sh` | the move would have dropped them from it | revert with `9551816` |
| draft pull request, no sync to the public `main` | this run was told so | merge as for PR #1 (`2026-12-25_0031_publish-sync.md`, "Merging") |

## Done / To do

**Done:** baseline, parts 1 to 6, this record.

**To do (owner):** review; merge PR #1 first, then this branch (not with
GitHub's merge button, see `docs/publishing.md`); decide the two items above.

**Next run:** fix NEEDS_DECISION 1 with a test, if approved.
