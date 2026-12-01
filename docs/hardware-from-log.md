# Hardware facts from the vendor kernel (KIUI-3188, RK3188-T)

Sources: `data/serial-boot-2.log` (serial capture of a full boot) and
`data/box-dumps/*` (read-only ADB dumps taken 2026-12-01, box running
Android 4.2.2 / Linux 3.0.36+; every command is listed in
`data/box-dumps/ADB-COMMANDS.txt`). `serial-boot-1.log` is mostly garbage
(wrong speed at the start of the capture) and only shows Android runtime
lines.

Labels: **KNOWN** = shown directly by the evidence. **GUESSED** = inferred,
with the reasoning. **UNKNOWN** = no usable evidence.

## Boot loader

| item | value | evidence |
|---|---|---|
| DDR init blob | "RK310B DDR Version 1.04 20130517", DDR3 222 MHz, 32-bit bus, 2 CS, 2048 MB | serial log |
| Loader | "Boot ver: 2013-11-21#1.28", `SecureBootEn = 0 0`, "unsigned!" | serial log |
| Loader probes SD | `SdmmcInit=0 20` (controller 0 = SD slot, result 20 = no card / error) and `SdmmcInit=2 0` (controller 2 = eMMC, OK) | serial log |
| Firmware offset | `FwPartOffset=2000 , 400` → partitions start at eMMC sector 0x2000 | serial log |
| Kernel entry | `Starting kernel...@0x60408000` | serial log |
| ATAGs address | 0x60088000 (from boot.img `tags_addr`) | boot.img header |
| Machine | ATAGS machine "RK30board" | vendor kernel |
| Command line given by loader | `console=ttyFIQ0 androidboot.console=ttyFIQ0 init=/init initrd=0x62000000,0x00130000 mtdparts=rk29xxnand:… bootver=2013-11-21#1.28 firmware_ver=4.1.1` | /proc/cmdline |

## Memory — KNOWN

`/proc/iomem`: System RAM `60000000-8cffffff` and `96800000-dfffffff`
(the hole `8d000000-967fffff` = vendor carve-outs: camera 8 MB, fb 24 MB, ion 120 MB).
So RAM is **2 GiB at 0x60000000–0xdfffffff**. The DT uses `reg = <0x60000000 0x80000000>`.

## CPU — KNOWN

Quad Cortex-A9 `413fc090` (r3p0), L2 PL310 `CACHE_ID 0x4100c0c8`, 512 KB, AUX_CTRL 0x76050001.
Vendor cpufreq table 312–1416 MHz, governor interactive. The vendor clock tree
shows `cpu_div 297 MHz` from the general PLL (891 MHz) for the CPU bus.

## Storage — KNOWN (contradicts the prompt)

eMMC, not raw NAND: `No.1 FLASH INFO:ff ff ff ff ff`, `gBootMedia = 2`,
`EmmcBus_khz = 37125`, `SDM_Init OK`, `SdmmcInit UserCapSize: 0xe70800`
(= 7.2 GiB), 26,126 `emmc` interrupts (irq 57) and 0 `nandc` interrupts (irq 59).
The eMMC controller is the RK3188 "emmc" dw_mmc at 0x1021c000 (mainline node
`emmc`). **Kept disabled in our DT on purpose.**

## UARTs and the CN1 header

| UART | base | vendor use | evidence |
|---|---|---|---|
| uart0 | 0x10124000 | `ttyS0` (rk_serial.0, irq 66, Bluetooth HCI UART at 48 MHz frac clock) | log line `rk_serial.0: ttyS0 at MMIO 0x10124000` |
| uart1 | 0x10126000 | not registered by any driver | absent from log and iomem |
| uart2 | 0x20064000 | **not registered as ttyS; its clock is in use** | `/proc/clocks`: `uart2 24 MHz usecount = 1` and `pclk_uart2 on … usecount = 1` while uart0/uart1/uart3 have usecount 0 |
| uart3 | 0x20068000 | `ttyS3` (rk_serial.3, irq 69) | log line `rk_serial.3: ttyS3 at MMIO 0x20068000` |

The console is `ttyFIQ0` (FIQ debugger, `<hit enter to activate fiq debugger>`,
irq 112 "debug-signal"). The FIQ debugger drives its UART directly, so it never
appears as a `rk_serial` device. uart0 and uart3 are taken by `rk_serial`, so
the FIQ UART must be uart1 or uart2. The only UART whose clock is held is
**uart2**. The RK3188 SDK default `CONFIG_RK_DEBUG_UART` is 2, and the RK3188
boot ROM/loader also prints on uart2 (the same wire shows the loader output).

**CN1 = uart2: GUESSED, high confidence** (strong indirect evidence, but no
log line names 0x20064000 directly). All four DT variants are still built;
uart2 is marked as the likely one.

## PMIC ACT8846

KNOWN values (vendor boot-time `act8846_set_init` and runtime
`/sys/class/regulator`). Mainline names REG1..REG12 = DCDC1..4, LDO1..8.

