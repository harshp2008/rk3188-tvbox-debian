#!/usr/bin/env python3
"""The box as an MCP hub (docs/mcp-hub.md): the overlay files for the hub user's limits and the tailnet names
in /etc/hosts, and no personal tailnet values in the docs."""
import importlib.machinery
import importlib.util
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test9 import read  # noqa: E402

OV = ("rootfs", "overlay")


# Import the rk3188-tailnet-hosts script (no .py suffix) as a module.
def hosts_module():
    p = os.path.join(ROOT, *OV, "usr", "local", "sbin", "rk3188-tailnet-hosts")
    loader = importlib.machinery.SourceFileLoader("tailnet_hosts", p)
    spec = importlib.util.spec_from_loader("tailnet_hosts", loader)
    m = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    loader.exec_module(m)
    return m


STATUS = """{"BackendState": "Running", "MagicDNSSuffix": "example-tailnet.ts.net",
 "Self": {"DNSName": "box.example-tailnet.ts.net.", "TailscaleIPs": ["100.64.0.1", "fd7a:115c:a1e0::1"]},
 "Peer": {"a": {"DNSName": "laptop.example-tailnet.ts.net.", "TailscaleIPs": ["100.64.0.2"]},
          "b": {"DNSName": "shared.other-tailnet.ts.net.", "TailscaleIPs": ["100.64.0.3"]},
          "c": {"DNSName": "", "TailscaleIPs": ["100.64.0.4"]}}}"""


# The systemd limits on the hub user's slice.
class TestLimits(unittest.TestCase):
    def test_slice_dropin(self):
        f = read(*OV, "etc", "systemd", "system", "user-988.slice.d", "50-mcpgw-limits.conf")
        for line in ("[Slice]", "MemoryHigh=192M", "MemoryMax=256M", "TasksMax=256", "CPUWeight=50"):
            self.assertIn("\n" + line + "\n", "\n" + f)


# rk3188-tailnet-hosts writes only its own block in the hosts file.
class TestTailnetHosts(unittest.TestCase):
    def setUp(self):
        self.m = hosts_module()
        self.d = tempfile.mkdtemp(prefix="w11c-sandbox.", dir="/tmp")
        # cleanups run last-in first-out: files first, then the (now empty) folder
        self.addCleanup(lambda: os.rmdir(self.d))
        self.addCleanup(lambda: [os.remove(os.path.join(self.d, x)) for x in os.listdir(self.d)] and None)
        self.hosts = os.path.join(self.d, "hosts")
        with open(self.hosts, "w") as f:
            f.write("127.0.0.1\tlocalhost\n::1\tlocalhost ip6-localhost\n")
        self.m.HOSTS = self.hosts

    # Run the script against a faked 'tailscale status' answer.
    def run_with(self, out, rc=0):
        res = mock.Mock(returncode=rc, stdout=out, stderr="")
        real_mkstemp = tempfile.mkstemp
        with mock.patch.object(self.m.subprocess, "run", return_value=res), \
             mock.patch.object(self.m.tempfile, "mkstemp", lambda dir, prefix: real_mkstemp(dir=self.d, prefix=prefix)):
            self.m.main()
        return open(self.hosts).read()

    def test_block_only_own_tailnet_ipv4(self):
        t = self.run_with(STATUS)
        self.assertTrue(t.startswith("127.0.0.1\tlocalhost\n::1\tlocalhost ip6-localhost\n"))
        block = t[t.index(self.m.BEGIN):]
        self.assertIn("100.64.0.1\tbox.example-tailnet.ts.net", block)
        self.assertIn("100.64.0.2\tlaptop.example-tailnet.ts.net", block)
        self.assertNotIn("other-tailnet", block)
        self.assertNotIn("fd7a:", block)
        self.assertTrue(block.rstrip().endswith(self.m.END))
        # idempotent, one block only
        self.assertEqual(self.run_with(STATUS), t)
        self.assertEqual(t.count(self.m.BEGIN), 1)

    def test_not_running_leaves_file_and_exits_0(self):
        before = self.run_with(STATUS)
        with self.assertRaises(SystemExit) as cm:
            self.run_with('{"BackendState": "Starting"}')
        self.assertEqual(cm.exception.code, 0)
        with self.assertRaises(SystemExit) as cm:
            self.run_with("", rc=1)
        self.assertEqual(cm.exception.code, 0)
        self.assertEqual(open(self.hosts).read(), before)

    def test_units(self):
        svc = read(*OV, "etc", "systemd", "system", "rk3188-tailnet-hosts.service")
        tim = read(*OV, "etc", "systemd", "system", "rk3188-tailnet-hosts.timer")
        self.assertIn("Type=oneshot", svc)
        self.assertNotIn("sleep", svc)
        self.assertIn("\nOnBootSec=2min\n", tim)   # not inside the boot (≈ 27 s here)
        self.assertIn("\nOnUnitActiveSec=5min\n", tim)


# The published docs hold no personal tailnet values.
class TestDocs(unittest.TestCase):
    def test_no_personal_tailnet_values(self):
        for parts in (("docs", "mcp-hub.md"), ("docs", "experiments", "2026-12-04_1500_mcp-hub-on-box.md")):
            t = read(*parts)
            hosts = [m for m in re.findall(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+\b", t)]
            self.assertEqual(hosts, [], parts)
            self.assertEqual(re.findall(r"\b[a-z0-9-]+\.[a-z0-9-]+\.ts\.net\b", t), [], parts)
            self.assertNotIn("login.tailscale.com/a/", t)


if __name__ == "__main__":
    unittest.main()
