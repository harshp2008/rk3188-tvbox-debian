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
| PHY power | **ACT8846 LDO5 (REG9, 3.3 V)**: the vendor `rk30_rmii_power_control()` calls `regulator_get(NULL, "act_ldo5")` (string and code in the boot.img kernel, see below). No separate power GPIO in that function. | **VERIFIED FROM VENDOR** (binary) |
| PHY reset GPIO | **GPIO3_D2, active low, 20 ms pulse**: the same function does `gpio_set_value(282, 0); msleep(20); gpio_set_value(282, 1)`; vendor GPIO 282 = bank 3 (base 256) pin 26 = D2; the pin is muxed as GPIO (iomux code 0x3d20). (On the Radxa Rock GPIO3_D2 is the PHY *interrupt*; here it is the reset.) | **VERIFIED FROM VENDOR** (binary) |
| RMII clock pin | **GPIO3_C5 in function 3 = RMII_CLKIN** (vendor iomux 0x3c53; 0x3c52 = clock OUT). The vendor picks 0x3c53 when a flag is set; the code that sets the flag is immediately followed by the `hzb test rmii clk get form clkin` message, which is in the vendor dmesg. Mainline `emac_xfer` uses function 2 (clock out): wrong for this board. | **VERIFIED FROM VENDOR** (binary + log) |
| Other RMII pins | C0–C4, C6, C7 function 2; MDIO D0/D1 function 2 (same as mainline `emac_xfer` / `emac_mdio`) | **VERIFIED FROM VENDOR** |
| Wait after reset release before MDIO | vendor has none explicitly (the scan happens ~1 s later in its flow); we use 150 ms | ASSUMED |
| PHY interrupt | not used by the vendor (irq -1) — left out (polling) | VERIFIED FROM VENDOR (log) |
| PHY model | `Generic PHY` (no specific driver matched in the vendor kernel); ID unknown until our kernel reads it | UNKNOWN |
| MAC address | `02:00:00:00:00:de` read by the vendor driver from the IDB (flash ID block) | KNOWN; put in the DT as `local-mac-address` |
| Link at capture time | `PHY: 0:00 - Link is Down` (no cable) | KNOWN |

**Test 1 on the box (2026-12-01, `data/serial-test3b-planB-fixed-uart2.log`):**
`ARC EMAC detected with id: 0x7fd02`, MAC set, then `error -5: cannot
register MDIO bus` after ~1.6 s of MDIO timeouts: the PHY did not answer.
Our test-1 tree never released the PHY reset (GPIO3_D2) and drove GPIO3_C5
as a clock output against the PHY's 50 MHz output. Both fixed in test 2
(`mdio { reset-gpios … }`, `emac_xfer_clkin`).

### How the vendor values were obtained (laptop only, read-only)

