# Board: KIUI-3188 (RK3188 TV box), sold as Kaiboer

The firmware only calls it `KIUI-3188`; "Kaiboer" is the brand it was sold under, per the owner.

The one board this project was built and tested on (**one unit**). This folder
names every board-specific piece, so a port to another RK3188 box knows what
to replace. Nothing was moved for it: the files below stay where the working
build expects them, and this folder points at them. See `docs/porting.md`.

## Identity (read from the box)

| | value | source |
|---|---|---|
| model string | `KIUI-3188` (`ro.product.model`, parameter `MACHINE_MODEL`) | stock `/system/build.prop`, parameter block |
| stock firmware | Android 4.2.2 `rk31sdk-eng 4.2.2 JDQ39 eng.steven.20140228.150312 test-keys`, `ro.rksdk.version=RK30_ANDROID4.2.2-SDK-v1.00.00`, firmware 2.1.6 | build.prop |
| SoC | RK3188, 4 × Cortex-A9, 312 MHz–1.416 GHz (vendor cpufreq) | vendor `/proc/cpuinfo`, cpufreq |
| RAM | 2 GiB DDR3 (32-bit bus, 2 ranks), 0x60000000–0xdfffffff | loader banner, vendor `/proc/iomem` |
| eMMC | 7.22 GiB (15,140,864 sectors), "NCard" | loader `UserCapSize`, our kernel |
| PMIC | ACT8846 on i2c1 @ 0x5a | vendor regulator dump |
| Ethernet | RK3188 EMAC + Realtek RTL8201F PHY (RMII, PHY clock in) | vendor log, our kernel's PHY id |
| Wi-Fi | Realtek RTL8188EU on the internal USB hub (not supported here) | vendor log |
| HDMI | IT66121 + RK1000 (not supported here yet) | vendor log |
| serial console | header CN1 = **uart2**, 115200 8N1, 3.3 V | serial captures |
| loader | RK3188 loader V1.28 (`Boot ver: 2013-11-21#1.28`), DDR init 1.04 | loader banner |

## Board-specific pieces and where they are

| piece | file | what is board-specific |
|---|---|---|
| device tree | `kernel/dts/rk3188-kiui-box.dtsi` (+ `rk3188-kiui-box-uart{0..3}.dts` for the console) | regulators (ACT8846 map), pin settings, PHY reset GPIO3_D2, RMII clock pin GPIO3_C5 func 3, SD power GPIO3_A1 (guessed), memory node, USB ports |
| Ethernet RMII TX timing | `kiui,rmii-tx-offset = <5>` in the dtsi, read by patch `0014` | the sampling offset that stopped ~9 % loss of large frames on this board |
| bus QoS | patch `0013` (vendor CPU AXI QoS, PERI priority 0xa), dtsi `kiui,*` switches | values copied from the vendor kernel of this board |
| partition layout | `parameter.txt` (the loader's parameter block), `blkdevparts=` in `kernel/rk3188-kiui.config` | sizes/offsets of misc … user; `emmcroot` = the loader's `user` region |
| eMMC CMD1 argument | patch `0022` default `0x40300000` | what this card's power-up needed |
| reboot / eMMC reset | patches `0011`, `0015`–`0019`, `0021`, `0024`, `0026`, `0027` | the vendor loader V1.28's own reset path; another loader may differ |
| the box's MAC | `local.env` (`BOARD_MAC`, git-ignored) | per unit, never in git |
| flasher and doctor settings | `board.conf` | USB id, `FwPartOffset`, card size, boot offset/size |
| loader banner fields | `loader-banner.txt` | DDR, eMMC, partition offset, loader version |
| reference hashes | `reference-hashes.txt` | what `tools/build-all.sh` must produce |

Chip-level pieces (any RK3188) and generic tooling are listed in `docs/porting.md`.

## Files in this folder

* `board.conf` — values read by `tools/safe/*.py`.
* `parameter.txt` — the parameter block text from this box (read with `rkflashtool r 0 0x20`, CRC checked).
* `loader-banner.txt` — loader serial banner fields `tools/safe/doctor.py --serial-log` checks.
* `reference-hashes.txt` — sha256 of the images the current tree builds (public defaults, first-test
  profile, and the flashed tests 20 and 21, which need this box's MAC).
