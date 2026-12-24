# Flashing a test kernel and rolling back (KIUI-3188 / RK3188)

## Test 21 = test 20 + TUN and policy routing (for Tailscale) — current image (flashed 2026-12-03; runs on the box)

| | |
|---|---|
| file to flash | `out/test21/plan-b/boot-planB-uart2.img` |
| sha256 | `f3ef7b019464482df61411823115c1dc39270e422aa0b7ef002709451d8956e6` |
| Rockchip id | `d5ba6bf9996a9498de6e7bd5c9ac689982f18196` |
| kernel | `6.18.66-kiui-test21` = test 20 + `NET_CORE`, `TUN`, `IP_ADVANCED_ROUTER`, `IP_MULTIPLE_TABLES`, `IPV6_MULTIPLE_TABLES` (config only, no new patch); DTBs identical |
| rollback | test 20 `6bba3d04f0bafd3af0c3d4dcaa2418313dcb25f5ad5b996e2cf007801b686cc6` (Tailscale then cannot start: no `/dev/net/tun`) |

Flashed with `tools/safe/flash-boot.py` (read-back before `6bba3d04…6cc6`, after `f3ef7b01…56e6`); recorder
`data/serial-test26-test21kernel-uart2.log` (ends at the flash: the serial adapter dropped off USB).
Tailscale setup: `tailscale.md`.

## Test 20 = reboot CMD0 with controller interrupts off (built 2026-12-03; ran on the box: CD 1 on every reboot)

| | |
|---|---|
| file to flash | `out/test20/plan-b/boot-planB-uart2.img` |
| sha256 | `6bba3d04f0bafd3af0c3d4dcaa2418313dcb25f5ad5b996e2cf007801b686cc6` |
| Rockchip id | `d22ffb9d9602735ac7ca93e6536238c7c1aabe0e` |
| kernel | `6.18.66-kiui-test20` = test 19 + patch 0027 (`clk_rk3188.restart_emmc_variant` default 2: controller interrupts off before the reboot CMD0; 0 and 3 selectable; controller reset removed). Config = test 19 except the name; DTBs identical |
| rollback | test 19 `40c1315f889f6e6d13b7e8cf040b6cbc8d32f72887eda7a6b95a30570c920580` (what the box runs), test 18 `d5991a68…ebfc`; without a flash: write 0 to `/sys/module/clk_rk3188/parameters/restart_emmc_variant` before a reboot |

Steps as for test 18 (read back must be test 19 `40c1315f…0580` before, `6bba3d04…6cc6` after); recorder
`data/serial-test23-test20kernel-uart2.log`. **Never set `restart_emmc_variant` to 1 or 4 on test 19**
(controller reset: that reboot fails into Mask ROM; test 20 refuses them).

## Test 19 = diagnostic (flashed 2026-12-03; runs on the box)

`out/test19/plan-b/boot-planB-uart2.img`, sha256 `40c1315f889f6e6d13b7e8cf040b6cbc8d32f72887eda7a6b95a30570c920580`,
Rockchip id `8321627305b89384d57cafe0a4e4e6fd3f59260b`. Default (variant 0) = test 18 behaviour.

## Test 18 = test 17 + three fixes (built 2026-12-03; ran on the box)

| | |
|---|---|
| file to flash | `out/test18/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `d5991a6809dd71ec44fe622f67f64527623f9da8b21f371aaab87fce93d0ebfc` |
| Rockchip id (header id field) | `68809dee02a17442c4f2c7784440d36428dfa5c2` |
| kernel | `6.18.66-kiui-test18`: test 17 + patch 0024 (PWREN set before the reboot CMD0, switch `clk_rk3188.restart_emmc_pwren`, default 1) + patch 0025 (the guard's boot line prints `mmcblk1:`); config = test 17 except the name; DTB byte-identical. **Initramfs**: the pen-drive look takes 5 s when no USB disk is present (30 s when one is), and the pen drive is waited for 30 s more if the eMMC root is missing or fails |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test17/plan-b/boot-planB-uart2.img`, sha256 `ef738bd4627f255ac138f56c516b5aab5b060fd33c2152c9428418d0fa24e3f1` (what the box runs now) |
| rollback without a flash | PWREN only: write 0 to `/sys/module/clk_rk3188/parameters/restart_emmc_pwren` before a reboot (test-17 behaviour for that reboot). Root: `/rk3188-boot-from-pen` on the pen drive, as for test 17 |

Steps as for test 17: `verify-android` → `rockchip id 68809dee…a5c2`; loader mode with
`systemctl reboot --reboot-argument=loader`; read back `boot` to `build/pre-test18-boot.img`
(must be test 17 `ef738bd4…e3f1`); write; read back to `build/rb-test18-after.img` (must be
`d5991a68…ebfc`); new recorder `data/serial-test21-test18kernel-uart2.log`; `rkflashtool b`.
After boot: `docs/archive/test7-plan.md`, "Test 18".

## Test 17 = eMMC migration test 4 (built 2026-12-03; runs on the box: eMMC root, override and reboots work)

| | |
|---|---|
| file to flash | `out/test17/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `ef738bd4627f255ac138f56c516b5aab5b060fd33c2152c9428418d0fa24e3f1` |
| Rockchip id (header id field) | `28e83714112ea5e71f6232baff7a39cbf27e6735` |
| kernel | `6.18.66-kiui-test17`: kernel source and config of test 16 (only the name differs), DTB byte-identical. **New initramfs**: root = eMMC `emmcroot` (`/dev/mmcblk1p10`) first, pen drive (`LABEL=rootfs`) as fallback; `/rk3188-boot-from-pen` on the pen drive forces the pen drive |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test16/plan-b/boot-planB-uart2.img`, sha256 `a1bc6498483b6cacf4e51e11894ab99694a35199846d987557af1bba487b0d99` (what the box runs now; pen-drive-only initramfs) |
| rollback without a flash | create `/rk3188-boot-from-pen` on the pen drive (from the eMMC system: `mount /dev/sda /mnt && touch /mnt/rk3188-boot-from-pen && umount /mnt`; or on the laptop), reboot |

Steps as for test 16: `verify-android` → `rockchip id 28e83714…6735`; loader mode with
`systemctl reboot --reboot-argument=loader`; read back `boot` to `build/pre-test17-boot.img`
(must be test 16 `a1bc6498…0d99`); write; read back to `build/rb-test17-after.img` (must be
`ef738bd4…e3f1`); new recorder `data/serial-test20-test17kernel-uart2.log`; `rkflashtool b`.
After boot: `docs/archive/test7-plan.md`, "Test 17".

## Test 16 = eMMC migration test 3 (built 2026-12-03; runs on the box: partitions OK, reboots OK)