`tools/rkimg.py unpack-android` on the backup `_bk/boot.img` gives the
vendor kernel as an uncompressed ARM image (load address 0xc0408000 virtual,
= physical 0x60408000). Strings (`act_ldo5`, `power on phy`,
`hzb test rmii clk get form clkin`) were located, the literal-pool words
that point at them found, and the surrounding code disassembled with the
project's `arm-none-linux-gnueabihf-objdump` (`-b binary -marm
--adjust-vma=0xc0408000`). Every `bl` to `gpio_request` /
`gpio_direction_output` / `gpio_set_value` with a constant pin number was
listed; vendor GPIO numbers are `160 + 32 * bank + pin` (`gpiochips.txt`:
gpio0 base 160 … gpio3 base 256). Key addresses: `rk30_rmii_power_control`
0xc049a2c4, `rk30_rmii_io_init` 0xc0498da4, clkin flag 0xc0ba601d (set at
0xc040debc), USB host platform data 0xc0b78e04, OTG platform data
0xc0b78e38, host/OTG VBUS functions 0xc072b42c–0xc072b494.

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
| usb20_otg (dwc2 at 0x10180000, irq 48) = the **micro-USB OTG** port | host mode at boot, root hub 1 port, nothing attached | KNOWN |
| usb20_host (dwc2 at 0x101c0000, irq 49) = the **host** port | 1 port → internal hub 1a40:0101 (4 ports) → Realtek 0bda:0179 Wi-Fi on port 1; the USB-A socket(s) are other ports of that hub | controller/hub/Wi-Fi KNOWN; socket wiring ASSUMED (only one host controller exists) |
| Host VBUS switch | **GPIO0_A3, active high**: host platform data `hw_init` = `gpio_request(163); gpio_direction_output(163, 1)`, `power_enable(1)` = `gpio_set_value(163, 1)`; 163 = gpio0 pin 3 | **VERIFIED FROM VENDOR** (binary) |
| OTG VBUS switch | **GPIO3_D5, active high**, driven LOW at init (`gpio_request(285); gpio_direction_output(285, 0)`; `power_enable(n)` = `gpio_set_value(285, n)`); 285 = gpio3 pin 29. NOT the Radxa GPIO2_D7. Our DT keeps it low (port is cabled to the laptop). | **VERIFIED FROM VENDOR** (binary) |
| Host PHY handling | host platform data has `phy_suspend` on GRF 0x124/0x128 (UOC1_CON2/CON3: suspend = SOFT_CON_SEL 1 + CON3 0x2a, resume = SOFT_CON_SEL 0), `soft_reset` = CRU_SOFTRST_CON4 bits 8/9/10 (USBOTG1, USBPHY1, OTGC1); OTG the same on 0x114/0x118 and bits 5/6/7 | **VERIFIED FROM VENDOR** (binary) |
| PHY clocks | `otgphy0`/`otgphy1` 24 MHz on (vendor `/proc/clocks`) = mainline SCLK_OTGPHY0/1, enabled by the mainline PHY driver | VERIFIED FROM VENDOR (dump) |

**Test 1 on the box:** both dwc2 controllers probe, `usb-storage` registers,
but nothing enumerates: `usb usb2-port1: connect-debounce failed`, `dwc2
101c0000.usb: Suspend wasn't generated`. The VBUS GPIO was already right
(`vcc_host 5000000 enabled`), so the likely cause is the host PHY: mainline
never clears UOC1_CON2.SOFT_CON_SEL, which the vendor clears on every PHY
resume. If the loader left the PHY in software-controlled suspend, the
pulldowns/line state are wrong and the connect status flaps. That cause is
**ASSUMED**; the fix (kernel/patches/0001-*) is harmless if it is not the cause.

## Other devices seen (not used in the test)

ADC keys (`rk29-keypad`, saradc), IR receiver (`rkxx-remotectl`, GPIO irq),
HDMI transmitter IT66121 (+ RK1000 TV encoder/codec on i2c4 0x60), LCDC0/1,
Mali-400 MP4, VPU, RGA/IPP, I2S/SPDIF, cameras (probe failed, not fitted),
Bluetooth rfkill, watchdog (`rk29-wdt` started by the vendor kernel at 2.5 s;
**not** by the loader as far as the log shows).

## Status after test 1 on the box (2026-12-01)

VERIFIED ON THE BOX: the loader boots `boot` (Rockchip SHA1 id), console =
uart2 (CN1), 2 GiB RAM, ACT8846 on i2c1 @ 0x5a (all twelve regulators listed
at the pinned values), SD controller probes, both dwc2 controllers probe, the
EMAC probes. NOT WORKING: Ethernet PHY (MDIO), USB host enumeration. Test 2
addresses both with the vendor-verified values above.

## Summary of the unknowns that mattered for the first boot (historical, test 1)

1. **Which kernel the loader boots** (kernel partition vs the kernel inside boot.img) — UNKNOWN, biggest risk. See docs/formats.md.
2. **Console UART** — GUESSED uart2 (high confidence) → four DT variants.
3. **ACT8846 bus/address** — GUESSED i2c1/0x5a; failure is harmless.
4. **PHY power** — GUESSED LDO5; PHY reset GPIO UNKNOWN.
5. **SD power and card detect** — GUESSED power pin; CD worked around with polling.
6. **USB host VBUS** — GUESSED GPIO0_A3.

## Test 3 laptop work (2026-12-01, evening): more from the vendor binary

