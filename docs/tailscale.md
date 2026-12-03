# Tailscale on the box (remote ssh over a tailnet)

How this project's box runs [Tailscale](https://tailscale.com) so it can be reached
by ssh from anywhere, without opening any port to the internet. Done on test 21
(2026-12-03), Debian 13 "trixie" armhf, root on the eMMC. Record of the session:
`experiments/2026-12-04_1400_tailscale-test21.md`.

Every personal value below is a placeholder:

| placeholder | what it is | where you find yours |
|---|---|---|
| `<box-lan-ip>` | the box's address on your LAN | your router, or `ip -br a` on the box |
| `<box-tailnet-ip>` | the box's Tailscale IPv4 (100.x.y.z) | `tailscale ip -4` on the box, or the admin console |
| `<tailnet>` | your tailnet's DNS name (`<something>.ts.net`) | admin console, "DNS" |
| `<login-url>` | the one-time URL `tailscale up` prints | the box's terminal, once |

What is on and what is off:

| | |
|---|---|
| tailnet ssh to the box | **on**: plain OpenSSH on port 22, reached over `tailscale0` |
| Tailscale SSH (`--ssh`) | off |
| subnet router, exit node | off (and the kernel has no NAT; `forward` chain drops everything) |
| Tailscale DNS (MagicDNS on the box) | **off** (`--accept-dns=false`): the box keeps its own resolver |
| tailscaled's own firewall rules | off (`--netfilter-mode=off`): the box's nftables file decides |
| inbound UDP 41641 | **not opened** (see "Firewall") |

## 1. Kernel: TUN and policy routing (test 21)

tailscaled needs `/dev/net/tun`. The test-1…20 kernels did not have it
(`CONFIG_NET_CORE` off, so no `CONFIG_TUN`; modules are off, so it cannot be
loaded later), and `ip rule` answered "Operation not supported". Test 21 adds,
in `kernel/rk3188-kiui.config`:

```
CONFIG_NET_CORE=y
CONFIG_TUN=y
CONFIG_IP_ADVANCED_ROUTER=y
CONFIG_IP_MULTIPLE_TABLES=y
CONFIG_IPV6_MULTIPLE_TABLES=y
```

Nothing else changed (resolved config: the name, those five and what they select,
`FIB_RULES`; zImage +29 KiB; DTBs byte-identical). Still no NAT, no
iptables/xtables. Check on a running box:

```bash
ls -l /dev/net/tun   # crw-rw-rw- 10,200
ip rule              # lists rules instead of "Operation not supported"
```

Userspace networking (`tailscaled --tun=userspace-networking`) would run without
TUN, but tailnet connections then reach local services from `lo`, which this
firewall accepts on every port: Samba would be reachable from the tailnet and the
nftables rules below would not apply. That is why the kernel was rebuilt.

## 2. Install from Tailscale's apt repository (key checked, pinned)

On the laptop, fetch the key and check its fingerprint against a second source:

```bash
curl -fsSLO https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg
gpg --show-keys --with-fingerprint trixie.noarmor.gpg
# must be: 2596 A99E AAB3 3821 893C  0A79 458C A832 957F 5868
#          Tailscale Inc. (Package repository signing key) <info@tailscale.com>
curl -fsSL 'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x2596A99EAAB33821893C0A79458CA832957F5868' \
  | gpg --show-keys --with-fingerprint     # same fingerprint
```

Copy it to the box and add the repository with `Signed-By=`, so the key is trusted
for this one repository only (no `curl | sh`, no key in `trusted.gpg.d`):

```bash
scp trixie.noarmor.gpg root@<box-lan-ip>:/tmp/
ssh root@<box-lan-ip>
install -m 0644 /tmp/trixie.noarmor.gpg /usr/share/keyrings/tailscale-archive-keyring.gpg
cat > /etc/apt/sources.list.d/tailscale.sources <<'EOF'
Types: deb
URIs: https://pkgs.tailscale.com/stable/debian
Suites: trixie
Components: main
Signed-By: /usr/share/keyrings/tailscale-archive-keyring.gpg
EOF
apt-get update && apt-get install tailscale
```

This installed `tailscale` 1.106.3 (armhf) and `tailscale-archive-keyring`, plus
Debian's `iptables` as a dependency (unused: the kernel has no xtables, and
tailscaled's netfilter mode is off). `tailscaled.service` is enabled by the package.

## 3. Two systemd drop-ins (in `rootfs/overlay/`)

Copy both before the first start:

```bash
mkdir -p /etc/systemd/system/tailscaled.service.d
# from this repo: rootfs/overlay/etc/systemd/system/tailscaled.service.d/*.conf
systemctl daemon-reload && systemctl restart tailscaled
```

