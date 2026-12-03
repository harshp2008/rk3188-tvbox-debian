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
5. `git push origin main`. It never force-pushes and never changes the
   repository's visibility.

If step 4 refuses, the rules or the history changed (for example a new
replacement rule): published commits would get new ids. Decide on purpose;
the script will not do it.

## Files that must stay local (git-ignored)

| file | holds |
|---|---|
| `local.env` | the box's MAC, the os-release doc link, the vendor backup folder |
| `local.scrub-rules` | `literal==>replacement` / `regex:…==>…` lines: what gets replaced |
| `local.scrub-literals` | one string per line that must never appear in a published blob |
| `build/publish/venv` | `python3 -m venv build/publish/venv && build/publish/venv/bin/pip install git-filter-repo` |

Placeholders the rules put in, as readers see them: `data/README.md`.

## In the working repository

`out/` stopped being tracked at commit "Per-unit values out of git…". Checking
out an older commit that still tracks `out/` and coming back deletes those
files from disk (git removes files a checkout stops tracking). They are in the
history; restore without tracking them with
`git archive pre-publish-merge out | tar -x -k` and check `out/SHA256SUMS`.
