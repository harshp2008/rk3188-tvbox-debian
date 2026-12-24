# Publishing: how the GitHub copy is made and kept in step

The GitHub repository is a **scrubbed copy** of the working repository: same
commits, same messages, but with per-unit and personal values replaced and
built images removed from every commit. It is made and updated by scripts, never
by pushing the working repository itself.

## Update the GitHub copy

```bash
tools/publish/publish-sync.sh --dry-run   # build the scrubbed copy, audit it, check it fast-forwards
tools/publish/publish-sync.sh             # same, then push main (never forced)
```

What it does:

1. refuses if tracked files outside `data/` have uncommitted changes;
2. `tools/publish/make-public-copy.sh master`: fresh clone of `master` into
   `build/publish/sync`, rewritten by `tools/publish/filter.py` (git-filter-repo
   as a library): drops `out/`, `backups/`, `local.env` and every `*.img` from all
   commits and applies the replacement rules to every file (also ones with NUL
   bytes) and to every commit message;
3. `tools/publish/audit-sensitive.py` scans every blob of the result; any hit
   stops it;
4. fetches the remote `main` and refuses unless it is an ancestor of the new
   `main`: git-filter-repo is deterministic, so already-published commits come
   out with the same ids and only the new ones are added;
5. pushes: `master` to the remote `main`, any other `BRANCH=` to a remote
   branch of the same name (`PUSH_AS=` renames it). It never force-pushes and
   never changes the repository's visibility.

If step 4 refuses, the rules or the history changed (for example a new
replacement rule): published commits would get new ids. Decide on purpose;
the script will not do it.

## Review a change as a pull request first

```bash
BRANCH=my-branch tools/publish/publish-sync.sh      # remote branch my-branch; main untouched
gh pr create -R harshp2008/rk3188-tvbox-debian --draft --base main --head my-branch
```

**Do not press GitHub's merge button** (merge, squash or rebase): it makes a
commit on the public `main` that the working repository does not have, and every
later sync is then refused. Merge in the working repository instead, and sync:

```bash
git merge --ff-only my-branch        # on master
tools/publish/publish-sync.sh        # public main fast-forwards; GitHub marks the PR merged
```

If `master` got commits after the branch was pushed, `--ff-only` refuses: use a
plain `git merge my-branch`. The sync still fast-forwards. Do not rebase a
branch that is already pushed (its commits would get new ids).

If the button was pressed anyway: nothing is lost, but the public `main` must
then be reconciled by hand (decide on purpose).

## Files that must stay local (git-ignored)

| file | holds |
|---|---|
| `local.env` | the box's MAC, the os-release doc link, the vendor backup folder |
| `local.scrub-rules` | `literal==>replacement` / `regex:…==>…` lines: what gets replaced |
| `local.scrub-literals` | one string per line that must never appear in a published blob |
| `build/publish/venv` | `python3 -m venv build/publish/venv && build/publish/venv/bin/pip install git-filter-repo` |

In a `git worktree` these ignored files are not there: link the two
`local.scrub-*` files into it and point `FILTER_PY` at the venv's `python3`.
`tests/test_publish_sync.py` checks the push targets against a local bare
repository (skipped without git-filter-repo).

Placeholders the rules put in, as readers see them: `data/README.md`.

## In the working repository

`out/` stopped being tracked at commit "Per-unit values out of git…". Checking
out an older commit that still tracks `out/` and coming back deletes those
files from disk (git removes files a checkout stops tracking). They are in the
history; restore without tracking them with
`git archive pre-publish-merge out | tar -x -k` and check `out/SHA256SUMS`.
