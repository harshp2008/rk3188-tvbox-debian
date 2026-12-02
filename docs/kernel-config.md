# Kernel configuration and device tree choices (test 1, updated for test 2)

Built and checked on the laptop only.

* Kernel: **Linux 6.18.66** (kernel.org "longterm", released 2026-11-30, the
  newest LTS on 2026-12-01; 6.12.120 was the older LTS option).
* Config: `kernel/rk3188-kiui.config` applied on top of `allnoconfig`
  (`KCONFIG_ALLCONFIG`), so only what is listed (plus what it selects) is on.
  `tools/build-kernel.sh` fails if any listed symbol did not end up as asked.
  The resolved result is `kernel/config-6.18.66-kiui-test2` (test 1: `-kiui-test1`).
* Test 2 adds ONE local patch, `kernel/patches/0001-phy-rockchip-usb-release-soft-control-on-power-on.patch`
  (applied by `tools/build-kernel.sh`; see the test-2 section below).

## How the kernel gets started

| step | choice | why |
|---|---|---|
| payload | `zImage` + appended DTB inside a KRNL container | the loader copies the KRNL payload to 0x60408000 and jumps there; a zImage is position independent (decompresses to 0x60008000) |
| `ARM_APPENDED_DTB=y` | DTB glued to the zImage | the 2013 loader knows nothing about device trees |
| `ARM_ATAG_DTB_COMPAT` **off** | the loader's ATAGs are ignored completely | **deviation from the prompt**, on purpose: with it on, the loader's ATAGs would be merged into our DTB: its Android cmdline (we force our own anyway), an `ATAG_INITRD2` if the loader passes one (then the Android ramdisk at 0x62000000 would be unpacked *over* our initramfs and Android's `/init` would run), and an `ATAG_MEM` whose content we have never seen (could shrink or break the memory map). Without it, the DTB is used exactly as built and checked here. RAM (2 GiB @ 0x60000000) is KNOWN from `/proc/iomem`. |
| `CMDLINE` + `CMDLINE_FORCE` | `earlycon clk_ignore_unused pd_ignore_unused regulator_ignore_unused ignore_loglevel panic=0` | vendor cmdline (ttyFIQ0, mtdparts, initrd=) can never apply; `earlycon` with no argument uses the DTB's `stdout-path`, so one kernel serves all four UART variants; the three `*_ignore_unused` keep every clock, power domain and regulator the loader left on (nothing is switched off at late boot); `panic=0` keeps a panic message on screen instead of rebooting |
| console | none on the cmdline: taken from `stdout-path = "serialN:115200n8"` | per-variant DTB |
| no `DEBUG_LL` | the decompressor prints nothing | DEBUG_LL hard-codes one UART; writing to a UART whose clock the loader gated can hang the bus, which would make the other three variants fail for the wrong reason. Next step if all four are silent. |
| `KERNEL_GZIP` | gzip | fastest, most-tested decompressor; the image fits easily |
| initramfs | embedded (`INITRAMFS_SOURCE` = gen_init_cpio list, gzip) | the `boot` partition is not used; no root needed to build device nodes |

## What is on

Platform: `ARCH_MULTI_V7`, `ARCH_ROCKCHIP`, `SMP` (4 CPUs), `HIGHMEM` (2 GiB
with the 3G/1G split), VFP/NEON, Cortex-A9 and PL310 errata (as multi_v7).
SoC: RK3188 clocks, pinctrl, GPIO, `PM` (runtime only; **no** power-domain
driver, because only the disabled VOP/GPU/VPU use domains), syscon, SRAM, PL330 DMA. Serial: 8250 + DesignWare + OF + earlycon. I2C RK3X,
regulators fixed + ACT8846 (`REGULATOR_ACT8865` driver, needs `POWER_SUPPLY`). MMC dw_mmc Rockchip.
USB dwc2 host + Rockchip USB PHY + SCSI disk + usb-storage. Network: INET,
PACKET (DHCP), UNIX, ARC EMAC Rockchip, phylib + SMSC/Realtek/IC+/Davicom/
Micrel PHY drivers (the vendor used "Generic PHY", which is always there).
Filesystems: ext4, vfat (+ cp437, iso8859-1, utf8), devtmpfs, tmpfs, proc,
sysfs; MBR + GPT partitions. Debug: printk timestamps, kallsyms, magic sysrq.
Built-in only (`MODULES` off), `CC_OPTIMIZE_FOR_SIZE`, no debug info.

## What is deliberately off

`CPU_FREQ`, `CPU_IDLE`, `THERMAL`, `SUSPEND` (no DVFS: voltages and clocks
stay as loader + pinned DT values); watchdog driver (the vendor kernel starts
the watchdog itself; the loader does not appear to); display/DRM, GPU, audio,
Wi-Fi, Bluetooth, RTC, IPv6, modules, power-domain driver. `VT` stays on
(only switchable with `EXPERT`; with no framebuffer it is a dummy console), eMMC is compiled in (dw_mmc) but
its DT node stays disabled.

## Device tree (`kernel/dts/`)

`rk3188-kiui-box.dtsi` (common) + four 20-line files that only choose the
console UART. Every board fact carries its KNOWN/GUESSED label in the source
and in docs/hardware-from-log.md. Highlights:

* memory 0x60000000 + 0x80000000 (KNOWN);
* ACT8846 on i2c1 @0x5a (GUESSED); all 12 regulators pinned min = max = the
  vendor boot values, always-on; `vdd_arm` and `vdd_log` 1.000 V; no
  `system-power-controller`; DVS pins untouched; OPP tables deleted from the
  CPU nodes and no `cpu-supply`;
* EMAC: RMII, PHY at MDIO 0, polled, `phy-supply` = LDO5 3.3 V (GUESSED),
  MAC `02:00:00:00:00:de` (KNOWN), 50 MHz reference from the external
  `ext_rmii` clock (KNOWN), reset GPIO not described (UNKNOWN);
* SD: dw_mmc 4-bit, `broken-cd` (card detect UNKNOWN → polling), power
  switch GPIO3_A1 active-low (GUESSED);
* USB: host controller (internal 4-port hub) with VBUS GPIO0_A3 (GUESSED),
  OTG controller forced to host mode without driving its VBUS;
* left disabled: eMMC, SDIO, GPU, VOP/LCDC, HDMI, audio, watchdog, other
  I2C buses, the three non-console UARTs.

## Alternatives kept in reserve (not built)

* `ARM_ATAG_DTB_COMPAT=y` variant, if the appended-DTB-only path fails for a
  reason the log points at.
* Regulators without voltage constraints (kernel never writes a voltage) if
  the PMIC turns out to be wired differently.
* A `DEBUG_LL` + `DEBUG_UNCOMPRESS` build for the UART once it is known.

## Test 2 additions (2026-12-01)

| what | options / DT | why |
|---|---|---|
| USB gadget on the OTG port | `USB_DWC2_DUAL_ROLE` (instead of `_HOST`), `USB_GADGET`, `USB_CONFIGFS` + `_ECM`, `_NCM`, `_ACM`; DT `usb_otg` `dr_mode = "peripheral"` | network (`usb0`, 192.168.7.2) and a second console (`ttyGS0`) over the micro-USB cable, independent of Ethernet |
| USB host port | `vbus-supply = <&vcc_host>`; `usbphy0/1` get `resets = SRST_USBPHY0/1`; local PHY patch clears `UOC_CONx_2.SOFT_CON_SEL` and pulses the PHY reset in `power_on` | test 1: `connect-debounce failed`; the vendor driver releases soft control and resets the PHY at init (`docs/hardware-from-log.md`) |
| USB storage | `USB_UAS` added (usb-storage, SCSI disk, ext4 were already on) | root on a pen drive |
| Ethernet | DT only: `mdio { reset-gpios = GPIO3_D2 active-low; reset-delay-us = 20000; reset-post-delay-us = 150000; }`, pin group `emac_xfer_clkin` (GPIO3_C5 function 3) | test 1: `cannot register MDIO bus`; values from the vendor binary |
| OTG VBUS | DT `vcc_otg` fixed regulator on GPIO3_D5, never enabled | keeps the vendor's OTG VBUS switch off (driven low) |
| systemd (Debian 13) | `CGROUPS`, `CGROUP_PIDS`, `NAMESPACES` + `UTS/IPC/PID/NET_NS`, `INOTIFY_USER`, `AUTOFS_FS`, `TMPFS_POSIX_ACL`, `TMPFS_XATTR`, `EXT4_FS_POSIX_ACL`, `SECCOMP`, `POSIX_MQUEUE`, `FHANDLE`, `EPOLL`, `SIGNALFD`, `TIMERFD`, `EVENTFD`, `UNIX98_PTYS` | test 1 lacked cgroups, inotify and autofs, without which systemd does not start |
| network | `IPV6`, `IP_MULTICAST` | Debian's sshd and systemd-networkd expect IPv6; multicast for samba later |


## Test 3 additions (2026-12-01, evening)

| what | options / DT | why |
|---|---|---|
| `/dev/mem` | `DEVMEM=y`, `STRICT_DEVMEM=y`, `IO_STRICT_DEVMEM` off | test 2 had `DEVMEM` off (allnoconfig), so busybox `devmem` could not open `/dev/mem`. STRICT keeps RAM out of reach; MMIO (GRF, CRU, EMAC, dwc2) is readable/writable even though drivers claim it |
| debugfs | `DEBUG_FS=y`, `DEBUG_FS_ALLOW_ALL=y` | `/sys/kernel/debug/gpio`, `clk/clk_summary`, `regulator/regulator_summary`, `pinctrl/*/pinmux-pins`, `usb/devices`, dwc2 `101c0000.usb/{state,params,hw_params,regdump}`; init mounts it |
| USB host controller | DT `usb_host` compatible `"rockchip,rk3188-usb", "rockchip,rk3066-usb", "snps,dwc2"` | `rk3xxx.dtsi` has only `snps,dwc2` → generic dwc2 params → partial power-down → `Suspend wasn't generated` and a dead port after autosuspend. `rockchip,rk3066-usb` selects `dwc2_set_rk_params` (power_down NONE), as for the OTG controller |
| debug kit | `/bin/mii` (C, static, `tools/build-debugkit.sh`), `/bin/diag` (read-only shell script) | live register work without reflashing: `docs/live-poke-table.md` |
| localversion | `-kiui-test3`; final config `kernel/config-6.18.66-kiui-test3` (`config-…-test2` kept) | console shows which build runs |

## Test 4 additions (2026-12-01, night): Debian-capable kernel

Release `6.18.66-kiui-test4` (kernel.org still lists 6.18.66, 2026-11-30, as
the newest 6.18 LTS). Final config `kernel/config-6.18.66-kiui-test4`.
Record: `docs/experiments/2026-12-01_1758_debian-capable-kernel.md`.

**Why Debian failed on test 3:** `COMPAT_32BIT_TIME` was off (allnoconfig).
ARM syscall 240 (`futex`) is `sys_futex_time32`, compiled only with that
option; Debian 13's armhf glibc 2.41 uses nr 240 for every untimed lock
wait/wake (73 call sites in `libc.so.6`), got ENOSYS and aborted ("The futex
facility returned an unexpected error code").

### systemd 257 README "Kernel Config Options" — final values

| option (README) | test 3 | test 4 | note |
|---|---|---|---|
| `DEVTMPFS` | y | y | |
| `CGROUPS` | y | y | controllers below |
| `INOTIFY_USER`, `SIGNALFD`, `TIMERFD`, `EPOLL` | y | y | `EVENTFD` y too |
| `UNIX`, `SYSFS`, `PROC_FS`, `FHANDLE` | y | y | |
| `SYSFS_DEPRECATED=n` | — | — | symbol removed from the kernel; satisfied |
| `UEVENT_HELPER_PATH=""` | — | — | `UEVENT_HELPER` off, so no path; satisfied |
| `FW_LOADER_USER_HELPER=n` | n | n | |
| `DMIID` | — | — | no DMI on 32-bit ARM (needs EFI); n/a |
| `BLK_DEV_BSG` | n | **y** | disk serials for `/dev/disk/by-id` |
| `NET_NS` | y | y | PrivateNetwork= |
| `USER_NS` | n | **y** | PrivateUsers= |
| `IPV6`, `AUTOFS_FS`, `TMPFS_XATTR`, `TMPFS_POSIX_ACL`, `EXT4_FS_POSIX_ACL` | y | y | |
| `SECCOMP`, `SECCOMP_FILTER` | y | y | |
| `KCMP` | — | — | README: not needed after 6.10 (hidden behind EXPERT) |
| `NET_SCHED`, `NET_SCH_FQ_CODEL` | n | **y** | systemd sets `default_qdisc=fq_codel` |
| `CGROUP_SCHED`, `FAIR_GROUP_SCHED` | n | **y** | cgroup v2 `cpu` controller (CPUWeight=) |
| `CFS_BANDWIDTH` | — | **y** | CPUQuota= |
| `BPF`, `BPF_SYSCALL`, `BPF_JIT`, `HAVE_EBPF_JIT`, `CGROUP_BPF` | y, n, n, y, — | **all y** | cgroup v2 device control (DeviceAllow=, PrivateDevices=) and IPAddressDeny= are BPF programs |
| `EFIVAR_FS` | — | — | no UEFI; n/a (`EFI_PARTITION` y) |
| `DM_VERITY_*`, `IMA_*`, `INTEGRITY_*` | — | — | no signed Verity images; off |
| `DMI`, `DMI_SYSFS` | — | — | n/a on ARM32 |
| `BPF_LSM`, `DEBUG_INFO_BTF`, `LSM=bpf` | — | — | RestrictFileSystems= only; needs BTF/debug info (large); off |
| `RT_GROUP_SCHED=n` | — | n | as the README recommends |
| `PSI`, `MEMCG` | n, n | **y, y** | cgroup v2 `memory` controller; memory-pressure events, systemd-oomd |
| `AUDIT=n` | n | n | |
| `CGROUP_PIDS` (prompt) | y | y | cgroup v2 `pids` controller |

Also from the prompt's list: `EXT4_FS_SECURITY` n → **y** (security.*
xattrs, e.g. file capabilities that dpkg postinsts set with setcap);
`KEYS` n → **y** (per-service session keyrings, `KeyringMode=`);
`COMPAT_32BIT_TIME` n → **y**. `SECURITY` stays off (no AppArmor/SELinux
package in the image; systemd does not need an LSM). `RANDOM_TRUST_CPU` no
longer exists (removed in 6.2; trust is the `random.trust_cpu=` boot
parameter, and ARM32 has no CPU RNG). The kernel's jitter entropy unblocks
`getrandom()` within about a second of the first caller. No kernel crypto is
needed for ssh: OpenSSH uses OpenSSL in userspace, OpenSSL's `afalg` engine is
optional and not loaded, and the only `AF_ALG` string in systemd 257 is its
address-family name table.

### nftables (NAS firewall)

`NETFILTER`, `NETFILTER_ADVANCED`, `NF_CONNTRACK`, `NF_TABLES`,
`NF_TABLES_INET` (+ `_IPV4`, `_IPV6`), `NFT_CT`, `NFT_LOG` + `NF_LOG_SYSLOG`
(nft `log` needs a logger backend), `NFT_LIMIT`, `NFT_REJECT` (+ `_INET`,
`_IPV4`, `_IPV6`), all built in. There is no `NFT_COUNTER` symbol any more:
counters are part of nf_tables core. Kept off: NAT, conntrack helpers,
`NETFILTER_XTABLES` (iptables), bridge/arp/netdev tables,
`NETFILTER_INGRESS`/`EGRESS`, `NF_CONNTRACK_PROCFS`. Example ruleset:
`tools/fetch-nft-debs.sh` writes it (default deny, inet). The Debian image
has no `nftables` package yet: `apt install nftables` on the box.

### Other test-4 changes

| what | change | why |
|---|---|---|
| command line | `ignore_loglevel` removed | with it every message is printed synchronously at 115200 baud (~7 ms per line, interrupts off), often from the network softirq; the initramfs still sets console level 8 for itself and 4 before switch_root |
| patch 0002 | dwc2: cancel `start_work`/`reset_work` before `destroy_workqueue` | use-after-free seen on the box during `unbind` (`workqueue: cannot queue dwc2_hcd_start_func on wq dwc2`); upstream mainline still has it |
| patch 0003 | arc_emac: stall check while NAPI is owned, TX lock around the restart's TX-ring reset, restart report at most every 10 s with counts | see the record, goal 4 |
| DT | `&usbphy1 { phy-supply = <&vcca_33>; }` | both USB controllers probe after the ACT8846 has set its rails (test 3: the host port came up before the PMIC changed vcc_io/vcc_ldo6) |
| size | see `out/test4/SIZES.txt` | |

## Test 5 additions (2026-12-01, late night): fixes from the test-4 box run

Source of the evidence: `data/serial-test6-test4kernel-uart2.log` (three
boots of test 4). Resolved config: `kernel/config-6.18.66-kiui-test5`. The
only config changes against test 4 are the name and dynamic debug; the fixes
are three new local patches (applied after 0001–0003 by
`tools/build-kernel.sh`) and the initramfs.

| item | change | evidence / reason |
|---|---|---|
| `LOCALVERSION` | `-kiui-test5` | build name |
| `DYNAMIC_DEBUG` (+ `DYNAMIC_DEBUG_CORE`) | on | dwc2 reports transaction errors, babble and halts only with `dev_dbg()`; with this they can be turned on on the box at runtime (`/sys/kernel/debug/dynamic_debug/control`). Nothing extra is printed unless asked. |
| patch 0004 `usb-dwc2-rk3188-host-fifo-layout-from-vendor` | rockchip dwc2 params: host RX FIFO 525 → **512**; host FIFO sizes checked against the **total** FIFO depth (GHWCFG3) instead of each register's reset value; one info line with the final layout and the hardware values | every test-4 probe printed `dwc2_check_params: Invalid parameter host_rx_fifo_size=525`, so dwc2 ran the RX FIFO at the GRXFSIZ reset value. The vendor kernel (`dwc_otg_core_host_init`, disassembled from the box's `kernel.img`) programs GRXFSIZ = 0x200, GNPTXFSIZ = 0x80 @ 0x200, HPTXFSIZ = 0x100 @ 0x280 (896 words) and uses the same AHB burst (INCR16) as mainline. **Candidate** for bug 1 (large-transfer resets); not proven. |
| patch 0005 `phy-rockchip-usb-release-reset-on-failed-probe` | the PHY's `of_reset_control_get()` is released on a failed probe (devm action) | test 4's `phy-supply` makes the PHY probe defer once; the leaked exclusive reset made the retry fail (`WARNING … drivers/reset/core.c:799` ×2 per boot) and both USB PHYs ran **without** the reset that patch 0001 does in `power_on`. Regression of test 4, fixed. |
| patch 0006 `net-arc-emac-tx-watchdog-link-reset-ethtool-stats` | `ndo_tx_timeout` (restart from a work item, NAPI and BHs off); repeat the TX poll demand while BDs are still owned by the EMAC; `open()` forgets the last link/speed/duplex so the first link-up reprograms ENFL; no `SPEED_UNKNOWN` to the GRF; `ethtool -S` counters (`stall_restarts`, `tx_timeout_restarts`, `tx_repolls`, `tx_in_flight`) | the driver set `watchdog_timeo` but had no `ndo_tx_timeout`, so a TX ring that stopped completing stayed stuck (ssh: Send-Q 1041 for 120 s, `Timeout before authentication`); `speed 4294967295 not supported` on every link-down. Recovery + evidence, **not** a proven root cause of the ssh stall. |

