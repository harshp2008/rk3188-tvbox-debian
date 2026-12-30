#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""tools/publish/publish-sync.sh against a throwaway repository and a local bare
"remote": what gets scrubbed, which remote branch it lands on, and that it
refuses rewritten history. Laptop only, no network."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = ("publish-sync.sh", "make-public-copy.sh", "filter.py", "audit-sensitive.py")
SECRET = "my-wifi-name"


def filter_python():
    """a python that can import git_filter_repo, or None"""
    for py in (os.environ.get("FILTER_PY"), os.path.join(ROOT, "build", "publish", "venv", "bin", "python3"),
               sys.executable):
        if py and os.path.exists(py) and subprocess.run(
                [py, "-c", "import git_filter_repo"], capture_output=True).returncode == 0:
            return py
    return None


PY = filter_python()


# tools/publish/publish-sync.sh against throwaway local repositories.
@unittest.skipUnless(PY, "git-filter-repo not installed (docs/publishing.md)")
class TestPublishSync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="w11c-sandbox.", dir="/tmp")
        self.addCleanup(self.remove_tmp)
        self.repo = os.path.join(self.tmp, "repo")
        self.remote = os.path.join(self.tmp, "remote.git")
        self.env = dict(os.environ, FILTER_PY=PY, HOME=self.tmp, REMOTE=self.remote,
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@invalid",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@invalid")
        for k in ("BRANCH", "PUSH_AS", "DEST"):
            self.env.pop(k, None)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.remote], check=True)
        os.makedirs(os.path.join(self.repo, "tools", "publish"))
        for name in TOOLS:
            shutil.copy2(os.path.join(ROOT, "tools", "publish", name), os.path.join(self.repo, "tools", "publish", name))
        self.write(".gitignore", "build/\n/local.scrub-rules\n/local.scrub-literals\n")
        self.write("local.scrub-rules", "%s==>example-ssid\n" % SECRET)
        self.write("local.scrub-literals", "%s\n" % SECRET)
        self.git("init", "-q", "-b", "master")
        self.commit("log.txt", "joined %s\n" % SECRET, "first")

    # Delete the sandbox, after checking it is not a mount point.
    def remove_tmp(self):
        self.assertFalse(os.path.ismount(self.tmp))
        shutil.rmtree(self.tmp)

    # Write a file in the sandbox repository.
    def write(self, path, text):
        with open(os.path.join(self.repo, path), "w") as f:
            f.write(text)

    # Run git in the sandbox repository (or repo) and return its output.
    def git(self, *args, repo=None):
        return subprocess.run(["git", "-C", repo or self.repo] + list(args), env=self.env,
                              capture_output=True, text=True, check=True).stdout.strip()

    # Write one file and commit it.
    def commit(self, path, text, message):
        self.write(path, text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    # Run publish-sync.sh with extra arguments and environment.
    def sync(self, *args, **env):
        return subprocess.run([os.path.join(self.repo, "tools", "publish", "publish-sync.sh")] + list(args),
                              env=dict(self.env, **env), capture_output=True, text=True)

    # The commit a ref points to in the fake remote.
    def rev(self, ref):
        return self.git("rev-parse", ref, repo=self.remote)

    # The branch names in the fake remote.
    def branches(self):
        return self.git("for-each-ref", "--format=%(refname:short)", "refs/heads", repo=self.remote).split()

    def test_master_goes_to_main_scrubbed(self):
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.branches(), ["main"])
        self.assertEqual(self.git("show", "main:log.txt", repo=self.remote), "joined example-ssid")

    def test_dry_run_pushes_nothing(self):
        r = self.sync("--dry-run")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.branches(), [])

    def test_other_branch_does_not_touch_main(self):
        self.assertEqual(self.sync().returncode, 0)
        before = self.rev("main")
        self.git("checkout", "-q", "-b", "topic")
        self.commit("new.txt", "about %s\n" % SECRET, "topic work")
        r = self.sync(BRANCH="topic")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.rev("main"), before)
        self.assertEqual(sorted(self.branches()), ["main", "topic"])
        self.assertEqual(self.rev("topic~1"), before)     # fast-forward of main: mergeable as is
        self.assertEqual(self.git("show", "topic:new.txt", repo=self.remote), "about example-ssid")

    def test_review_branch_still_merges_after_master_moved(self):
        self.assertEqual(self.sync().returncode, 0)
        self.git("checkout", "-q", "-b", "topic")
        self.commit("new.txt", "about %s\n" % SECRET, "topic work")
        self.assertEqual(self.sync(BRANCH="topic").returncode, 0)
        # master gets another commit and is published before the merge
        self.git("checkout", "-q", "master")
        self.commit("other.txt", "y\n", "master moved")
        self.assertEqual(self.sync().returncode, 0)
        self.git("merge", "-q", "--no-edit", "topic")
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # the pushed branch is now part of main (GitHub shows the PR as merged)
        self.git("merge-base", "--is-ancestor", "topic", "main", repo=self.remote)

    def test_push_as_names_the_remote_branch(self):
        self.assertEqual(self.sync().returncode, 0)
        self.commit("new.txt", "x\n", "second")
        before = self.rev("main")
        r = self.sync(PUSH_AS="review")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(self.rev("main"), before)
        self.assertEqual(self.rev("review~1"), before)

    def test_rewritten_history_is_refused(self):
        self.assertEqual(self.sync().returncode, 0)
        before = self.rev("main")
        self.write("local.scrub-rules", "%s==>another-placeholder\n" % SECRET)
        r = self.sync()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("REFUSED", r.stdout)
        self.assertEqual(self.rev("main"), before)

    def test_public_address_stops_the_push(self):
        # the two dropped-character forms of 192.168.7.2 are let through ...
        self.commit("serial.log", "2.168.7.2, Ethernet\n92.168.7.2/24\n", "captures")
        r = self.sync()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        before = self.rev("main")
        # ... any other public address is not
        public = ".".join(("93", "184", "216", "34"))  # joined here: the audit reads this file too
        self.commit("addr.txt", "seen from %s\n" % public, "address")
        self.assertNotEqual(self.sync().returncode, 0)
        self.assertEqual(self.rev("main"), before)

    def test_leftover_literal_stops_the_push(self):
        self.write("local.scrub-literals", "%s\njoined\n" % SECRET)
        r = self.sync()
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.branches(), [])


if __name__ == "__main__":
    unittest.main()