| | |
|---|---|
| file to flash | `out/test16/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `a1bc6498483b6cacf4e51e11894ab99694a35199846d987557af1bba487b0d99` |
| Rockchip id (header id field) | `370ef1d142b57174d15b461113af6fa73b3abdda` |
| kernel | `6.18.66-kiui-test16`, zImage 6,394,080 B + DTB (byte-identical to test 15). Test 15 + `blkdevparts` for `mmcblk1` (vendor table, all `ro` except `emmcroot` = the `user` region) + patch 0023 (only bios on the partition named `emmcroot`, at/after sector 0x584000, may write; discard off). Config = test 15 + name, `CONFIG_CMDLINE`, `CONFIG_MMC_BLOCK_MINORS=16`, `CONFIG_CMDLINE_PARTITION=y` |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test15/plan-b/boot-planB-uart2.img`, sha256 `cc11811d6a35857db60642859324c25d33d007660286fea6242a616d581985cb` (what the box runs now) |
| rollback (before that) | test 14 `41a1e236…613f`, test 13 `146880a5…9bf3` |

Steps as for test 15: `verify-android` → `rockchip id 370ef1d1…bdda`; loader mode with
`systemctl reboot --reboot-argument=loader`; read back `boot` to `build/pre-test16-boot.img`
(must be test 15 `cc11811d…85cb`); write; read back to `build/rb-test16-after.img` (must be
`a1bc6498…0d99`); new recorder `data/serial-test19-test16kernel-uart2.log`; `rkflashtool b`.
After boot: `docs/archive/test7-plan.md`, "Test 16".

## Test 15 = eMMC migration test 2 (built 2026-12-03; runs on the box: eMMC read-only works, reboots work)

| | |
|---|---|
| file to flash | `out/test15/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `cc11811d6a35857db60642859324c25d33d007660286fea6242a616d581985cb` |
| Rockchip id (header id field) | `67328d022b0a2823a44551e71d0273c875ec8fc9` |
| kernel | `6.18.66-kiui-test15`, zImage 6,391,544 B + DTB (byte-identical to test 14). Test 14 + patch 0022: eMMC CMD1 switches `mmc_core.kiui_cmd1_arg` (default fixed `0x40300000`; `0x40ff8000` = vendor loader; `0` = mainline echo), `kiui_cmd1_timeout_ms` (1000), `kiui_cmd1_period_us` (1000), `kiui_cmd1_log` (1), and `dw_mmc.kiui_no_lowpwr` (0); non-removable hosts only. 0020 (read-only) and 0017/0021 (reboot de-init) unchanged. Config = test 14 + name |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test14/plan-b/boot-planB-uart2.img`, sha256 `41a1e2365511ce444f3a2638b9bf77ebe3206932f45401531a32ae3ae0d5613f` (what the box runs now) |
| rollback (before that) | test 13 `out/test13/plan-b/boot-planB-uart2.img`, sha256 `146880a5252e5bf424db66415985c50051a64b8d85d227b1682914ec91889bf3` |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

Steps as for test 14: `verify-android` → `rockchip id 67328d02…8fc9`; loader mode with
`systemctl reboot --reboot-argument=loader`; read back `boot` to `build/pre-test15-boot.img`
(must be test 14 `41a1e236…613f`); write; read back to `build/rb-test15-after.img` (must be
`cc11811d…85cb`); new recorder `data/serial-test18-test15kernel-uart2.log`; `rkflashtool b`.
After boot: `docs/archive/test7-plan.md`, "Test 15".

## Test 14 = eMMC migration test 1 (built 2026-12-03; runs on the box: boots, reboots, eMMC CMD1 stall)

| | |
|---|---|
| file to flash | `out/test14/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `41a1e2365511ce444f3a2638b9bf77ebe3206932f45401531a32ae3ae0d5613f` |
| Rockchip id (header id field) | `5bb631061be0b78eb65881539b859d268fb2258e` |
| kernel | `6.18.66-kiui-test14`, zImage 6,391,136 B + DTB 24,846 B; image 16,777,216 B. Test 13 + DT `&emmc` enabled (8-bit, ≤ 37.5 MHz, no supplies, no hw-reset, alias `mmc1` → `/dev/mmcblk1`) + patch 0020 (`mmcblk.kiui_force_ro=1`: the eMMC is strictly read-only — no write, discard, raw `MMC_IOC_CMD` or boot WP) + patch 0021 (before the reboot de-init, SCLK_EMMC/HCLK_EMMC ungated in the CRU, log line `M0g`). Config = test 13 + name. Root stays on the pen drive |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test13/plan-b/boot-planB-uart2.img`, sha256 `146880a5252e5bf424db66415985c50051a64b8d85d227b1682914ec91889bf3` (what the box runs now) |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

Recorder: `cat /dev/ttyUSB0 >> data/serial-test17-test14kernel-uart2.log` (stop any older one first).

1. Laptop: `python3 tools/rkimg.py verify-android out/test14/plan-b/boot-planB-uart2.img`
   must print `OK … rockchip id 5bb631061be0b78eb65881539b859d268fb2258e`.
2. Loader mode from the running test 13: `systemctl reboot --reboot-argument=loader`
   (or the reset button); `lsusb` shows `2207:310b`.
3. `rkflashtool r 0x8000 0x8000 > build/pre-test14-boot.img`; `sha256sum` must be
   test 13 `146880a5…9bf3`. If not, stop and keep the file.
4. `rkflashtool w 0x8000 0x8000 < out/test14/plan-b/boot-planB-uart2.img`
5. `rkflashtool r 0x8000 0x8000 > build/rb-test14-after.img`; `sha256sum` must be
   `41a1e236…613f`.
6. `rkflashtool b`.

