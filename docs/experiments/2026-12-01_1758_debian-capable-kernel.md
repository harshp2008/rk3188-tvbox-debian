# Experiment: test-4 build — Debian-capable kernel (time32, systemd, nftables), USB host and EMAC fixes, new init

**Status: laptop-only work, DONE; test 4 NOT yet tried on the box.** Nothing
in this session touched the box: no adb, no rkflashtool, no serial port, no
sudo, no block device, no pen drive. Nothing was pushed (the repo has no
remote). Verified on the laptop: build, images, unit tests, and a QEMU `virt`
boot of a kernel built from the same source, patches, fragment and
initramfs, all the way through Debian's second stage to a running systemd.

## Metadata

| | |
|---|---|
| Date | 2026-12-01 |
| Session | ≈ 17:45 IST (first command) – 18:45 IST; this record started 17:58 IST |
| Prompt | CC-debian-capable-kernel |
| Model / effort | Opus 5.5 (claude-opus-5-5) / high |
| Workspace | <repo>, branch `master`, no remote |
| Start commit | `fb7878f` (Add experiment record for the test-3 build) |
| **Revert point** | **`fb7878f`**: `git reset --hard fb7878f` undoes this session (removes `out/test4/`, patches 0002/0003, the QEMU tools, this record; also the test-5 log commit `ee80067`, which would become an untracked file again only if kept aside first). `build/kernel-obj` then holds a test-4 build; rebuild test 3 with `tools/make-initramfs.sh && tools/build-kernel.sh` (the test-2/test-3 *images* are in git and were never changed). |
| End commit | the commit that adds this record (HEAD); last content commit before it `4dfa035` |
| Inputs (read only) | `data/serial-test5-test3kernel-uart2.log`; Debian debs in `build/rootfs/tree/var/cache/apt/archives` (libc6 2.41-12+deb13u5, systemd 257.13-1~deb13u1); `build/rootfs/rootfs.img` (sha256 314f58f7…, copied for QEMU, original untouched); kernel 6.18.66 sources; kernel.org `releases.json`; mainline `drivers/usb/dwc2/hcd.c`, `drivers/net/ethernet/arc/emac_main.c` (git.kernel.org) |
| Downloaded (into git-ignored `build/`) | `qemu-system-arm_1:8.2.2+ds-0ubuntu1.18_amd64.deb` (apt-get download, sha256 06184a21…f60a, unpacked to `build/hosttools/qemu`, not installed); Debian trixie armhf nftables 1.1.3-1 + 9 libraries (rootless apt, InRelease checked against the image's Debian archive keyring; hashes printed by `tools/fetch-nft-debs.sh`) |

## Commits (oldest first)

| hash | subject |
|---|---|
| ee80067 | Add serial capture of real-box test 5 (test-3 kernel on uart2) |
| b4868da | Kernel config for test 4: 32-bit time syscalls, systemd options, nftables |
| aa8a6ad | Kernel patch: dwc2 cancels its delayed works before destroying the workqueue |
| 004ec53 | Kernel patch: arc_emac restarts a stalled EMAC safely and reports rarely |
| cfb96c7 | DT: probe the USB PHYs after the ACT8846 (phy-supply on the host PHY) |
| 4deccec | initramfs: test-4 init (USB host rebind fallback, pen drive only, one-shot second stage) |
| 1bb3a5a | QEMU virt smoke test of the test-4 kernel config and initramfs |
| 6703088 | QEMU smoke: strip terminal escapes (also split ones), accept an installed disk |
| 4dd97eb | Build test-4 plan-B images (6.18.66-kiui-test4) into out/test4 |
| 4dfa035 | Docs for test 4: flashing and rollback, checklist, kernel options |
| (HEAD) | Add experiment record for the test-4 build |

## Hypothesis (from the prompt)

> "The missing 32-bit time syscalls (`# CONFIG_COMPAT_32BIT_TIME is not set`) break
> Debian armhf userland" (the cause of `The futex facility returned an
> unexpected error code. Aborted` in `dpkg-deb` during `debootstrap --second-stage`).

**CONFIRMED**, first from the sources, then by running it:

1. `arch/arm/tools/syscall.tbl`: ARM syscall **240 `futex` → `sys_futex_time32`**;
   422 `futex_time64` → `sys_futex`.
2. `kernel/futex/syscalls.c`: `sys_futex_time32` is defined only
   `#ifdef CONFIG_COMPAT_32BIT_TIME`; `kernel/sys_ni.c` has
   `COND_SYSCALL(futex_time32)`, so without the option nr 240 returns **ENOSYS**.
3. `arch/Kconfig`: `COMPAT_32BIT_TIME` has `default !64BIT || COMPAT` (= y on
   ARM32); our build starts from `allnoconfig`, which answers every prompt "n".
4. Debian `libc6_2.41-12+deb13u5_armhf.deb` `libc.so.6` disassembled (project
   objdump): the syscall number goes to `ip` and `__libc_do_syscall` moves it to
   r7. **Syscall 240 is loaded at 73 sites in 29 functions**, among them
   `__lll_lock_wait_private`, `__lll_lock_wake_private`, `pthread_mutex_*`,
   `pthread_rwlock_*` (the untimed wait/wake paths); 422 only at 2 sites. glibc
   aborts with exactly that message (`futex_fatal_error`) when futex returns an
   errno it does not expect, such as ENOSYS.
5. **QEMU, same config with the option on**: the second stage passed
   "Installing core packages" (where test 3 died at once), finished all 349
   `I:` steps (`I: Base system installed successfully.`), and later `dpkg -i`
   of 10 packages worked under systemd. No "futex facility" line anywhere.

## Goals: result

| # | goal | result |
|---|---|---|
| 1 | Debian 13 + systemd capable kernel | **DONE** (config; QEMU: second stage, systemd `running`, 0 failed units). On the box: untested. |
| 2 | nftables firewall | **DONE** (config; QEMU: Debian's nft 1.1.3 loads a default-deny inet ruleset with ct/counter/log/limit/reject). The image has no `nftables` package: `apt install nftables`. |
| 3 | USB-A host port at boot | **PARTLY**: probe-order DT fix (untested on the box), automatic rebind fallback in init (the sequence proven on the box), dwc2 unbind use-after-free fixed (patch 0002). Root cause of the debounce failure not proven. |
| 4 | EMAC "restarting stalled EMAC" | **PARTLY**: three defects in the restart path fixed or mitigated (patch 0003, no `ignore_loglevel`); the underlying RX stall (ring overflow) is not fixed and not reproduced; no flood log in the repo. |
| 5 | init: rootfs, second stage once, switch_root, rescue shells, interruptible | **DONE** (QEMU: noroot, stay and both Debian runs). On the box: untested. |
| 6 | newest 6.18.x | **DONE**: kernel.org lists 6.18.66 (2026-11-30) as the newest 6.18 LTS, so no bump; release `6.18.66-kiui-test4`. |

## Goal 1: systemd / debootstrap options (final values)

Full table in `docs/kernel-config.md` (test-4 section); checked against the
resolved config by `tests/test_test4.py` (`WANT`, 80 symbols). Summary of the
systemd 257 README list (source: the README in Debian's own systemd package,
byte-identical to upstream v257.13):

- already on in test 3: `DEVTMPFS`, `CGROUPS`, `INOTIFY_USER`, `SIGNALFD`,
  `TIMERFD`, `EPOLL`, `EVENTFD`, `UNIX`, `SYSFS`, `PROC_FS`, `FHANDLE`,
  `NET_NS`, `IPV6`, `AUTOFS_FS`, `TMPFS_XATTR`, `TMPFS_POSIX_ACL`,
  `EXT4_FS_POSIX_ACL`, `SECCOMP`, `SECCOMP_FILTER`, `CGROUP_PIDS`,
  `FW_LOADER_USER_HELPER=n`, `AUDIT=n`, `UEVENT_HELPER=n`;
- turned on now: `COMPAT_32BIT_TIME`, `USER_NS`, `BLK_DEV_BSG`,
  `EXT4_FS_SECURITY`, `NET_SCHED`, `NET_SCH_FQ_CODEL`, `CGROUP_SCHED`,
  `FAIR_GROUP_SCHED`, `CFS_BANDWIDTH`, `MEMCG`, `PSI`, `BPF_SYSCALL`,
  `BPF_JIT`, `CGROUP_BPF`, `KEYS`;
- deliberately off / n/a: `RT_GROUP_SCHED` (README recommends off), `AUDIT`,
  `SECURITY` (no LSM package in the image), `BPF_LSM`/`DEBUG_INFO_BTF`
  (RestrictFileSystems= only; large), DMI/`DMIID`/`EFIVAR_FS` (no DMI/UEFI
  on ARM32), dm-verity/IMA; gone from the kernel: `SYSFS_DEPRECATED`,
  `RANDOM_TRUST_CPU` (6.2; ARM32 has no CPU RNG anyway), `NFT_COUNTER`;
  `KCMP` not needed after 6.10 (README);
- crypto for ssh: none needed (OpenSSH uses OpenSSL in userspace; the only
  `AF_ALG` string in systemd 257 is its address-family table).

## Final `.config` diff, test 3 → test 4 (59 symbols, from the two resolved configs)

Asked for in `kernel/rk3188-kiui.config` (21):

| symbol | test 3 | test 4 | reason |
|---|---|---|---|
| `CMDLINE` | `… ignore_loglevel panic=0` | `… panic=0` | no synchronous console flood (EMAC feedback loop) |
| `LOCALVERSION` | `-kiui-test3` | `-kiui-test4` | build name |
| `COMPAT_32BIT_TIME` | n | y | **the dpkg-deb futex abort** (hypothesis, confirmed) |
| `USER_NS` | n | y | systemd PrivateUsers= |
| `BLK_DEV_BSG` | n | y | systemd README (disk serials, /dev/disk/by-id) |
| `EXT4_FS_SECURITY` | n | y | security.* xattrs (file capabilities) |
| `NET_SCHED`, `NET_SCH_FQ_CODEL` | n, – | y, y | systemd's default qdisc |
| `CGROUP_SCHED`, `FAIR_GROUP_SCHED`, `CFS_BANDWIDTH` | n, –, – | y | cgroup v2 cpu controller, CPUQuota= |
| `MEMCG` | n | y | cgroup v2 memory controller |
| `PSI` | n | y | memory-pressure events, systemd-oomd |
| `BPF_SYSCALL`, `BPF_JIT`, `CGROUP_BPF` | n, n, – | y | cgroup v2 device control, IPAddressDeny= |
| `KEYS` | n | y | KeyringMode=, pam_keyinit |
| `NETFILTER`, `NETFILTER_ADVANCED` | n, – | y | nftables |
| `NF_CONNTRACK` | – | y | `ct state` |
| `NF_TABLES`, `NF_TABLES_INET`, `NF_TABLES_IPV4`, `NF_TABLES_IPV6` | – | y | nftables, inet family |
| `NFT_CT`, `NFT_LOG`, `NF_LOG_SYSLOG`, `NFT_LIMIT`, `NFT_REJECT` | – | y | the expressions of a default-deny ruleset |

Explicitly kept off: `RT_GROUP_SCHED`, `AUDIT`, `NETFILTER_INGRESS`,
`NETFILTER_EGRESS`, `NF_CONNTRACK_PROCFS`, `NETFILTER_XTABLES`.

Selected automatically by the above (38): `ASSOCIATIVE_ARRAY` (KEYS);
`BINARY_PRINTF`, `NEED_TASKS_RCU`, `TASKS_RCU_GENERIC`, `TASKS_TRACE_RCU`,
`NET_SOCK_MSG`, `NET_XGRESS`, `NET_INGRESS`, `NET_EGRESS`, `PAGE_POOL`
(BPF_SYSCALL); `IO_URING_ZCRX` (default y with PAGE_POOL); `EXECMEM`
(BPF_JIT); `SOCK_CGROUP_DATA` (CGROUP_BPF); `NETFILTER_BPF_LINK`
(BPF_SYSCALL + NETFILTER); `BLK_DEV_BSG_COMMON` (BLK_DEV_BSG);
`GROUP_SCHED_WEIGHT`, `GROUP_SCHED_BANDWIDTH` (FAIR_GROUP_SCHED,
CFS_BANDWIDTH); `MEMCG_NMI_SAFETY_REQUIRES_ATOMIC`, `PAGE_COUNTER`,
`SLAB_OBJ_EXT` (MEMCG); `NET_SCH_FIFO` (NET_SCHED); `NETFILTER_NETLINK`,
`NET_CRC32C` (NF_TABLES); `NF_DEFRAG_IPV4`, `NF_DEFRAG_IPV6`
(NF_CONNTRACK); `NFT_REJECT_INET`, `NFT_REJECT_IPV4`, `NFT_REJECT_IPV6`,
`NF_REJECT_IPV4`, `NF_REJECT_IPV6` (NFT_REJECT).

## Goal 3: USB-A host port — analysis (from `data/serial-test5-*`, sources)

Facts from the test-3 boot (uart2 log):

| t (s) | event |
|---|---|
| 1.10–1.25 | dwc2 101c0000 probes, root hub `usb1` registered, 1 port |
| 1.276 | ACT8846 driver probes (i2c driver links after drivers/usb) |
| 1.296 | `vcc_io: Bringing 3000000uV into 3300000-3300000uV` |
| 1.325 | `vcc_ldo6: Bringing 3300000uV into 1800000-1800000uV` |
| 4.640 | `usb usb1-port1: connect-debounce failed` |
| 130.96 | `diag usb`: root hub runtime-suspended; GRF_SOC_STATUS0 host line state = 1 (J: a device IS attached); HPRT0 not shown (the `head -60` cut it) |
| 152.6 | manual unbind / 2 s / bind → hub 0.6 s later, Wi-Fi, pen drive `sda` at +3.3 s |

Reading of the hub and dwc2 code (6.18.66):
* `hub_port_connect_change()` → `hub_port_debounce_be_stable()` needs 100 ms
  of stable connect status within 2 s; on failure it prints the message once,
  treats the port as empty and **never looks again unless a new
  connect-change event arrives**. The line was stable (J) afterwards, so no
  event came: the port stayed dead until the rebind.
* In 6.18 `_dwc2_hcd_suspend()` skips power saving when HPRT0 shows no
  connection, so root-hub autosuspend is not what kills the port (unlike test
  2's partial power-down, fixed in test 3).
* What made the connect status unstable for 2+ s at boot is **not proven**.
  The one known disturbance is the PMIC changing two rails 50–80 ms after the
  root port came up. The vendor kernel set the PMIC up before USB.

Changes (test 4):
1. **DT probe order** (`&usbphy1 { phy-supply = <&vcca_33>; }`): the phy core
   defers the usbphy device until the regulator exists, and deferred probes are
   retried only after the ACT8846 driver finished, i.e. after every rail is
   set. Which rail really feeds the PHY's analog part is ASSUMED; the rail is
   always-on, so only the order changes. Effect on the debounce: UNTESTED.
   DTB check: the only source difference after cpp is that one line; in the
   DTB, `phy-supply` resolves to REG8 `vcca_33` (all phandles renumber).
2. **Init fallback**: if nothing has enumerated on the host port by uptime
   8 s, unbind/bind `101c0000.usb` (2 s apart, the proven sequence), wait 8 s,
   at most twice; then the rootfs search (30 s).
3. **Patch 0002** (dwc2): the unbind on the box showed `workqueue: cannot
   queue dwc2_hcd_start_func on wq dwc2` from a timer *during the new probe*,
   i.e. `start_work`'s timer fired after `destroy_workqueue()` and after devres
   freed the old `hsotg`: a use-after-free. `dwc2_hcd_free()` now cancels
   `start_work` and `reset_work` (guarded for the early-error paths where they
   are not initialised). Upstream mainline (git.kernel.org, 2026-12-01) has
   the same bug. The `_regulator_put` WARN (vbus enable count) is left: the
   regulator is always-on, so it is only noise.

Not done: a root cause of the debounce failure on the hardware (needs a
dwc2 debug log or HPRT0 samples during the first 5 s; `diag usb` only runs
later).

## Goal 4: EMAC "restarting stalled EMAC" — analysis

**No log of the flood is in the repo** (the test-5 capture ends before any
load test; Ethernet there: link 100/Full, DHCP, ping 0.9–2.7 ms). Evidence is
the user's report (floods of the message, throughput down to ~1.8 KiB/s) plus
the driver source (`emac_main.c` is identical to mainline).

What the driver does: `arc_emac_rx_stall_check()` restarts the whole MAC
when a NAPI poll found 0 packets, `R_MISS` counted missed frames since the
last work, and the next RX BD is still owned by the EMAC. That is the
upstream workaround (2017, written on RK3188) for an EMAC that stops
receiving after an RX-ring overflow and only counts misses. So each restart
means the 128-entry RX ring overflowed at least once (≥ 15.7 ms of 100 Mbit/s
line rate not drained).

Defects found in the restart path (code reading, VERIFIED FROM SOURCE):
1. The stall check (and the restart) ran **after** `napi_complete_done()` and
   after RX/TX interrupts were re-enabled, i.e. outside NAPI ownership.
2. `arc_emac_restart()` resets `txbd_curr`/`txbd_dirty` and frees the TX
   skbs **without the TX lock**: `arc_emac_tx()` on another CPU (e.g. a
   window update sent from process context while a large receive runs) can
   write a BD or `txbd_curr` at the same time. The result is a leaked or
   double-freed skb or a TX ring that is permanently "full". The driver has
   no `ndo_tx_timeout`, so nothing would recover from that.
3. The message is printed with `net_ratelimit()` (up to 10 lines per 5 s)
   **from the softirq**. With `ignore_loglevel` on the command line (tests
   1–3) every line goes synchronously to the 115200-baud console: ~80
   characters ≈ 7 ms with interrupts off on that CPU, while at line rate ~57
   frames arrive per 7 ms. Ten lines ≈ 70 ms, far more than the ring holds. So
   each restart message causes the next overflow → next "stall" → next
   message: **a feedback loop**, which fits "floods" and the collapse.

What test 4 changes (mitigation, not a proven root-cause fix):
* patch 0003: stall check before `napi_complete_done()` (restart while NAPI is
  owned and interrupts masked; the poll re-enables RX/TX); TX lock around the
  TX-ring reset; at most one report line per 10 s, with counts (restarts in
  the period / total, accumulated misses, RX BDs that were CPU-owned, TX BDs
  in flight): evidence for the next test;
* `ignore_loglevel` removed from the command line; init sets the console
  level to `4 4 1 7` right before switch_root, so warnings no longer go to the
  serial console under Debian (they stay in dmesg/journal).

Not changed, with reasons: the RX ring size (128, the hardware field is 8
bits; 255 would halve the overflow risk but is untested on this IP), NAPI
weight, the clocking (link, DHCP and ping work at 100/Full: the RMII clock and
duplex are right; `adjust_link` sets ENFL for full duplex), the PHY. Still
open: whether the CPU (the loader leaves it at ~600 MHz, BogoMIPS 1196.85,
no cpufreq) can drain 100 Mbit/s RX for long; whether the stall also happens
without console output. QEMU cannot test any of this (no ARC EMAC model).
**Next box test**: `iperf3 -s` on the box, `iperf3 -c <box> -R -t 60` and
`-t 60` from the laptop, then `dmesg | grep stalled` and
`ip -s link show eth0` (rx_missed / rx_dropped / rx_over).

## Goal 5: init (initramfs/init)

Order: diagnostics → USB gadget → (ENTER on ttyGS0 = stay, background reader)
→ eth0 DHCP → USB host fallback → `LABEL=rootfs` on `/dev/sda`, `/dev/sda1`
(30 s, ENTER = stay) → mount ext4 **ro** → if `/sbin/init` (tested *inside*
the target with `chroot … test -x`) is missing: 5 s ENTER window, remount rw,
bind `/proc /sys /dev` (+ devpts, tmpfs `/run`), `debootstrap
--second-stage` (stdin `/dev/null`, `DEBIAN_FRONTEND=noninteractive`), then
`rk3188-firstboot`, all output `tee`'d to `/root/second-stage.log`; failure →
`/root/second-stage.FAILED`, no automatic retry → remount ro → 3 s ENTER
window → kill the ttyGS0 reader, flush eth0, printk `4 4 1 7`, `mount --move`
dev/proc/sys/run, `switch_root`. Any failure → busybox shells on the
console and on ttyGS0. Writes: only the rootfs on `/dev/sda`(1) (tested:
the only `remount,rw` and the only redirects into the target).

## Builds and exact numbers

| item | value |
|---|---|
| kernel release | `6.18.66-kiui-test4` (patches 0001, 0002, 0003) |
| box kernel build | 364 s (18:04–18:10), 0 compiler warnings, 0 dtc warnings |
| zImage | 5,027,984 B, sha256 `f53872a835d1e4bb9294dd19fcb42e891e02f585a20ac9d327dd8b5a7124f2c4` (test 3: 4,445,792 B) |
| uncompressed Image | 9,026,472 B; `_end` = 0xc08dd5e0 → phys 0x608dd5e0 (loader ramdisk at 0x62000000) |
| DTB (each variant) | 24,339 B (test 3: 24,307) |
| initramfs cpio | 1,843,200 B, 423 entries (18 dirs, 6 files, 397 busybox links, 2 device nodes); `/init` 17,937 B, identical to `initramfs/init`; `sh`/`dash`/`bash -n` OK |
| plan-B payload | 5,052,323 B in a 16,777,216 B image = the `boot` partition (11.7 MiB free) |
| **`test4/plan-b/boot-planB-uart2.img`** | sha256 **`0903a95abf4821f394100d9f8579523657c8309f34a3d57033f705f740f54957`**, Rockchip id **`fbd483de009a77bf7943a17dfa67a1e320ba794f`**, verify-android OK |
| `…-uart0.img` | `2ac5636d0aff679f49cb40b401d8eb82b7e29598460c5eeacc54b637cdc0437c`, id `e438e713…497b` |
| `…-uart1.img` | `04d7406e4e93f659193dec50c8630df07ece4b15ea6c9f5f28aad1ed1855cd4b`, id `dae7b507…5a46` |
| `…-uart3.img` | `8a549d80c6fae61ea1575bf29e68369277162a298d60fa44ef2f59888d6946c6`, id `af871d91…ac85` |
| older images | `out/ORIGINAL-kernel.img`, `out/plan-b/*`, `out/test3/plan-b/*` sha256 identical before/after; ORIGINAL mtimes unchanged (12:06:08 / 12:06:09) |
| QEMU kernel | `6.18.66-kiui-test4-qemu`, 381 s, fragment + 9-line overlay, no mismatch |

## QEMU smoke test (qemu-system-arm 8.2.2 `-M virt -cpu cortex-a15 -smp 4 -m 2048`)

| scenario | result | what it showed |
|---|---|---|
| noroot (no disk) | **PASS**, 35 s | init to the shell; cgroup2 controllers `cpu memory pids`; `/proc/pressure/memory`; conntrack sysctls (`nf_conntrack_max` 65536); `/dev/console` shell + `/bin/sh`, switch_root, busybox, diag, mii |
| stay | **PASS**, 4 s | ENTER during the rootfs wait → `stopped on request`, `/run/stay` set, no rootfs search |
| debian, first boot (copy of `rootfs.img` + nft debs) | second stage **OK**, systemd up; harness FAIL (see bug 6) | `/sbin/init is missing` → `debootstrap --second-stage` 349 steps, `I: Base system installed successfully.`, `[firstboot] done`, `first boot finished OK`, switch_root, systemd autologin root; 970 s; no futex/panic/Oops |
| debian, second boot (same disk) | **PASS**, 121 s | straight to switch_root (no second stage); Debian 13.8; `is-system-running` = **running**; **0 failed units**; cgroup2 cpu/memory/pids; `/` rw; `dpkg -i` 10 nft debs = 0; `nft -f` default-deny ruleset OK, `nft list ruleset` shows policy drop, ct established/related + invalid, limit, log prefix, reject tcp reset / icmpx, counters; loopback ping under the ruleset; clean poweroff |

Console logs (git-ignored): `build/qemu/console-{noroot,stay,debian-firstboot,debian-secondboot,fsck-probe}.log`.

Journal warnings of the passing boot, all explained: Spectre v2 IBE (QEMU
firmware), `fsck failed with exit status 8` (bug 7), `/etc/default/locale`
missing (pam_env; no locales package), ttyGS0/ttyS2 device timeouts (no such
hardware in QEMU).

## Running log

### Done
- [x] Hypothesis checked: CONFIRMED (source + Debian libc disassembly + QEMU run).
- [x] Kernel version: 6.18.66 is the newest 6.18 LTS (kernel.org, 2026-12-01); `-kiui-test4`.
- [x] Test-5 serial log committed (`ee80067`).
- [x] Config (systemd checklist, time32, nftables), patches 0002/0003, DT phy-supply.
- [x] New init; static initramfs check; 70 laptop tests pass (`bash tests/run-all.sh`: ALL CHECKS PASSED).
- [x] Box kernel + 4 DTBs + 4 plan-B images in `out/test4`; verify-android OK ×4.
- [x] QEMU: noroot, stay, Debian first boot (second stage + firstboot + systemd) and second boot (systemd running, nftables) — see above.
- [x] Docs: flash-and-rollback (test-4 section first), first-boot-checklist, kernel-config, live-poke-table U4, pen-drive-setup, README.
- [x] Scratch files outside the repo removed (findmnt checked first: plain directory on `/`).

### To do
- [ ] Harsh (box): read back `boot` (must be test 3, `87775a54…3723`), flash `out/test4/plan-b/boot-planB-uart2.img` (`0903a95a…4957`), read back, boot with the serial log → `data/serial-test6-*.log`. Note whether the host port comes up **without** the rebind (= the DT probe-order fix worked).
- [ ] Harsh (box): let the first boot finish the second stage (20–60 min); keep `/root/second-stage.log`.
- [ ] Harsh (box): `apt install nftables iperf3`; iperf3 both directions; send the 10-s EMAC report lines and `ip -s link show eth0`.
- [ ] Next session: boot-time fsck of the root fs (bug 7); EMAC root cause from the new counters; if the debounce still fails, sample HPRT0 during the first 5 s.

### Bugs (in the order found)
1. dcg guard false positive on `$OD -d` (read as `git branch -D`), as in the
   test-3 session; ran objdump by its literal path.
2. My config dry-run loop was blocked by the guard (write targets not
   provable); redone as a plain `make` plus a read-only Python comparison.
3. I wrote an unnecessary `rm -rf` of a not-yet-existing scratch directory;
   the guard blocked it; redone without any deletion.
4. **test 3 kernel: `COMPAT_32BIT_TIME` off** → Debian armhf unusable (the
   hypothesis). Fixed.
5. **dwc2 unbind use-after-free** (`start_work` timer after
   `destroy_workqueue`), seen on the box, still in mainline. Fixed (patch 0002).
6. My QEMU harness: bash's bracketed-paste escape (sometimes split across two
   reads) in front of the marker lines → every command after the autologin
   timed out in the first Debian run; my first `ls /run/stay` check failed on
   busybox colour codes. Both fixed (`6703088`); the second Debian run passed.
7. **OPEN**: under this initramfs, `systemd-fsck-root` gets `fsck.ext4:
   Device or resource busy while trying to open /dev/sda` (exit 8, "Ignoring
   error") at every boot while `/` is still read-only. Later, in the running
   system, `e2fsck -n /dev/sda` correctly sees it mounted and reports it clean.
   Effect: the root fs gets no boot-time fsck (journal replay still happens).
   Cause not found (not the clock: journal times were right). Candidate fixes
   for a next session: fsck in the initramfs before mounting (needs e2fsck
   in the initramfs), or find why e2fsprogs 1.47.2 opens it exclusively here.
8. EMAC restart path defects (see goal 4): mitigated by patch 0003, not
   verified on the box.

## Decisions made without asking

1. No kernel bump: 6.18.66 is the newest 6.18 release on kernel.org.
2. `ignore_loglevel` dropped from the forced command line (console flood ↔
   EMAC stalls); the initramfs keeps level 8 for its own run.
3. `phy-supply = <&vcca_33>` on the host PHY purely for probe order; rail ASSUMED.
4. Init: SD card dropped from the rootfs candidates (the prompt: never write
   anything but the pen drive's rootfs); second-stage failure → marker file
   and no automatic retry, to avoid a 20–60 min failing loop on every boot.
5. QEMU smoke test with a *derived* kernel (same source, patches, fragment,
   initramfs + 9-line virt overlay), since QEMU has no RK3188 machine; the
   box image itself cannot be booted in QEMU (no RK3188 UART/clock/SMP model).
6. `qemu-system-arm` and Debian's nftables debs downloaded into `build/` the
   way the repo already gets bison/flex (signed apt indexes, no install).
7. No trailers in commits, single author (your rule overrides the app's
   default attribution line).

## Final checks

| check | result |
|---|---|
| `bash tests/run-all.sh` | ALL CHECKS PASSED (70 python tests incl. 18 new, shell syntax, out/ checksums); shellcheck not installed |
| `tools/rkimg.py verify-android out/test4/plan-b/boot-planB-uart2.img` | `OK … rockchip id fbd483de009a77bf7943a17dfa67a1e320ba794f, kernel 5052323, ramdisk 50, file 16777216` |
| image size | 16,777,216 B = the 16 MiB `boot` partition (0x8000 sectors) |
| backups `<vendor-backup-root>` | 0 files newer than 17:40 (untouched) |
| git | 11 commits since `fb7878f`, single author/committer `Harsh Patel <69468393+harshp2008@users.noreply.github.com>`, `git interpret-trailers --parse` empty for every commit, no remote, nothing pushed |
| box / adb / serial / rkflashtool / sudo / pen drive | not used |