| file | why |
|---|---|
| `10-rk3188-single-queue.conf` (`Environment=TS_DEBUG_MAX_QUEUES=1`) | without it tailscaled exits at once and systemd restarts it forever: `CreateTUN("tailscale0"): … cannot acquire all active queues: active queues rx=0 tx=4`. It opens the TUN multi-queue and counts rx queues in `/sys/class/net/tailscale0/queues/`; with `CONFIG_RPS` off there are none. One queue is plenty on this box. `TS_DEBUG_*` is a debug knob, so recheck after Tailscale upgrades; the other fix is `CONFIG_RPS=y` |
| `20-rk3188-no-boot-wait.conf` (`Type=exec`) | the packaged unit is `Type=notify`; tailscaled needs ≈ 3.7 s on this CPU to report ready, and `multi-user.target` waited for it: systemd's userspace time went from ≈ 10.5 s to ≈ 17 s. With `Type=exec` boot does not wait (≈ 10.4–12 s); tailscaled is online ≈ 2.5 s after ssh answers either way |

## 4. Firewall (`rootfs/overlay/etc/nftables.conf`)

Only the Tailscale line changed; the LAN and USB rules are as before:

```diff
-    iifname "tailscale0" tcp dport 22 accept
+    iifname "tailscale0" ip saddr 100.64.0.0/10 tcp dport 22 accept
+    iifname "tailscale0" ip6 saddr fd7a:115c:a1e0::/48 tcp dport 22 accept
```

* ssh only, only on `tailscale0`, only from tailnet source ranges.
* Nothing extra for UDP 41641: the output chain accepts everything the box sends,
  and the replies (WireGuard, STUN, DERP over TCP 443) come back as `established`.
  An inbound `udp dport 41641 accept` was **not** added: over IPv6 the box has a
  global address, so it would be open to the whole internet. Direct (non-relayed)
  connections still formed in practice.
* `forward` stays `policy drop`.

Apply and check: `nft -c -f /etc/nftables.conf && systemctl restart nftables`.
From a LAN machine, 22 must answer and other ports must time out (dropped, not
refused), e.g. `nc -zv -w4 <box-lan-ip> 22`, then 80 and 8080.

tailscaled's iptables probe leaves four **empty** tables (`ip filter`, `ip nat`,
`ip6 filter`, `ip6 nat`, no chains) through `iptables-nft`; they filter nothing.

## 5. Join the tailnet

```bash
tailscale up --hostname=rk3188-box --accept-dns=false --netfilter-mode=off
```

It prints `<login-url>`; open it in a browser logged in to your tailnet and
approve the device. Over a non-interactive ssh the command waits for that; run it
in a terminal, or as `systemd-run --unit=ts-up … tailscale up … --timeout=30m` and
read its output. The URL is one-time: do not paste it into logs you publish.

Then, in the [admin console](https://login.tailscale.com/admin/machines):
**"⋯" → Disable key expiry** for this machine. Otherwise the node key expires
after 180 days and a headless server silently leaves the tailnet.

Check:

```bash
tailscale status                     # rk3188-box and your other devices
tailscale debug prefs | grep -E '"(CorpDNS|RunSSH|AdvertiseRoutes|ExitNodeID|NetfilterMode)"'
# CorpDNS false, RunSSH false, AdvertiseRoutes null, ExitNodeID "", NetfilterMode 0
resolvectl dns                       # still your own DNS server
```

From another tailnet device:

```bash
tailscale ping <box-tailnet-ip>      # "via <ip>:41641" = direct, "via DERP(...)" = relayed
ssh root@<box-tailnet-ip>            # or ssh root@rk3188-box.<tailnet> with MagicDNS on that device
```

## 6. What was verified on the box

Plain reboots (5), `reboot loader`, the pen-drive override both ways: all came back
by themselves, tailscaled active and online without help each time, ssh over the
tailnet from the laptop worked; shutdown 4.8–8.2 s without timeouts (tailscaled
stops in ≈ 1.5 s, its `--cleanup` takes ≈ 0.9 s); the USB console (ttyGS0) fix
still ends the session at shutdown; protected eMMC areas unchanged. Numbers in the
experiment record.

## Undo

```bash
tailscale logout; apt-get purge tailscale tailscale-archive-keyring
rm /etc/apt/sources.list.d/tailscale.sources /usr/share/keyrings/tailscale-archive-keyring.gpg
rm /etc/systemd/system/tailscaled.service.d/10-rk3188-single-queue.conf \
   /etc/systemd/system/tailscaled.service.d/20-rk3188-no-boot-wait.conf
systemctl daemon-reload
```

Remove the device in the admin console as well. The `tailscale0` lines in the
nftables file are harmless without Tailscale. Test 20 (no TUN) is the kernel
rollback (`flash-and-rollback.md`).
