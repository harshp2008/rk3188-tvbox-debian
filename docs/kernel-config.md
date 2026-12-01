# Kernel configuration and device tree choices (test 1)

Built and checked on the laptop only.

* Kernel: **Linux 6.18.66** (kernel.org "longterm", released 2026-11-30, the
  newest LTS on 2026-12-01; 6.12.120 was the older LTS option).
* Config: `kernel/rk3188-kiui.config` applied on top of `allnoconfig`
  (`KCONFIG_ALLCONFIG`), so only what is listed (plus what it selects) is on.
  `tools/build-kernel.sh` fails if any listed symbol did not end up as asked.
  The resolved result is `kernel/config-6.18.66-kiui-test1`.
* No kernel patches were needed (`kernel/patches/` is empty).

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