After boot (all read-only; full list and why: `docs/archive/test7-plan.md`, "Test 14"):
`uname -r` = `6.18.66-kiui-test14`; root still `/dev/sda`;
`cat /sys/module/mmcblk/parameters/kiui_force_ro` = `Y`;
`dmesg | grep -E 'mmc1|mmcblk1'` shows the card and `mmcblk1: … (ro)`;
`cat /sys/block/mmcblk1/size` = `15140864`, `cat /sys/block/mmcblk1/ro` = `1`;
`dd if=/dev/mmcblk1 bs=512 skip=$((0xa000)) count=$((0x8000)) status=none | sha256sum`
= `41a1e236…613f` (the image you just flashed: proves the loader's 0x2000 offset).
Then `systemctl reboot` must come back by itself (serial: `M0g … hclk_emmc was GATED|on`,
`M2 … CD 1`, 1 ROM frame), and `systemctl reboot --reboot-argument=loader` must still
reach `2207:310b` (leave with `rkflashtool b`).

Rollback: test 13 with the same steps (read-back `146880a5…9bf3`). If a plain reboot
hangs: power cycle (the loader and `boot` are untouched, test 14 boots again), then
roll back. Without reflashing nothing can be switched off here: `kiui_force_ro`
is fixed at boot on purpose, and the eMMC node is in the DTB.

## Test 13 (built 2026-12-03; runs on the box; `reboot loader` and plain reboot verified)

| | |
|---|---|
| file to flash | `out/test13/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `146880a5252e5bf424db66415985c50051a64b8d85d227b1682914ec91889bf3` |
| Rockchip id (header id field) | `642a37d6e53f79cf3e63b080df86cd0326ad9a34` |
| kernel | `6.18.66-kiui-test13`, zImage 6,389,616 B + DTB (unchanged). Test 12 + patch 0019: before a reboot, the OTG (micro-USB) port reset as the vendor loader does (UOC0_CON2 SOFT_CON_SEL = 0, SRST_USBOTG0/USBPHY0/OTGC0 pulse, DCTL soft disconnect, 150 ms), then the eMMC de-init; switch `restart_usb_reset` (default 1). Config = test 12 + name |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test12/plan-b/boot-planB-uart2.img`, sha256 `143683377a6d49eefcffb93dfff4c722215a39dade269bef84ee3578387601be` (what the box runs now) |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

Steps as for test 11: `verify-android` → `rockchip id 642a37d6…9a34`; read back `boot` (must be
test 12 `14368337…01be`); write; read back (must be `146880a5…9bf3`); `rkflashtool b`.
On test 12, `reboot loader` hangs at `UsbBoot`, so loader mode needs the reset button.
After boot: switches `restart_mode restart_cpus_off restart_emmc_reset restart_usb_reset` = `0 0 1 1`.
Test: `systemctl reboot --reboot-argument=loader` → log U0–U2, M0–M5, then loader
`Set g_BootRockusb=TRUE`, `UsbBoot`, **`UsbHook`, `UsbConnected`**; laptop `lsusb` 2207:310b.
Leave with `rkflashtool b`. Also re-check a plain `reboot`.

## Test 12 (built 2026-12-03; runs on the box now)

| | |
|---|---|
| file to flash | `out/test12/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `143683377a6d49eefcffb93dfff4c722215a39dade269bef84ee3578387601be` |
| Rockchip id (header id field) | `e07abfa3ff361d2bea5f9091e1e7a6f35f41d73c` |
| kernel | `6.18.66-kiui-test12`, zImage 6,389,472 B + DTB (unchanged); image 16,777,216 B. Test 11 + patch 0018: defaults = the reduced reboot recipe (`restart_mode` 0 = mainline FST, `restart_cpus_off` 0, eMMC de-init on). Config = test 8's apart from the name (CPU hotplug off again) |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test11/plan-b/boot-planB-uart2.img`, sha256 `443838baa83b9856ef3da352ff115225506a748ef1910877bdee578885391b79` (what the box runs now) |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

Steps as for test 11 below: `verify-android` must print `rockchip id e07abfa3…d73c`;
read back `boot` (must be test 11 `443838ba…1b79`); write; read back (must be
`14368337…01be`); `rkflashtool b`. Loader mode no longer needs the power button:
on test 11, `reboot loader` should reach the loader's rockusb mode (untested).
After boot: `cat /sys/module/clk_rk3188/parameters/restart_mode restart_cpus_off restart_emmc_reset`
→ `0 0 1`; a plain `reboot` must come back by itself (log: M0–M5, `E1 … CRU+0x100 = 0000fdb9`, 1 ROM frame).
Opt-in, no flash: `restart_mode` 1–4 as before; `restart_cpus_off=1` now has no
effect (`remove_cpu -> -1`/EPERM is logged: CPU hotplug is off).

## Test 11 (built 2026-12-02; runs on the box now)

| | |
|---|---|
| file to flash | `out/test11/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `443838baa83b9856ef3da352ff115225506a748ef1910877bdee578885391b79` |
| Rockchip id (header id field) | `5a84611ffd0934cc8d2cddf460fd3b6506d48ceb` |
| kernel | `6.18.66-kiui-test11`, zImage 6,397,768 B + DTB (unchanged); image 16,777,216 B. Test 10 + patch 0017: before a reboot, eMMC de-init as the vendor loader does (CMD0 `0xF0F0F0F0`, 1-bit bus, RST_n/PWREN low 5 ms); switch `restart_emmc_reset` (default 1) |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test10/plan-b/boot-planB-uart2.img`, sha256 `bb5bcbb3640794169cad79d4d7bc63015a902fd88cdd111585f36b278eecd4ad` (what the box runs now) |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

Recorder: the one started for test 15 (`cat /dev/ttyUSB0 >> data/serial-test15-test10kernel-uart2.log`)
is still running. For test 11 stop it and start
`cat /dev/ttyUSB0 >> data/serial-test16-test11kernel-uart2.log`.

Steps as for test 7 below: `verify-android` must print `rockchip id 5a84611f…8ceb`;
read back `boot` to `build/pre-test11-boot.img` (must be test 10 `bb5bcbb3…d4ad`);
write; read back to `build/rb-test11-after.img` (must be `443838ba…1b79`); `rkflashtool b`.
After boot: `dmesg | grep kiui-rst` must show `test-11: eMMC de-init before reboot on, eMMC controller … (CTYPE 00010000)`.
Rollback: test 10 as above; without reflashing: `echo 0 >> /sys/module/clk_rk3188/parameters/restart_emmc_reset`.

## Test 10 (built 2026-12-02; runs on the box now)

| | |
|---|---|
| file to flash | `out/test10/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `bb5bcbb3640794169cad79d4d7bc63015a902fd88cdd111585f36b278eecd4ad` |
| Rockchip id (header id field) | `61853c1b26685bf29e0549bc675c894018f8d6be` |
| kernel | `6.18.66-kiui-test10`, zImage 6,396,288 B + DTB (byte-identical to test 9's); image 16,777,216 B. Test 9 + patch 0016: `restart_mode` 4 (default) = the vendor loader's reset routine run from SRAM (DDR self-refresh, all PLLs slow, remap clear, SND) |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test9/plan-b/boot-planB-uart2.img`, sha256 `14af83b8514ac3b852110651b287ebdc04eb019a5c584ca86b2d9578afe20cdf` (what the box runs now: `uname -r` = `6.18.66-kiui-test9`) |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

The serial recorder (`cat /dev/ttyUSB0`, writing
`data/serial-test10-test9kernel-uart2.log`) was still running at 20:09. For
test 10 stop it (Ctrl-C) and start a new file so each test has its own log:
```bash
stty -F /dev/ttyUSB0 115200 raw -echo
cat /dev/ttyUSB0 | tee data/serial-test11-test10kernel-uart2.log
```

Steps as for test 7 below, with these names: check with
`python3 tools/rkimg.py verify-android out/test10/plan-b/boot-planB-uart2.img`
(must print `rockchip id 61853c1b…d6be`); read back the current `boot` to
`build/pre-test10-boot.img`, which must be the test-9 image `14af83b8…0cdf`;
write `out/test10/plan-b/boot-planB-uart2.img`; read back to
`build/rb-test10-after.img`, which must be `bb5bcbb3…d4ad`; `rkflashtool b`.
After boot: `dmesg | grep kiui-rst` must print `test-10: restart_mode 4, DDR_PCTL STAT 00000003, PMU_SYS_REG2 00006aa1, …`.
Then the reboot test: `docs/archive/test7-plan.md`, "Test 10". Rollback: test 9 as
above (read-back `14af83b8…0cdf`); without reflashing, test-9 reboot
behaviour is `echo 1 > /sys/module/clk_rk3188/parameters/restart_mode`.

## Test 9 (built 2026-12-02; runs on the box now)

| | |
|---|---|
| file to flash | `out/test9/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `14af83b8514ac3b852110651b287ebdc04eb019a5c584ca86b2d9578afe20cdf` |
| Rockchip id (header id field) | `0fd5ddfcb6b3fd00188c16d98348d3955f4d2736` |
| kernel | `6.18.66-kiui-test9`, zImage 6,395,864 B + DTB (byte-identical to test 8's); image 16,777,216 B. Test 8 + patch 0015 (CPUs 1–3 powered off before a reboot, vendor reset sequence, `kiui-rst:` console lines) + `CONFIG_HOTPLUG_CPU=y` |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test8/plan-b/boot-planB-uart2.img`, sha256 `00a21dea7b86ae6846b8c6906110b6e474bb0532efe9e92d09fe6a007929c755` (what the box runs now: `uname -r` = `6.18.66-kiui-test8`) |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

**Before anything: restart the serial recorder** (it stopped at 11:51 on
2026-12-02; no process has `/dev/ttyUSB0` open), into a new file:
```bash
stty -F /dev/ttyUSB0 115200 raw -echo
cat /dev/ttyUSB0 | tee data/serial-test10-test9kernel-uart2.log
```

Steps as for test 7 below, with these names: check with
`python3 tools/rkimg.py verify-android out/test9/plan-b/boot-planB-uart2.img`
(must print `rockchip id 0fd5ddfc…2736`); read back the current `boot` to
`build/pre-test9-boot.img`, which must be the test-8 image `00a21dea…c755`;
write `out/test9/plan-b/boot-planB-uart2.img`; read back to
`build/rb-test9-after.img`, which must be `14af83b8…0cdf`; `rkflashtool b`.
After boot: `dmesg | grep kiui-rst` must print `test-9 restart path ready: console UART 2 …, restart-prepare registered, cpus 4, CPU hotplug on`.
Then the reboot test: `docs/archive/test7-plan.md`, "Test 9". Rollback: test 8 as
above (read-back `00a21dea…c755`); without reflashing, test-8 reboot
behaviour is `echo 0 > /sys/module/clk_rk3188/parameters/restart_cpus_off`.

## Test 8 (built 2026-12-02; runs on the box now)

| | |
|---|---|
| file to flash | `out/test8/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `00a21dea7b86ae6846b8c6906110b6e474bb0532efe9e92d09fe6a007929c755` |
| Rockchip id (header id field) | `390a4db8af879cd0de443767325b83f231a8d40e` |
| kernel | `6.18.66-kiui-test8`, zImage 6,386,504 B + DTB 24,585 B (= test 7 + `kiui,rmii-tx-offset = <5>` on the PHY node; patch 0014); image 16,777,216 B |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test7/plan-b/boot-planB-uart2.img`, sha256 `8f3a5a032a38c440703a8e799ea09ee885ebbb0a23ab892003ce7ac384789b01` (what the box runs now) |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

The steps are the test-7 ones below with these names: check with
`python3 tools/rkimg.py verify-android out/test8/plan-b/boot-planB-uart2.img`
(must print `rockchip id 390a4db8…d40e`); read back the current `boot` to
`build/pre-test8-boot.img`, which must be the test-7 image `8f3a5a03…9b01`;
write `out/test8/plan-b/boot-planB-uart2.img`; read back to
`build/rb-test8-after.img`, which must be `00a21dea…c755`; `rkflashtool b`.
Save the serial log as `data/serial-test9-test8kernel-uart2.log`.
After boot: `dmesg | grep RMSR` must print `RMSR 0ffa -> 05fa (RMII tx offset 5, rx offset 15)`.
Rollback: test 7 as above (read-back `8f3a5a03…9b01`). Live override
without reflashing, both directions: `/root/rmii/mii -i end0 pw 7 16 0x0ffa`
(test-7 behaviour) or `0x05fa`. See `docs/archive/test7-plan.md`, "Test 8".

## Test 7 (built 2026-12-02; runs on the box now)

| | |
|---|---|
| file to flash | `out/test7/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `8f3a5a032a38c440703a8e799ea09ee885ebbb0a23ab892003ce7ac384789b01` |
| Rockchip id (header id field) | `476fd663c028d1430cfd4fa096f7196b9436a093` |
| kernel | `6.18.66-kiui-test7`, zImage 6,386,456 B + DTB 24,556 B (DTB = test 6 + the CPU AXI bus syscon, an SRAM pool, two EMAC properties); image 16,777,216 B = the whole `boot` partition |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback (softer) | `out/test6/plan-b/boot-planB-uart2.img`, sha256 `544ac057d6253db4d17262be4d66934318b2beb7fc063fed337153ac05592a47` (what the box runs now) |
| rollback (vendor) | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` |

Before flashing, do section 0 of `docs/archive/test7-plan.md` on the running test-6
system. After it boots: the rest of `docs/archive/test7-plan.md`. Other consoles,
only if uart2 stays silent: `out/test7/plan-b/boot-planB-uart{1,3,0}.img`
(hashes in `out/SHA256SUMS`). Check on the laptop first:

```bash
python3 tools/rkimg.py verify-android out/test7/plan-b/boot-planB-uart2.img
```

It must print `OK … rockchip id 476fd663c028d1430cfd4fa096f7196b9436a093`.

**Write** (box in loader mode: hold reset while powering on; `lsusb` shows
`2207:310b`; only the commands `r`, `w`, `b`):

```bash
rkflashtool r 0x8000 0x8000 > build/pre-test7-boot.img
```

```bash
sha256sum build/pre-test7-boot.img
```

It must be the test-6 image, `544ac057…2a47`. If it is not, stop and keep the file.

```bash
rkflashtool w 0x8000 0x8000 < out/test7/plan-b/boot-planB-uart2.img
```

```bash
rkflashtool r 0x8000 0x8000 > build/rb-test7-after.img
```

```bash
sha256sum build/rb-test7-after.img out/test7/plan-b/boot-planB-uart2.img
```

Both must be `8f3a5a03…9b01`. Start the serial capture, then:

```bash
rkflashtool b
```

**Rollback to test 6**: the same three steps with
`out/test6/plan-b/boot-planB-uart2.img` (read-back must be `544ac057…2a47`),
then `rkflashtool b`. To the vendor system: `out/plan-b/ORIGINAL-boot.img`
(read-back `c43cb88a…b856`).

Every test-7 change is a run-time switch (`docs/archive/test7-plan.md`); with
`ethtool --set-priv-flags end0 vendor-qos off` the Ethernet path is the
test-6 one except for the counters and the shared post function.

## Test 6 (built 2026-12-02; runs on the box now)

| | |
|---|---|
| file to flash | `out/test6/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `544ac057d6253db4d17262be4d66934318b2beb7fc063fed337153ac05592a47` |
| Rockchip id (header id field) | `ede939608826f8628eeab57560fd2c57100f12e0` |
| kernel | `6.18.66-kiui-test6`, zImage 6,384,384 B + DTB 24,309 B (DTB = test 5 + the reboot-mode modes); image 16,777,216 B = the whole `boot` partition |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback file | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` (vendor Android boot) |
| softer rollback | `out/test5/plan-b/boot-planB-uart2.img`, sha256 `b9c67381c4510170e19e50a39c44da9190b1db123e8c9b3a9e05979cb35d3175` (what the box runs now) |

Before flashing, do step 0 of `docs/archive/test6-plan.md` on the running test-5
system (two read-only commands). After it boots: the rest of
`docs/archive/test6-plan.md`. Other consoles, only if uart2 stays silent:
`out/test6/plan-b/boot-planB-uart{1,3,0}.img` (hashes in `out/SHA256SUMS`).
Check on the laptop first:

```bash
python3 tools/rkimg.py verify-android out/test6/plan-b/boot-planB-uart2.img
```

It must print `OK … rockchip id ede939608826f8628eeab57560fd2c57100f12e0`.

**Write** (box in loader mode: hold reset while powering on; `lsusb` shows
`2207:310b`; only the commands `r`, `w`, `b`):

```bash
rkflashtool r 0x8000 0x8000 > build/pre-test6-boot.img
```

```bash
sha256sum build/pre-test6-boot.img
```

It must be the test-5 image, `b9c67381…3175`. If it is not, stop and keep the file.

```bash
rkflashtool w 0x8000 0x8000 < out/test6/plan-b/boot-planB-uart2.img
```

```bash
rkflashtool r 0x8000 0x8000 > build/rb-test6-after.img
```

```bash
sha256sum build/rb-test6-after.img out/test6/plan-b/boot-planB-uart2.img
```

Both must be `544ac057…2a47`. Start the serial capture, then:

```bash
rkflashtool b
```

**Rollback**: write `out/test5/plan-b/boot-planB-uart2.img` (read-back
`b9c67381…3175`) or `out/plan-b/ORIGINAL-boot.img` (read-back
`c43cb88a…b856`) the same way, then `rkflashtool b`.

The pen drive: these steps never write it. Same as test 5 (e2fsck -p before
mounting, 32 KiB request cap in sysfs); new: the initramfs copies its debug
kit into `/run/rk3188/bin` (RAM) before starting Debian.

## Test 5 (built 2026-12-01 late night; ran on the box: `data/serial-test7-test5kernel-uart2.log`)

| | |
|---|---|
| file to flash | `out/test5/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `b9c67381c4510170e19e50a39c44da9190b1db123e8c9b3a9e05979cb35d3175` |
| Rockchip id (header id field) | `676c01ca56709864b2762542d74ab03a765cba90` |
| kernel | `6.18.66-kiui-test5`, zImage 6,378,800 B + DTB 24,339 B (DTB byte-identical to test 4); image 16,777,216 B = the whole `boot` partition |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback file | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` (vendor Android boot) |
| softer rollback | `out/test4/plan-b/boot-planB-uart2.img`, sha256 `0903a95abf4821f394100d9f8579523657c8309f34a3d57033f705f740f54957` (what the box runs now) |

What to do after it boots: `docs/test5-plan.md`. Other consoles, only if
uart2 stays silent: `out/test5/plan-b/boot-planB-uart{1,3,0}.img` (hashes in
`out/SHA256SUMS`). Check on the laptop first:

```bash
python3 tools/rkimg.py verify-android out/test5/plan-b/boot-planB-uart2.img
```

It must print `OK … rockchip id 676c01ca56709864b2762542d74ab03a765cba90`.

**Write** (box in loader mode: hold reset while powering on; `lsusb` shows
`2207:310b`; only the commands `r`, `w`, `b`):

```bash
rkflashtool r 0x8000 0x8000 > build/pre-test5-boot.img
```

```bash
sha256sum build/pre-test5-boot.img
```

It must be the test-4 image, `0903a95a…4957`. If it is not, stop and keep the file.

```bash
rkflashtool w 0x8000 0x8000 < out/test5/plan-b/boot-planB-uart2.img
```

```bash
rkflashtool r 0x8000 0x8000 > build/rb-test5-after.img
```

```bash
sha256sum build/rb-test5-after.img out/test5/plan-b/boot-planB-uart2.img
```

Both must be `b9c67381…3175`. Start the serial capture, then:

```bash
rkflashtool b
```

**Rollback**: write `out/test4/plan-b/boot-planB-uart2.img` (read-back
`0903a95a…4957`) or `out/plan-b/ORIGINAL-boot.img` (read-back
`c43cb88a…b856`) the same way, then `rkflashtool b`.

The pen drive: these steps never write it. The test-5 initramfs runs
`e2fsck -p` on the `rootfs` filesystem before mounting it (it repairs only
what preen mode may repair; it stops in a shell instead of mounting if
errors are left) and sets `max_sectors_kb` = 32 for the drive (sysfs, not
stored). Otherwise as test 4.

## Test 4 (built 2026-12-01 night; ran on the box: `data/serial-test6-test4kernel-uart2.log`)

| | |
|---|---|
| file to flash | `out/test4/plan-b/boot-planB-uart2.img` (console on uart2, the CN1 header) |
| sha256 | `0903a95abf4821f394100d9f8579523657c8309f34a3d57033f705f740f54957` |
| Rockchip id (header id field) | `fbd483de009a77bf7943a17dfa67a1e320ba794f` |
| kernel | `6.18.66-kiui-test4`, zImage 5,027,984 B + DTB 24,339 B; image 16,777,216 B = the whole `boot` partition |
| where | `boot` partition: **offset 0x8000, size 0x8000** sectors (512 B) |
| rollback file | `out/plan-b/ORIGINAL-boot.img`, sha256 `c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856` (vendor Android boot) |
| softer rollback | `out/test3/plan-b/boot-planB-uart2.img`, sha256 `87775a5460f5e0623c4c11b5144a2b8e217d7ff37c950a263992379c5da13723` (what the box ran in test 5) |

Other consoles, only if uart2 stays silent: `out/test4/plan-b/boot-planB-uart{1,3,0}.img`
(hashes in `out/SHA256SUMS`). Check on the laptop first:

```bash
python3 tools/rkimg.py verify-android out/test4/plan-b/boot-planB-uart2.img
```

It must print `OK … rockchip id fbd483de009a77bf7943a17dfa67a1e320ba794f`.

**Write** (box in loader mode: hold reset while powering on; `lsusb` shows
`2207:310b`; only the commands `r`, `w`, `b`):

```bash
rkflashtool r 0x8000 0x8000 > build/pre-test4-boot.img
```

```bash
sha256sum build/pre-test4-boot.img
```

It must be the test-3 image, `87775a54…3723`. If it is not, stop and keep the file.

```bash
rkflashtool w 0x8000 0x8000 < out/test4/plan-b/boot-planB-uart2.img
```

```bash
rkflashtool r 0x8000 0x8000 > build/rb-test4-after.img
```

```bash
sha256sum build/rb-test4-after.img out/test4/plan-b/boot-planB-uart2.img
```

Both must be `0903a95a…4957`. Start the serial capture, then:

```bash
rkflashtool b
```

**Rollback to Android** (loader mode again, the reset button works even if
test 4 hangs):

```bash
rkflashtool w 0x8000 0x8000 < out/plan-b/ORIGINAL-boot.img
```

```bash
rkflashtool r 0x8000 0x8000 > build/rb-boot-restored.img
```

```bash
sha256sum build/rb-boot-restored.img
```

It must be `c43cb88a…b856`. Then `rkflashtool b`. To go back to test 3
instead, write `out/test3/plan-b/boot-planB-uart2.img` the same way (read-back
`87775a54…3723`).

The pen drive is never written by these steps. The test-4 initramfs writes
only to the ext4 filesystem labelled `rootfs` on `/dev/sda` (or `/dev/sda1`):
the Debian second stage, its log `/root/second-stage.log`, and
`/root/second-stage.FAILED` if it fails. See `docs/first-boot-checklist.md`
(test 4).

**Status (updated 2026-12-01, after the first real-box tests):**
**method B (rkflashtool) is TESTED** for `p`, `r`, `w` and `b` on the
`kernel` and `boot` partitions. Methods A, C and D are still UNTESTED.
Writing the **fixed** plan-B image (Rockchip SHA1 id) is UNTESTED.
Record of the tests: `docs/experiments/2026-12-01_1207_boot-hash-fix.md`.

## What the real box showed on 2026-12-01 (facts, read this first)

1. **The loader does NOT use the `kernel` partition.** Test 1 wrote
   `out/kernel-uart2.img` to `kernel` (0x4000@0x4000), the read-back was
   identical, and the box still booted the old Android kernel 3.0.36+ #159
   with no loader complaint (`data/serial-test1-uart2.log`). The test image is
   **still in the `kernel` partition** (harmless, since it is not used);
   the original is `out/ORIGINAL-kernel.img`.
2. **The loader boots the kernel inside `boot` (Android boot image) and checks
   a SHA1 first.** Test 2 wrote the old `boot-planB-uart2.img` to `boot`
   (0x8000@0x8000), read-back identical; the loader printed
   `unsigned!` / `SecureBootEn = 0 0` / `Boot ver: 2013-11-21#1.28` /
   `start_linux=====72061` / **`SHA ERROR!`** / `Load failed!` /
   `Begin recover...` / `Recover success`, then booted the old Android kernel
   (`data/serial-test2-planB-uart2.log`).
3. **The hash** is the header `id` field: SHA1 over kernel, u32 kernel_size,
   ramdisk, u32 ramdisk_size, second, u32 second_size, **and header bytes
   0x20..0x240** (tags_addr, page_size, header_version, os_version, name,
   cmdline), then 12 zero bytes. It reproduces the vendor `boot.img` and
   `recovery.img` ids byte for byte (`docs/formats.md` §2). The old plan-B
   image had the plain AOSP id (without the header bytes): that is the bug.
   `tools/rkimg.py` now writes and checks the Rockchip id; all plan-B images
   in `out/plan-b/` were rebuilt with it.
4. **Automatic restore from `backup`.** The `backup` partition
   (0x20000@0x20000) holds a Rockchip `RKAF` update image (firmware
   "KIUI-3188"). Its `boot` entry (at 0x7da000 inside the partition,
   0x8a0000 = 9,043,968 bytes) is byte-identical to the used part of the
   original `boot.img`. After `SHA ERROR!` the loader restored from there.
   **Whether `boot` now equals `ORIGINAL-boot.img` (sha256 c43cb88a…) is NOT
   yet verified**: read it back before any further write (§1 step 3). The
   same RKAF also contains `RK3188Loader(L)_V1.28.bin` (§5).
5. **Loader (rockusb) mode, USB ID `2207:310b`, works two ways (TESTED):**
   `adb reboot bootloader` from running Android, and holding the hardware
   reset button while powering on.
6. **rkflashtool v5.2 works without sudo** on this laptop.
7. **Serial (CN1 through the ESP32 passthrough, 115200 8N1) works**: the
   vendor loader and kernel output came through. While the box is off or in
   loader mode the stream is junk: in test 1, 1,235,693 bytes of `0xEE`; in
   test 2, 151,465 repeated `nected\r\n` lines and 7,423 `RK310B` frames.
   Real text starts at `DDR Version 1.04 20130517`.

## 0. What changes and what never changes

* **Plan A (`kernel` partition) is dead**: the loader ignores that
  partition (fact 1). It was written once (test 1) and still holds
  `kernel-uart2.img`; restoring `ORIGINAL-kernel.img` there is tidy-up only.
* The **loader area** (the IDB/boot loader in front of the partitions, eMMC
  sectors 0 … 0x1fff and the "parameter" block) is **not backed up** and is
  **never written** by any step here. Do not use any tool option that writes
  a loader, a parameter file, "erase all/IDB", or a full firmware update.
* **Plan B (`boot` partition) is the way forward.** Recovery stays original
  in plan B. If the hash is wrong, the loader restores `boot` by itself from
  `backup` (fact 4, seen once). If the hash is right and our kernel hangs,
  Android does not start: restore `ORIGINAL-boot.img` from loader mode.
* The loader area: sectors 0 … 0x1fff (4 MiB, starts with the `PARM`
  parameter block) were **read** on 2026-12-01 into
  `build/loader-area-0x0-0x2000.img`; the real IDB loader is not readable
  with rkflashtool. Never write this area.
* Storage note: the "NAND" is really an eMMC behind Rockchip's `rk29xxnand`
  wrapper (docs/formats.md §3). The loader and the tools below address it in
  the same partition units as `mtdparts` (512-byte sectors, relative to the
  firmware offset), so the offsets below are the mtdparts offsets.

| file | goes to | size |
|---|---|---|
| `out/kernel-uartN.img` | `kernel` partition, offset 0x4000, 0x4000 sectors | 8,388,608 (padded) |
| `out/ORIGINAL-kernel.img` | `kernel` partition (rollback) | 8,388,608 |
| `out/plan-b/boot-planB-uart2.img` | `boot` partition, offset 0x8000, 0x8000 sectors — **try first** | 16,777,216 |
| `out/plan-b/boot-planB-uart{1,3,0}.img` | `boot` partition, same place, only if uart2 is silent | 16,777,216 |
| `out/plan-b/ORIGINAL-boot.img` | `boot` partition (plan B rollback) | 16,777,216 |

All images are padded to the full partition size, so "read the partition
back and compare sha256 with `out/SHA256SUMS`" is a complete check.

## 1. Before the first write (mandatory pre-flight)

1. Check the images on the laptop: `cd ~/rk3188-box && bash tests/run-all.sh`
   and `python3 tools/rkimg.py verify-android out/plan-b/boot-planB-uart2.img`
   (must print `OK … rockchip id cabc742d…`).
2. Loader mode by the **reset button** (hold, power on; TESTED 2026-12-01),
   `lsusb | grep 2207` → `2207:310b`. This is the way back if the new kernel
   hangs, because then `adb reboot bootloader` is not available.
3. **Read back `boot`, `misc` and `backup` and compare BEFORE writing** (the
   state after the loader's restore is not verified):
   `boot` must be `c43cb88a…b856`; `misc` must be `bb9f8df6…` (all zero);
   `backup` must be `1496cd6e…c733`. If `boot` differs, do not write; keep
   the file and compare its first 9,043,968 bytes with `ORIGINAL-boot.img`
   (`cmp -n 9043968`) to see what the restore copied.

If step 2 does not work, stop: without loader mode there is no easy way back
from a hanging test kernel (see §5).

## Method A: write from Android with root ADB (vendor kernel) — UNTESTED

What you need: `adb` on the laptop (installed), the box on the LAN at
192.168.1.10:5555 with root adb (`id` → uid=0, seen on 2026-12-01).

```bash
adb connect 192.168.1.10:5555
adb -s 192.168.1.10:5555 shell cat /proc/mtd        # mtd1 must be: 00800000 00004000 "kernel"
adb -s 192.168.1.10:5555 shell ls -l /dev/block/mtdblock1
adb -s 192.168.1.10:5555 push out/kernel-uart2.img /data/local/tmp/k.img
adb -s 192.168.1.10:5555 shell dd if=/data/local/tmp/k.img of=/dev/block/mtdblock1 bs=16384
adb -s 192.168.1.10:5555 shell sync
# read back the whole partition and compare on the laptop
adb -s 192.168.1.10:5555 shell dd if=/dev/block/mtdblock1 of=/data/local/tmp/rb.img bs=16384 count=512
adb -s 192.168.1.10:5555 pull /data/local/tmp/rb.img build/rb-kernel.img
sha256sum build/rb-kernel.img out/kernel-uart2.img     # must be equal
adb -s 192.168.1.10:5555 shell rm /data/local/tmp/k.img /data/local/tmp/rb.img
adb -s 192.168.1.10:5555 shell sync
```

Then wait ~30 s (the `rknand_buffer` write-back thread flushes on its own
schedule) and reboot with the serial capture running.

What can go wrong: the rk29xxnand driver's write cache is not flushed before
power loss (→ sync, wait, then reboot by command, never by pulling power);
the read-back may come from the cache rather than the eMMC (so also verify
once more from loader mode with method B before trusting it).
Rollback: the same commands with `out/ORIGINAL-kernel.img` — but only while
Android still boots. If the test kernel boots (or hangs), Android is gone
until the kernel partition is restored with method B. **So method A never
replaces method B; it only avoids one trip into loader mode.**

## Method B: rkflashtool in loader (rockusb) mode — TESTED 2026-12-01 (p, r, w, b)

What you need: `rkflashtool` (v5.2 used on 2026-12-01; detects "RK3188").
On this laptop it works **without sudo**. A USB cable from the laptop to the
box's **OTG** port.

Commands as used on 2026-12-01 (reconstructed from the files they produced
and rkflashtool's own logs `build/*.err`; numbers are 512-byte sectors):

```bash
rkflashtool p                                         # parameter block (mtdparts)
rkflashtool r 0x4000 0x4000 > build/rb-before.img     # kernel, before: = ORIGINAL-kernel.img
rkflashtool w 0x4000 0x4000 < out/kernel-uart2.img    # test 1
rkflashtool r 0x4000 0x4000 > build/rb-after.img      # identical to kernel-uart2.img
rkflashtool b                                         # reboot -> old Android kernel
rkflashtool r 0x0 0x2000    > build/loader-area-0x0-0x2000.img   # first 4 MiB (PARM ...)
rkflashtool r 0x2000 0x2000   > build/pre-planB/misc.img
rkflashtool r 0x8000 0x8000   > build/pre-planB/boot.img
rkflashtool r 0x10000 0x10000 > build/pre-planB/recovery.img
rkflashtool r 0x20000 0x20000 > build/pre-planB/backup.img
rkflashtool r 0x480000 0x2000 > build/pre-planB/kpanic.img
rkflashtool w 0x8000 0x8000 < out/plan-b/boot-planB-uart2.img    # test 2 (OLD, bad id)
rkflashtool r 0x8000 0x8000 > build/rbB-after.img     # identical to the written file
rkflashtool b                                         # -> SHA ERROR!, recover, Android
```

Generic procedure (kernel partition shown; it is not used by the loader):

```bash
# box powered off, enter loader mode, then:
lsusb | grep 2207                       # expect 2207:310b
rkflashtool p | head -20           # prints the parameter block; mtdparts must
                                        # match data/cmdline.txt (kernel = 0x4000@0x4000)
# 1) read back BEFORE writing (pre-flight)
rkflashtool r 0x4000 0x4000 > build/rb-before.img
sha256sum build/rb-before.img           # must be b9ec1e5b...c293 (= out/ORIGINAL-kernel.img)
# 2) write the test kernel (offset 0x4000, 0x4000 sectors = 8 MiB)
rkflashtool w 0x4000 0x4000 < out/kernel-uart2.img
# 3) read back and compare
rkflashtool r 0x4000 0x4000 > build/rb-after.img
sha256sum build/rb-after.img out/kernel-uart2.img     # must be equal
# 4) start the serial capture, then reboot the box
rkflashtool b
```

rkflashtool also accepts partition names (`rkflashtool w kernel < file`);
the explicit numbers above are used so nothing depends on name parsing.
Double-check every command: **`w` writes; `r` reads.** Use only the
rkflashtool commands `p`, `r`, `w` and `b` in this procedure; never `e`
(erase), `P` (parameter write), any IDB/loader command, or a full-firmware
tool. Check `rkflashtool -h` of your version: command letters differ
slightly between versions.

Rollback (kernel partition back to the original):

```bash
rkflashtool w 0x4000 0x4000 < out/ORIGINAL-kernel.img
rkflashtool r 0x4000 0x4000 > build/rb-restored.img
sha256sum build/rb-restored.img          # must be b9ec1e5b...c293
rkflashtool b
```

What can go wrong: wrong offset/size typed (→ always copy from this page;
the read-back check catches it, and only the `kernel` partition range
0x4000–0x7fff may ever be written); the box falls out of loader mode
(→ re-enter, repeat; a half-written kernel partition only affects booting,
the loader stays intact); the tool does not detect the device (cable in the
wrong port, missing udev permission).

## Method C: rkdeveloptool — UNTESTED, not recommended for this box

`rkdeveloptool` targets newer Rockchip SoCs and the "usbplug" loader. With
the 2013 RK3188 loader it may or may not talk rockusb correctly. If used:
`rkdeveloptool ld`, `rkdeveloptool rl 0x4000 0x4000 rb.img`,
`rkdeveloptool wl 0x4000 out/kernel-uart2.img`, `rkdeveloptool rd`. Prefer
method B.

## Method D: Rockchip Windows tools (RKBatchTool / AndroidTool) — UNTESTED

AndroidTool (a.k.a. RKDevTool) in loader mode can write a single partition
image to "kernel" (tick only the kernel row, untick everything else,
**never** tick "Loader"/"Parameter" or "Erase"). No read-back comparison is
built in, so prefer method B.

## Plan B: boot partition — writing the FIXED image is UNTESTED

The old plan-B image (sha256 19ea3834…, AOSP id) was written once and
rejected (`SHA ERROR!`). The fixed one (Rockchip id) has not been written.

```bash
# 0) loader mode (reset button or adb reboot bootloader), lsusb shows 2207:310b
rkflashtool p | head -20                                 # mtdparts: boot = 0x8000@0x8000
# 1) state after the loader's automatic restore (NOT verified yet)
rkflashtool r 0x8000 0x8000   > build/rb-boot-before.img
rkflashtool r 0x2000 0x2000   > build/rb-misc-before.img
rkflashtool r 0x20000 0x20000 > build/rb-backup-before.img
sha256sum build/rb-boot-before.img     # must be c43cb88a...b856 (= out/plan-b/ORIGINAL-boot.img)
sha256sum build/rb-misc-before.img     # must be bb9f8df6... (all zero)
sha256sum build/rb-backup-before.img   # must be 1496cd6e...c733
python3 tools/rkimg.py verify-android out/plan-b/boot-planB-uart2.img   # OK, id cabc742d...
# 2) write, read back, compare
rkflashtool w 0x8000 0x8000 < out/plan-b/boot-planB-uart2.img
rkflashtool r 0x8000 0x8000 > build/rb-boot-after.img
sha256sum build/rb-boot-after.img out/plan-b/boot-planB-uart2.img       # must be equal
# 3) start the serial capture, then
rkflashtool b
# rollback (from loader mode, reset button):
rkflashtool w 0x8000 0x8000 < out/plan-b/ORIGINAL-boot.img
rkflashtool r 0x8000 0x8000 > build/rb-boot-restored.img
sha256sum build/rb-boot-restored.img   # must be c43cb88a...b856
rkflashtool b
```

Expected in the loader output with the fixed image: **no** `SHA ERROR!`,
then `Starting kernel...@0x60408000` (UNTESTED). If `SHA ERROR!` appears
again, the loader restores `boot` from `backup` by itself (seen once) and
Android comes back; send the log. In plan B Android does not boot any more
while our image is in `boot`, but **Android recovery still does** (separate
partition, own kernel and ramdisk) — UNTESTED as a way back.

## 5. If nothing works any more (worst case)

* The loader is never written, so loader mode should always remain
  reachable; the kernel/boot partitions are restored as above.
* If loader mode cannot be reached by button, the RK3188 **maskrom** mode
  can be forced by shorting the eMMC clock (or data0) to ground while
  powering on (board-specific; find the eMMC test points first). In maskrom
  a Rockchip loader binary must first be sent over USB (e.g. a
  `RK3188Loader(L)_V2.xx.bin` from a stock firmware for this board family,
  with `rkflashtool`'s companion `rkunpack`/`rkflashloader`, Rockchip's
  `upgrade_tool`, or AndroidTool). The IDB loader area itself is not backed up,
  **but** the `backup` partition dump (`_bk/backup.img`, an RKAF image)
  contains `RK3188Loader(L)_V1.28.bin` at offset 0x1000, 0x2f886 bytes,
  sha256 41913ae6a7cc0dea3ceedeb46d59b9b5070c0e28a33d7def57af11e96a1b11a0
  (starts with `BOOT`). Its version matches the running loader's
  `Boot ver: 2013-11-21#1.28` by number only; that it is the same binary as
  the installed one is UNVERIFIED, and it has never been used. After that, the partitions can be restored from the
  `_bk/` backups (only the `_bk/` copies; the top-level `*.img` files in the
  backup folder are empty).
* Partitions and their backups: misc 0x2000@0x2000, kernel 0x4000@0x4000,
  boot 0x8000@0x8000, recovery 0x10000@0x10000, backup 0x20000@0x20000,
  kpanic 0x2000@0x480000, system 0x100000@0x482000 (cache/userdata/user are
  not backed up: user data would be lost in a full restore).
