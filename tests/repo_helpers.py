# SPDX-License-Identifier: MIT
"""Small helpers shared by the tests: git revisions that may be missing (the
published copy has rewritten history), and values from the git-ignored
local.env."""
import os
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def have_rev(rev):
    """True if this clone has commit `rev` (the published history has other ids)."""
    try:
        return subprocess.run(["git", "-C", ROOT, "cat-file", "-e", rev + "^{commit}"],
                              capture_output=True).returncode == 0
    except OSError:
        return False


def local_env(name, default=""):
    """$name from the environment, else from local.env (NAME=value or NAME=${NAME-value})."""
    if name in os.environ:
        return os.environ[name]
    try:
        with open(os.path.join(ROOT, "local.env")) as f:
            for line in f:
                m = re.match(r"\s*%s=(.*)$" % re.escape(name), line)
                if m:
                    v = m.group(1).strip()
                    m2 = re.fullmatch(r"\$\{%s:?-(.*)\}" % re.escape(name), v)
                    return m2.group(1) if m2 else v.strip('"')
    except OSError:
        pass
    return default
