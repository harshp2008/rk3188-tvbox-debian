#!/usr/bin/env python3
"""Test 21 = test 20 + TUN and policy routing (for Tailscale). Config only:
no new patch, the DTBs and the guards stay as in test 20."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tests"))
from test_test4 import config  # noqa: E402
from test_test9 import read  # noqa: E402

CFG20 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test20")
CFG21 = os.path.join(ROOT, "kernel", "config-6.18.66-kiui-test21")
T21 = os.path.join(ROOT, "out", "test21")
WANTED = ("CONFIG_NET_CORE", "CONFIG_TUN", "CONFIG_IP_ADVANCED_ROUTER",
          "CONFIG_IP_MULTIPLE_TABLES", "CONFIG_IPV6_MULTIPLE_TABLES")


# The config fragment asks for TUN and policy routing; no new patch.
class TestFragment(unittest.TestCase):
    def test_symbols(self):
        f = read("kernel", "rk3188-kiui.config")
        for s in WANTED:
            self.assertIn("\n%s=y\n" % s, f)
        # still no NAT and no iptables: no subnet routing / exit node
        self.assertNotIn("CONFIG_NF_NAT=y", f)
        self.assertNotIn("CONFIG_NFT_NAT=y", f)
        self.assertIn("# CONFIG_NETFILTER_XTABLES is not set", f)

    def test_no_new_patch(self):
        names = sorted(os.listdir(os.path.join(ROOT, "kernel", "patches")))
        self.assertEqual(len(names), 27)

    def test_names(self):
        self.assertIn('VERSION="test21', read("initramfs", "os-release"))
        self.assertIn('CONFIG_LOCALVERSION="-kiui-test21"', read("kernel", "rk3188-kiui.config"))


class TestTailscaleOverlay(unittest.TestCase):
    """rootfs/overlay files for Tailscale (docs/tailscale.md)."""

    def test_dropins(self):
        d = ("rootfs", "overlay", "etc", "systemd", "system", "tailscaled.service.d")
        q = read(*d, "10-rk3188-single-queue.conf")
        self.assertIn("\n[Service]\nEnvironment=TS_DEBUG_MAX_QUEUES=1\n", q)
        w = read(*d, "20-rk3188-no-boot-wait.conf")
        self.assertIn("\n[Service]\nType=exec\n", w)

    def test_firewall(self):
        f = read("rootfs", "overlay", "etc", "nftables.conf")
        rules = [l.strip() for l in f.splitlines() if l.strip() and not l.strip().startswith("#")]
        self.assertIn('iifname "tailscale0" ip saddr 100.64.0.0/10 tcp dport 22 accept', rules)
        self.assertIn('iifname "tailscale0" ip6 saddr fd7a:115c:a1e0::/48 tcp dport 22 accept', rules)
        # every tailscale0 rule is ssh from a tailnet range; no inbound UDP is opened
        ts = [r for r in rules if "tailscale0" in r]
        self.assertEqual(len(ts), 2)
        self.assertFalse([r for r in rules if "udp dport" in r and "68" not in r])
        self.assertIn("type filter hook input priority 0; policy drop;", rules)
        self.assertIn("type filter hook forward priority 0; policy drop;", rules)
        # LAN / USB rules as before
        self.assertIn('iifname { "end0", "eth0" } ip saddr 192.168.1.0/24 tcp dport { 22, 139, 445 } accept', rules)
        self.assertIn('iifname "usb0" ip saddr 192.168.7.0/24 tcp dport { 22, 139, 445 } accept', rules)

    def test_no_personal_tailnet_values(self):
        import re
        for parts in (("docs", "tailscale.md"), ("docs", "experiments", "2026-12-04_1400_tailscale-test21.md")):
            t = read(*parts)
            # host addresses in 100.64.0.0/10 (the range itself, 100.64.0.0, is fine)
            hosts = [m for m in re.findall(r"\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d+\.\d+\b", t)
                     if m != "100.64.0.0"]
            self.assertEqual(hosts, [], parts)
            self.assertIsNone(re.search(r"[a-z0-9-]+\.ts\.net", t), parts)
            self.assertNotIn("login.tailscale.com/a/", t)


# The committed test-21 kernel config: what may differ from the earlier one.
@unittest.skipUnless(os.path.exists(CFG21), "test-21 kernel not built yet")
class TestConfig(unittest.TestCase):
    def test_only_tun_and_policy_routing(self):
        a, b = config(CFG20), config(CFG21)
        diff = {k for k in set(a) | set(b) if a.get(k) != b.get(k)}
        for s in WANTED:
            self.assertEqual(b.get(s), "y", s)
        # everything that changed is the name, the five symbols, or a symbol
        # Kconfig derives from them (FIB_RULES, the IPv4/IPv6 routing options)
        allowed = set(WANTED) | {"CONFIG_LOCALVERSION"}
        extra = sorted(k for k in diff - allowed
                       if not k.startswith(("CONFIG_IP_ROUTE_", "CONFIG_IPV6_", "CONFIG_FIB_RULES",
                                            "CONFIG_NET_", "CONFIG_IP_MROUTE", "CONFIG_IP_PIMSM",
                                            "CONFIG_ROUTE_", "CONFIG_NLMON", "CONFIG_MACSEC")))
        self.assertEqual(extra, [])


# The built out/test21 images (skipped until they are built).
@unittest.skipUnless(os.path.isdir(T21), "out/test21 not built yet")
class TestImages(unittest.TestCase):
    def test_sums(self):
        self.assertIn("6.18.66-kiui-test21", read("out", "test21", "VERSION.txt"))
        sums = read("out", "SHA256SUMS")
        for n in range(4):
            self.assertIn("  test21/plan-b/boot-planB-uart%d.img\n" % n, sums)


if __name__ == "__main__":
    unittest.main()
