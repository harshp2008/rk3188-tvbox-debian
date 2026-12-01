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
