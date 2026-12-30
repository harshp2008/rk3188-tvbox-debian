#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""git-filter-repo as a library, run inside a fresh clone (make-public-copy.sh):
drops out/, backups/, local.env and every *.img from all history, and applies
the replacement rules to EVERY blob (also the ones with NUL bytes, which
filter-repo's own --replace-text leaves alone) and to commit messages.

Rules file format (as filter-repo's --replace-text):
  literal==>replacement
  regex:pattern==>replacement
"""
import re
import sys

import git_filter_repo as fr

rules = []
with open(sys.argv[1], "rb") as f:
    for line in f.read().splitlines():
        if not line.strip() or line.startswith(b"#"):
            continue
        pat, _, rep = line.partition(b"==>")
        if pat.startswith(b"regex:"):
            rx = re.compile(pat[len(b"regex:"):])
        else:
            rx = re.compile(re.escape(pat))
        rules.append((rx, rep))


# Apply every replacement rule to a byte string.
def scrub(data):
    for rx, rep in rules:
        data = rx.sub(lambda m, r=rep: r, data)
    return data


# git-filter-repo callback: scrub one file version.
def blob_cb(blob, _metadata):
    blob.data = scrub(blob.data)


# git-filter-repo callback: scrub one commit message.
def message_cb(message):
    return scrub(message)


args = fr.FilteringOptions.parse_args(
    ["--force", "--quiet", "--invert-paths", "--path", "out/", "--path", "backups/",
     "--path", "local.env", "--path-glob", "*.img"])
fr.RepoFilter(args, blob_callback=blob_cb, message_callback=message_cb).run()