Symbol names now come from the vendor kernel's own kallsyms table (39,241
symbols; decoder in the experiment record), so the functions below are
identified by name, not guessed from strings.

| item | vendor value | label |
|---|---|---|
| EMAC GRF | `rk30_vmac_register_set`: GRF_SOC_CON1 (0xa4) = `0x00030002` (same as mainline), **and GRF_IO_CON3 (0x100) \|= `0x000f000f`** (mainline never does; meaning ASSUMED: MAC pad drive/IO) | VERIFIED FROM VENDOR BINARY |
| EMAC speed | `rk29_vmac_speed_switch`: SOC_CON1 bit 1 = 1 for 100M, 0 for 10M (mask bit 17) | VERIFIED FROM VENDOR BINARY |
| EMAC bring-up order | `vmac_open`: clk_set_rate(rmii clock, 50 MHz), enable clocks, `rmii_power_control(1)` (pins, LDO5, reset pulse 20 ms), **msleep(1000)**, MAC init, MDIO bus register, `phy_connect`, `phy_start` | VERIFIED FROM VENDOR BINARY |
| PHY register writes | none outside phylib: the only callers of `mdiobus_write` are genphy/phylib functions; the PHY ran as "Generic PHY" | VERIFIED FROM VENDOR BINARY |
| mainline difference | the 6.18 RTL8201F driver writes page 7 reg 0x13 = 0 (`rtl8201_config_intr`, from `phy_init_hw`); vendor never touches page 7 | VERIFIED FROM SOURCE + BINARY |
| vendor link | the vendor logs never show a link (`PHY: 0:00 - Link is Down` only) | KNOWN (no evidence Ethernet ever worked on this box) |
| MAC clock | `_rk30_clock_data_init`: GPLL (891 MHz) cannot give 50 MHz → flag set, mac_ref parent = rmii_clkin, message "hzb test rmii clk get form clkin" | VERIFIED FROM VENDOR BINARY |
| DDR clock | vendor DDR runs from GPLL (`ddr_gpll_path`, /proc/clocks) → never touch GPLL live | KNOWN |
| GRF iomux address | `iomux_set(0xBPpf)` writes GRF + 0x38 + 4·(P + 4·B) (P = 0xA..0xD); GPIO3_C = GRF+0x98, GPIO3_D = +0x9c, GPIO0_A = +0x60 | VERIFIED FROM VENDOR BINARY |
| USB host probe order | `host20_driver_probe`: `hw_init` (GPIO0_A3 = 1) → `clock_init` → `clock_enable(1)` → `phy_suspend(0)` (GRF+0x124 = `0x00040000`) → `soft_reset` → CIL init, `dwc_otg_core_init`, `host20_hcd_init` | VERIFIED FROM VENDOR BINARY |
| USB host soft reset | CRU+0x120: set bits 8, 9, 10 (USBOTG1, USBPHY1, OTGC1), udelay(5), clear, mdelay(2). OTG: bits 5, 6, 7, udelay(1), clear, mdelay(1) | VERIFIED FROM VENDOR BINARY |
| USB PHY suspend | GRF UOC1_CON2 = `0x00040004` and UOC1_CON3 = `0x003f002a` (only when suspending) | VERIFIED FROM VENDOR BINARY |
| USB status | `usb20host_get_status`: GRF_SOC_STATUS0 (0xac) bits 19:18 (line state), 17, 20 | VERIFIED FROM VENDOR BINARY (bit meanings from vendor naming: ASSUMED) |
| hub reset/power GPIO | none: all constant-pin GPIO calls scanned; USB uses only 163 (GPIO0_A3) and 285 (GPIO3_D5). Board init drives GPIO3_C2..C4 low (`mmc1-data1..3`, Wi-Fi SDIO template, later re-muxed to RMII) and holds GPIO0_A0 (`poweronpin`) high | VERIFIED FROM VENDOR BINARY |
| mainline host controller | `rk3xxx.dtsi` `usb_host` = `snps,dwc2` only → generic params, partial power-down; test 3 adds the Rockchip compatible | VERIFIED FROM SOURCE |