| vendor | mainline | boot value | runtime value (Android, DVFS active) | guessed role |
|---|---|---|---|---|
| DCDC1 (act_dcdc1) | REG1 | 1.20 V | 1.20 V on | vcc_ddr |
| DCDC2 (vdd_core) | REG2 | 1.00 V | 1.25 V on | vdd_log (core logic, DVFS) |
| DCDC3 (vdd_cpu) | REG3 | 1.00 V | 0.90 V on (CPU at 312 MHz) | vdd_arm (DVFS) |
| DCDC4 | REG4 | 3.30 V | 3.30 V on | vcc_io |
| LDO1 | REG5 | 1.00 V | 1.00 V on | vdd_10 |
| LDO2 | REG6 | 1.20 V | 1.20 V on | (Radxa: vdd_hdmi 2.5 V — **differs**) |
| LDO3 | REG7 | 1.80 V | 1.80 V on | vcc18 |
| LDO4 | REG8 | 3.30 V | 3.30 V on | vcca_33 |
| LDO5 | REG9 | 3.30 V | 3.30 V on, 1 user | vcc_rmii (PHY power), see Ethernet |
| LDO6 | REG10 | 1.80 V | 1.80 V on | (Radxa: vccio_wl 3.3 V — **differs**) |
| LDO7 | REG11 | 1.80 V | 1.80 V on | vcc18_io |
| LDO8 | REG12 | 2.80 V | 2.80 V on | vcc28 |
| LDO9 | (none) | — | 1.20 V **disabled**, 0 users | vendor artefact; left out of the DT |

* I2C bus: **GUESSED i2c1, address 0x5a.** The RK3188 SDK board file and the
  Radxa Rock (an RK3188 reference-design clone that also uses the ACT8846) both
  put it there; on the box i2c1 is busy (8,072 interrupts, consistent with DVFS
  voltage writes) and also carries the (absent) HYM8563 RTC at 0x51, the same
  as Radxa. If the guess is wrong, the regulator driver simply fails to probe
  and **no voltage is changed** (safe failure).
* DVS / VSEL pins: UNKNOWN. Not described, so the kernel does not touch them.
* The RTC HYM8563 at i2c1 0x51 **does not answer** (`No ack … 0x51`,
  `hctosys: invalid date/time`): not populated. Left out.

## Ethernet

| item | value | label |
|---|---|---|
| MAC | Rockchip "rk29 vmac" = ARC EMAC at 0x10204000, irq 51 (GIC SPI 19) | KNOWN |
| Mode | RMII, 100 Mbit max | KNOWN (vmac is RMII-only) |
| Reference clock | **external 50 MHz into RMII_CLKIN** | KNOWN: `hzb test rmii clk get form clkin` and `/proc/clocks`: `rmii_clkin → mac_ref → mii_tx` |
| PHY | "Generic PHY" at MDIO address 0, irq -1 (polled) | KNOWN |
| PHY power | **GUESSED ACT8846 LDO5 (REG9, 3.3 V)**: the vendor driver prints "power on phy" when eth0 opens; LDO5 is on with exactly one user; on the Radxa Rock the PHY supply `vcc_rmii` is the same REG9; the RK3188 SDK vmac board code takes the PHY power from a PMIC LDO. A separate PHY power/reset GPIO cannot be excluded: UNKNOWN. |
| PHY reset GPIO | UNKNOWN — left out |
| PHY interrupt | not used by the vendor (irq -1) — left out (polling) |
| MAC address | `02:00:00:00:00:de` read by the vendor driver from the IDB (flash ID block) | KNOWN; put in the DT as `local-mac-address` |
| Link at capture time | `PHY: 0:00 - Link is Down` (no cable) | KNOWN |

## SD card slot

| item | value | label |
|---|---|---|
| Controller | `rk29_sdmmc.0` at 0x10214000 irq 55 = mainline `mmc0` | KNOWN |
| Card detect | UNKNOWN pin. DT uses `broken-cd` (polling) so it works whatever the wiring | — |
| Card power | GUESSED GPIO3_A1 active low (RK3188 reference "sdmmc0_pwr_en" pin, as on Radxa Rock) | GUESSED |
| Write protect | not used (`disable-wp`) | — |
| SDIO controller | `rk29_sdmmc.1` at 0x10218000 (Wi-Fi/BT slot, empty here; Wi-Fi is USB) | left disabled |

## USB

| port | vendor | label |
|---|---|---|
| usb20_otg (dwc2 at 0x10180000, irq 48) | host mode, root hub 1 port, nothing attached | KNOWN |
| usb20_host (dwc2 at 0x101c0000, irq 49) | 1 port → internal hub 1a40:0101 (4 ports) → Realtek 0bda:0179 Wi-Fi on port 1 | KNOWN |
| Host VBUS switch | GUESSED GPIO0_A3 active high (RK3188 SDK / Radxa Rock `host_vbus_drv`) | GUESSED |
| OTG VBUS switch | GUESSED GPIO2_D7 (Radxa) — **not used**: the OTG port may be cabled to the PC for maskrom flashing, so we do not drive 5 V out of it | — |

## Other devices seen (not used in the test)

ADC keys (`rk29-keypad`, saradc), IR receiver (`rkxx-remotectl`, GPIO irq),
HDMI transmitter IT66121 (+ RK1000 TV encoder/codec on i2c4 0x60), LCDC0/1,
Mali-400 MP4, VPU, RGA/IPP, I2S/SPDIF, cameras (probe failed, not fitted),
Bluetooth rfkill, watchdog (`rk29-wdt` started by the vendor kernel at 2.5 s;
**not** by the loader as far as the log shows).

## Summary of the unknowns that matter for the first boot

1. **Which kernel the loader boots** (kernel partition vs the kernel inside boot.img) — UNKNOWN, biggest risk. See docs/formats.md.
2. **Console UART** — GUESSED uart2 (high confidence) → four DT variants.
3. **ACT8846 bus/address** — GUESSED i2c1/0x5a; failure is harmless.
4. **PHY power** — GUESSED LDO5; PHY reset GPIO UNKNOWN.
5. **SD power and card detect** — GUESSED power pin; CD worked around with polling.
6. **USB host VBUS** — GUESSED GPIO0_A3.
