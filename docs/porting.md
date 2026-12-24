# Porting to another RK3188 box

This project was built for ONE box (`boards/kaiboer-kiui-3188/`). Another
RK3188 TV box shares the chip but usually not the board: different PMIC map,
PHY, pins, DDR, loader version and partition layout. This page sorts every
piece into **chip-specific** (any RK3188), **board-specific** (redo for your
box) and **generic tooling** (works as is), and says how to check a change.

**Hard requirement: a UART serial console.** Every fix here was found from the
serial log (loader banner, kernel log, the `kiui-rst:` reboot lines). Without a
3.3 V USB-serial adapter on the board's console header, do not start: a box
that does not boot gives you nothing to go on. Find the header (often 3–4
unpopulated pins near the SoC, marked TX/RX/GND), check it is 3.3 V, 115200 8N1.

## Step 0 for any box

1. Reach loader mode and Mask ROM mode (README.md, "Recovery"). If you cannot,
   stop.
2. Serial console attached, capture a full power-on of the stock firmware.
3. `tools/safe/doctor.py --serial-log your-capture.log`: it lists where your
   box differs from this one.
4. `tools/safe/emmc-backup.py --via loader`, verified.
5. Copy `boards/kaiboer-kiui-3188/` to `boards/<vendor>-<model>/` and fill it in.

## Chip-specific (RK3188; reuse)

| piece | where | notes |
|---|---|---|
| mainline RK3188 support | kernel.org `arch/arm/boot/dts/rockchip/rk3188.dtsi`, drivers | used unchanged, our dtsi includes it |
| Android boot image + Rockchip id | `tools/rkimg.py` (`pack-android`, `verify-android`) | the RK3188 loader checks the id (SHA1 over the parts); a plain AOSP id is rejected (`experiments/2026-12-01_1207_boot-hash-fix.md`) |
| KRNL container | `tools/rkimg.py` (`pack-krnl`) | the loader on this box ignores the `kernel` partition; may differ elsewhere |
| USB PHY / dwc2 fixes | patches `0001`, `0002`, `0004`, `0005`, `0007`, `0008` | RK3188 USB PHY soft-control and dwc2 host FIFO layout; chip-level, but only tested here |
| EMAC driver fixes | patches `0003`, `0006`, `0009`, `0010`, `0012` | arc_emac / emac_rockchip TX underflow handling, counters |
| eMMC CMD1 switches | patch `0022` | the switches are generic; the default argument is what this card needed |
| eMMC write guard | patches `0020`, `0023`, `0025` | generic dw_mmc/mmc_block guard; the writable partition name and min sector are board values |
| reboot through the loader | patches `0011`, `0015`–`0019`, `0021`, `0024`, `0026`, `0027` | RK3188 CRU/PMU sequences copied from **the V1.28 loader**; another loader version may need another order |
| kernel config | `kernel/rk3188-kiui.config` | RK3188 drivers + Debian 13 needs; `CONFIG_CMDLINE` holds board values (below) |

## Board-specific (redo for your box)

| piece | where | how to find your value |
|---|---|---|
| console UART | `rk3188-kiui-box-uartN.dts`, `CONSOLE_UART` in `board.conf` | build all four variants; the one that prints is yours |
| memory size | dtsi `memory` node (2 GiB) | loader banner `Size=…MB`, vendor `/proc/iomem` |
| PMIC and regulators | dtsi (ACT8846 on i2c1 @ 0x5a) | vendor `regulator_summary`, kernel strings (`docs/hardware-from-log.md` shows how) |
| Ethernet PHY, reset pin, RMII clock direction | dtsi (`phy_rst` GPIO3_D2, GPIO3_C5 func 3 = clock in) | vendor kernel `rk30_rmii_power_control`, iomux values |
| RMII TX sampling offset | dtsi `kiui,rmii-tx-offset = <5>` (patch `0014`, RTL8201F only) | `experiments/2026-12-02_1555_eth-rmii-tx-timing.md`: sweep it while counting lost large frames |
| bus QoS | patch `0013` values, dtsi `kiui,*` | vendor kernel's CPU AXI QoS writes |
| MAC address | `local.env` `BOARD_MAC` | stock Android `/sys/class/net/eth0/address` or its boot log |
| partition layout | `boards/<board>/parameter.txt`, `board.conf` (`BOOT_OFFSET`, `BOOT_SECTORS`, `EMMC_SECTORS`), `blkdevparts=` in `CONFIG_CMDLINE`, `kiui_rw_min_sector` (patch `0023`) | `tools/safe/doctor.py` prints yours |
| eMMC CMD1 argument | patch `0022` default | `experiments/2026-12-03_2015_emmc-init-diagnosis.md` |
| SD slot power pin | dtsi `vcc_sd0` (GPIO3_A1, GUESSED) | untested here |
| loader banner fields | `boards/<board>/loader-banner.txt` | your serial capture |
| reference hashes | `boards/<board>/reference-hashes.txt` | `tools/build-all.sh` output of your first good build |

The `kiui,` device-tree properties and `kiui_` kernel parameters name this
board's local additions; see the experiment `2026-12-04_1100_publish-prep.md`
for the full list.

## Generic tooling (works as is)

`tools/fetch-sources.sh`, `tools/fetch-initramfs-debs.sh` (pinned downloads),
`tools/build-busybox.sh`, `tools/make-initramfs.sh`, `tools/build-kernel.sh`,
`tools/package.sh`, `tools/build-all.sh`, `tools/build-rootfs.sh` (Debian 13
armhf, rootless), `tools/qemu-smoke.*`, `tools/rkimg.py`, `tools/safe/`
(reads `board.conf`, so it follows your board folder), `initramfs/` (busybox
`/init`; the root choice uses partition and label names, see `root-choice.sh`).

## Checking a change

Rule for this repo: **any change is checked by rebuilding and comparing with
the reference hashes, or the difference is explained.**

```bash
NO_FETCH=1 tools/build-all.sh          # compares out/ with boards/<board>/reference-hashes.txt
```

* A change that should not alter the images (docs, tools, refactoring): every
  image must still MATCH. On this project's box with its `local.env`, test 21
  must equal `f3ef7b01…56e6` (uart2), the image that runs on the box.
* A change that should alter them: say exactly what differs and why (compare
  the DTBs with `dtc -I dtb -O dts`, the initramfs files under
  `build/initramfs/`, the kernel `.config`), then record the new hashes in
  `reference-hashes.txt` and an experiment under `docs/experiments/`.
* The kernel build counter is pinned (`KBUILD_NUMBER`, default 22), so
  rebuilding the same tree gives the same bytes.