Kept from test 4: `phy-supply` on the host PHY (its side effect is fixed by
0005; the probe-order idea itself did not cure the boot debounce failure:
dwc2 probed at 2.9 s after the PMIC and still failed at 6.3 s).

## Test 6 additions (2026-12-02): follow-up to the test-5 box run

Source of the evidence: `data/serial-test7-test5kernel-uart2.log` and the
user's report of the test-5 run; the vendor kernel (`data/images/kernel.img`,
disassembled again). Resolved config: `kernel/config-6.18.66-kiui-test6`.
Config changes against test 5: the name, `KUSER_HELPERS`, `POWER_RESET` +
`SYSCON_REBOOT_MODE` (+ `REBOOT_MODE`, selected). Five new local patches
(0007–0011, applied after 0001–0006). DT: the PMU reboot-mode modes.

| item | change | evidence / reason |
|---|---|---|
| `LOCALVERSION` | `-kiui-test6` | build name |
| `KUSER_HELPERS` | **on** (Kconfig default, Debian's own kernels) | allnoconfig had it off; on the box something read `0xffff0ffc` (`__kuser_helper_version`) and got SIGSEGV (`CONFIG_KUSER_HELPERS disabled at 0xffff0ffc`) around the unattended-upgrades failure. Known readers of that address include Go's 64-bit atomics on linux/arm (from memory, not checked here). That it is the unattended-upgrades cause: NOT proven (the process name is in the box's dmesg). Checked in QEMU with `initramfs/kuser-check`. |
| `POWER_RESET`, `SYSCON_REBOOT_MODE` | on | `reboot loader`: the vendor kernel's `rk30_arch_reset` writes `0x5242c301` to PMU + 0x40 for "loader"/"bootloader"; rk3xxx.dtsi already describes that register as a `syscon-reboot-mode` node, but its driver was not built. Whether the 2013 loader reads it: NOT proven. |
| DT `&pmu { reboot-mode }` | `mode-bootloader` = BOOT_BL_DOWNLOAD (0x5242c301, as the vendor); `mode-recovery` removed (it would boot Android's recovery from the internal flash) | vendor binary; mainline maps "bootloader" to fastboot (0x...09), not known to this loader |
| patch 0007 `usb-dwc2-host-fifo-reset-default-runtime-layout` | rockchip host FIFO sizes 0 = **hardware reset values** (292/256/256 on the box); the sum must leave one word per host channel (EPInfo); `dwc2.rk_host_fifo=rx,np,p` (sysfs, read at the next probe) picks another layout; a second info line prints GHWCFG3, GDFIFOCFG, GRXFSIZ, GNPTXFSIZ, HPTXFSIZ | test 5: `host FIFOs 512+128+256 exceed 824 words, using reset values` — the vendor layout never fitted. The vendor's `dwc_otg_core_host_init` writes its constants **unchecked** (disassembly: `mov r1,#512; str r1,[r3,#0x24]` …), i.e. 72 words past the end of the 824-word FIFO. Test 5 ran the reset layout with 0 I/O errors (cap on). Default unchanged against test 5; the knob is for the cap-less test. |
| patch 0008 `phy-rockchip-usb-silent-probe-deferral` | `dev_err_probe()` for `failed to create PHY` | the line at 0.31 s is the deliberate deferral from `phy-supply` (test 4); the retry succeeds (USB up at ~4 s). Harmless; now silent (reason in `devices_deferred`). |
| patch 0009 `net-arc-emac-tx-status-counters-length-stats-tx-bounce` | `ethtool -S`: every TX BD status bit (also CRLS and the retry field, which upstream ignores), completed TX/RX frames by length, TX buffer alignment / 1 KiB crossings, live EMAC registers; private flag `tx-bounce` (copy each TX frame to a fresh 64-byte-aligned buffer); dynamic-debug lines for frames ≥ 1000 B | the box's ~1100-byte TCP segments never arrive while small frames do, and test 4 showed TX errors 0: the counters show what the MAC reported per size; `tx-bounce` separates a DMA/buffer fault from a wire fault at run time |
| patch 0010 `net-emac-rockchip-vendor-grf-io-con3-and-glue-stats` | RK3188: GRF_IO_CON3 (GRF + 0x100) bits 3:0 set at probe, as the vendor (`rk30_vmac_register_set`: `|= 0x000f000f`); private flag `vendor-io-con3` switches it at run time; `ethtool -S` shows GRF_SOC_CON1, GRF_IO_CON3 (now and at probe), the MAC clock rate and whether its parent is `ext_rmii`, hclk | the one register difference between vendor and mainline MAC setup; bit meaning ASSUMED (pad/IO setting); A/B on the box decides |
| patch 0011 `clk-rk3188-vendor-restart-sequence` | restart: clear GRF_SOC_CON0 bit 12 (boot-ROM remap), APLL/CPLL/GPLL slow mode (`CRU_MODE_CON = 0x33030000`), then **GLB_SRST_SND** (0xeca8); one `rk3188 restart:` line with the registers; `clk_rk3188.restart_mode` (sysfs) selects 0 mainline / 1 vendor (default) / 2 PLLs slow + FST / 3 remap clear + PLLs slow + FST | tests 4 and 5: after `reboot`, the loader prints `RK310B` in a loop. Vendor `rk30_arch_reset` (disassembled) does exactly the sequence above; mainline RK3288 also puts its PLLs in slow mode before reset. Which part matters: NOT known; the mode knob lets one box session find out. |

## Test 7 additions (2026-12-02): Ethernet TX FIFO underflow

Evidence: box test 6 (user report): ~6 % of TX frames > 1280 B end with UFLO,
frames <= 1280 B never; `tx-bounce` changed nothing. Vendor kernel
(`data/images/kernel.img`) disassembled: `rk30_map_io` programs the CPU AXI
bus QoS. Resolved config: `kernel/config-6.18.66-kiui-test7`. Config change
against test 6: **only the name**. Two new local patches (0012, 0013, after
0001–0011). Record: `docs/experiments/2026-12-02_1158_eth-tx-underflow-test7.md`.

| item | change | evidence / reason |
|---|---|---|
| `LOCALVERSION` | `-kiui-test7` | build name |
| patch 0012 `net-arc-emac-uflo-resend-sram-tx-length-stats-pollrate` | one post function for xmit and re-send; private flags `tx-retry` (re-post a UFLO-only frame, max 3 times, under the TX lock) and `tx-sram` (copy TX frames into 16 SRAM slots, at most 15 in flight); counters `tx_uflo_*`, `tx_retry_ok`, `tx_sram_*`, `tx_err_len_min/max`, `tx_ok_len_max`; `arc_emac.pollrate` (0 = hclk MHz) | `tx-retry` hides the loss if the cause stays; `tx-sram` takes DDR out of the TX DMA path (if UFLO disappears, DDR/NoC latency is the cause). EMAC access to SRAM is NOT proven. |
| patch 0013 `net-emac-rockchip-vendor-cpu-axi-qos` | at probe: QoS priority PERI = 0xa, DMAC/CPU0/CPU1R/CPU1W = 0, memory scheduler +0x14 = 0x3f (vendor values); private flag `vendor-qos` (default on; off = values read at probe); params `emac_rockchip.qos_peri`, `qos_cpu`, `msch_readlatency` (-1 = leave); live QoS registers in `ethtool -S` | vendor `rk30_map_io` writes exactly these at 0x10128000 + 0x1000/0x2000/0x2080/0x2100/0x4000 (+0x8) and +0x14; mainline never sets a QoS priority. GPU/LCDC QoS deliberately not touched (power domains). That QoS causes UFLO: NOT proven. |
| DT | `syscon@10128000` (size 0x5000, ends at rk3xxx.dtsi's `qos_gpu`), SRAM partition `emac-tx-sram@1000` (0x6000, `pool`), `&emac { kiui,cpu-axi-bus; kiui,tx-sram; }` | used only by the two patches; no effect without them |

## Test 8 additions (2026-12-02): RTL8201F RMII TX sampling offset

Evidence: box test 7, live (`docs/experiments/2026-12-02_1555_eth-rmii-tx-timing.md`):
with the PHY's eFuse default TX offset 0xf ~9-11 % of the box's large frames
reach the wire with a bad FCS (PHY loopback 70 %); 0x4-0x7 give ~0.01 %.
Resolved config: `kernel/config-6.18.66-kiui-test8`. Config change against
test 7: **only the name**. One new local patch (0014).

| item | change | evidence / reason |
|---|---|---|
| `LOCALVERSION` | `-kiui-test8` | build name |
| patch 0014 `net-phy-realtek-rtl8201f-rmii-tx-offset-from-dt` | RTL8201F `config_init`: page 7 reg 16 (RMSR) bits 11:8 from DT `kiui,rmii-tx-offset`, bits 7:4 from `kiui,rmii-rx-offset` (0-15; absent = PHY untouched); one `RMSR old -> new` line | datasheet Rev 1.4 table 26/53 (2 ns steps); a PHY soft reset restores the eFuse 0xf, so it belongs in config_init (runs at every phylib PHY init) |
| DT `ethernet-phy@0` | `kiui,rmii-tx-offset = <5>;` | middle of the good window 0x4-0x7 measured on the box (0x3 partial, 0x8 dead) |

