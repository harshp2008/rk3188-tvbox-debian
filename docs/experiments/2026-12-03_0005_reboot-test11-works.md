# Experiment: test 11 plain `reboot`: the box comes back by itself

**Result: soft reboot works.** With the eMMC de-initialised before the reset
(patch 0017: CMD0 `0xF0F0F0F0` + 1-bit + RST_n/PWREN pulse), followed by the
CPU 1–3 power-off and the vendor loader's SRAM reset (DDR self-refresh, PLLs slow,
SND), the boot ROM loaded the loader **on its first attempt**: **1** `RK310B`
frame after `S5`, then `DDR Version … In / SRX`, the loader, and Linux
`6.18.66-kiui-test11`. No power cut (no `0x00`/`0xFF` bytes in the sequence),
Debian `running`, 4 CPUs.

| | |
|---|---|
| Date | 2026-12-03, ≈ 00:05–00:07 IST |
| Kernel | `6.18.66-kiui-test11` (flashed at 00:04), `restart_mode` 4, `restart_cpus_off` 1, `restart_emmc_reset` 1 |
| Command | `systemctl reboot` over ssh |
| Serial | `data/serial-test16-test11kernel-uart2.log`, reboot section from byte 44,103 (recorder still running) |
| Revert point | `5ccfcb6`; prompt's named point `b0d0b5a` |

## Log, in order

| line | value |
|---|---|
| M0 | `CTRL 00000010 PWREN 00000001 CLKENA 00000001 CTYPE 00010000 STATUS 00008906 RINTSTS 00000000 RST_n 00000001` (card clock on, so M1 skipped) |
| M2 | `CMD0 arg f0f0f0f0 (GO_PRE_IDLE): start taken yes, RINTSTS 00000004 (CD 1, HLE 0) after 1 ms, STATUS 00008906` |
| M3 | `CTYPE 00000000 BLKSIZ 512 BYTCNT 512 INTMASK 00000000` |
| M4 / M5 | PWREN/RST_n low 5 ms (read 0/0), then 1/1, CTYPE 0 |
| P1–P3 | CPUs 1–3 `remove_cpu -> 0`, `PMU_PWRDN_CON 0000000e` |
| A, G1–G4 | as in test 10 |
| after G4 | `S5` + **1 × `\xd2RK310B\xd2`** + `DDR Version 1.04 20130517 / In / SRX / DDR3 / …` → `Boot ver: 2013-11-21#1.28` → `start_linux=====72066` → `Starting kernel...@0x60408000` → `Linux version 6.18.66-kiui-test11` |
| box | ssh back; `uptime` 0 min; `systemctl is-system-running` = `running`; `nproc` 4 |

## Cause, in one line

After the vendor loader boots Linux, the eMMC is left in 8-bit mode. Linux never
touches it (node disabled), and on a warm reset the boot ROM cannot read the IDB
from a card in that state. It needs the eMMC returned to its reset state, which is
what the vendor loader does before its own reset (FlashBoot 0xe148). With that
missing, SND stopped the ROM after 24 attempts and FST left it retrying forever.

## What is and is not isolated

* Proven: test 11 (eMMC de-init + CPUs off + loader SRAM reset) comes back; the
  same box with the eMMC pulse alone (live test, test 10) did not.
* Not isolated: whether CMD0 pre-idle alone suffices, and whether the CPU
  power-off and the DDR self-refresh are still needed. The switches allow that
  without a flash (`restart_cpus_off`, `restart_mode`), one variable per reboot.
* One run only; repeat runs will show whether it is reliable.

## Repeat runs (2026-12-03, ≈ 00:10–00:17 IST)

Five consecutive `systemctl reboot` over ssh, 20 s apart, same settings, same log:

| run | M2 | frames after S5 | SRX | power-cut byte | reboot → Linux (s, incl. 5 s polling) | box after |
|---|---|---|---|---|---|---|
| 1 | CD 1, 1 ms | 1 | yes | no | 58 | test11, running, 4 CPUs |
| 2 | CD 1, 1 ms | 1 | yes | no | 58 | same |
| 3 | CD 1, 1 ms | 1 | yes | no | 57 | same |
| 4 | CD 1, 1 ms | 1 | yes | no | 57 | same |
| 5 | CD 1, 1 ms | 1 | yes | no | 57 | same |

Counting the first run: **6 of 6** soft reboots came back by themselves, each
through the ROM on its first attempt.

## Reduction: which parts are needed (2026-12-03, ≈ 00:20–00:30 IST, no flash)

Module parameters return to their defaults at each boot, so each run set them
over ssh (`echo 0 >> /sys/module/clk_rk3188/parameters/…`) right before
`systemctl reboot`. Settings were read back before each run.

| step | restart_cpus_off | restart_mode | restart_emmc_reset | runs | frames | result |
|---|---|---|---|---|---|---|
| test 11 defaults | 1 | 4 (loader SRAM reset, DDR self-refresh) | 1 | 6 | 1 each | 6/6 back |
| 1 | **0** (CPUs 1–3 stay powered) | 4 | 1 | 3 | 1 each | **3/3 back** |
| 2 | 0 | **0** (plain mainline: GLB_SRST_FST 0xfdb9 only; `E1 … CRU+0x100 = 0000fdb9` ×3) | 1 | 3 | 1 each | **3/3 back** |
| reference (test 10 live, 2026-12-02) | 1 | 0 | – (patch absent) | 1 | 17,607+ in 30 min | never booted |

M2 `CD 1` every run; `SRX` every run, also after FST (the PMU and thus
PMU_SYS_REG2 survive FST too, and the DDR blob's SRX path coped with DDR that
was not in self-refresh); no power-cut bytes; test 11, Debian running, 4 CPUs after each.

**Conclusion: the eMMC de-init (CMD0 0xF0F0F0F0 + 1-bit + RST_n/PWREN pulse)
is the fix by itself.** The CPU power-off (test 9) and the loader's SRAM reset
with DDR self-refresh (test 10) are not needed. The plain mainline FST reset is
enough once the eMMC is reset. Not tested: the reverse control (defaults with
`restart_emmc_reset=0`), which the 2026-12-02 runs already cover (five SND
setups stuck at 24 frames, FST looping) and which would cost a power cycle.

Possible clean-up for a later build: keep patch 0017's eMMC de-init, make
`restart_mode` 0 the default (mainline path), and drop or keep off the
test-9/10 machinery (CPU hotplug offlining, SRAM routine).

## Test 12 built (2026-12-03, not flashed)

Patch 0018: `restart_mode` default 0 (mainline GLB_SRST_FST), `restart_cpus_off`
default 0; the eMMC de-init (patch 0017) stays on. The test-9/10 code is kept as
opt-in switches, not deleted (smaller diff). Config: `CONFIG_HOTPLUG_CPU` off
again, so the test-12 config equals test 8's apart from `LOCALVERSION`.

| check | result |
|---|---|
| compile W=1, build | 0 warnings, 0 config mismatches |
| zImage | 6,389,472 B, sha256 `8b84cae75573d8180f5d5372b9e843e94f6dccd5b646802ecdd488f837483977` |
| **`out/test12/plan-b/boot-planB-uart2.img`** | sha256 **`143683377a6d49eefcffb93dfff4c722215a39dade269bef84ee3578387601be`**, Rockchip id **`e07abfa3ff361d2bea5f9091e1e7a6f35f41d73c`** |
| uart0/1/3 | `2b211bd0…eb52`, `0b07f3ee…9e8b`, `b7c0e349…77b7` |
| tests | ALL CHECKS PASSED, 198 tests, 5 skipped; new `tests/test_test12.py`; older tests now skip lines a later patch replaces |

## `reboot loader` from test 11 (2026-12-03 00:43, before flashing test 12)

`systemctl reboot --reboot-argument=loader` (plain `systemctl reboot loader`
is refused: "Too many arguments"). Log (`data/serial-test16-test11kernel-uart2.log`):
* `PMU_SYS_REG0 5242c301` (reboot-mode flag), M2 `CD 1`, `reboot: Restarting system with command 'loader'`;
* ROM → `DDR Version … SRX` → loader banner → **`Set g_BootRockusb=TRUE`** → `Boot ver` → **`UsbBoot,71669`**, then nothing.

With the reset button the loader goes on: `UsbBoot` → `UsbHook` → `powerOn` →
`UsbConnected`. Here it stops at `UsbBoot`. The laptop saw only the Linux
gadget's disconnect (00:43:02) and no 2207:310b in 2+ minutes. The warm-reset
path is fine; the **loader's USB device bring-up hangs**. Likely cause, by
analogy with the eMMC: the OTG controller/PHY state Linux leaves, which survives the
reset. Before its own reset the loader (0x1278 → 0x111c) pulses CRU_SOFTRST_CON4
USB bits (`0x00e000e0` → `0x00e00000`), writes GRF `0x40000`, and soft-disconnects
the OTG core (`[0x10180804] |= 2`, DCTL.SftDiscon). Our restart path does none
of that. Not fixed here; the box needed the reset button to reach loader mode.

## Test 12 flashed and checked (2026-12-03 ≈ 00:50–00:55 IST)

Loader mode by the reset button (after the `reboot loader` hang above). `lsusb`
2207:310b, loader printing `UsbConnected`. `boot` read back `443838ba…1b79` (test
11) → `build/pre-test12-boot.img`; test-12 image written (`Done!`); read back
`143683377a6d49eefcffb93dfff4c722215a39dade269bef84ee3578387601be` →
`build/rb-test12-after.img` = image ✓; `rkflashtool b`.

Box: `6.18.66-kiui-test12`, Debian `running`, 4 CPUs; switches `restart_mode` 0,
`restart_cpus_off` 0, `restart_emmc_reset` 1. One plain `systemctl reboot` with the
defaults: M2 `CD 1`, 1 ROM frame, `SRX`, back on test 12 in 58 s, no power cut.

## Test 13 built (2026-12-03, not flashed): OTG reset for `reboot loader`

Patch 0019, in restart-prepare before the eMMC de-init (the loader's order, FlashBoot 0x1278):
* U0: log UOC0_CON2 (GRF+0x114), CRU_SOFTRST_CON4, OTG DCTL;
* UOC0_CON2 = `0x00040000` (SOFT_CON_SEL = 0), 1.1 ms;
* CRU_SOFTRST_CON4 = `0x00e000e0` (SRST_USBOTG0 69, SRST_USBPHY0 70, SRST_OTGC0 71), 1 ms (U1);
* `0x00e00000`, 100 µs;
* DCTL (0x10180804) |= 2, 150 ms (U2).

Not copied: the loader's USB-device driver de-init (0xc470) and its interrupt-off
step; the host port is untouched (the loader does not reset it either). Switch
`restart_usb_reset` (default 1). Config = test 12 + name.

| check | result |
|---|---|
| compile W=1, build | 0 warnings, 0 config mismatches |
| zImage | 6,389,616 B, sha256 `7381b802275b77570a1c33af0ebe754b8f78efa8718ae2b6915fc31b5b7381ee` |
| **`out/test13/plan-b/boot-planB-uart2.img`** | sha256 **`146880a5252e5bf424db66415985c50051a64b8d85d227b1682914ec91889bf3`**, Rockchip id **`642a37d6e53f79cf3e63b080df86cd0326ad9a34`** |
| uart0/1/3 | `c6352879…7a9a`, `8c64eabc…546b`, `55b8068c…5aa9` |
| tests | ALL CHECKS PASSED, 204 tests, 5 skipped; new `tests/test_test13.py` |

## Test 13 flashed and checked (2026-12-03)

Halted test 12 cleanly; loader mode by the reset button; `boot` read back
`14368337…01be` (test 12) → `build/pre-test13-boot.img`; test-13 image written
(`Done!`), read back `146880a5252e5bf424db66415985c50051a64b8d85d227b1682914ec91889bf3`
→ `build/rb-test13-after.img` = image ✓; `rkflashtool b` → `6.18.66-kiui-test13`,
Debian running, switches `0 0 1 1`.

**`systemctl reboot --reboot-argument=loader`: works.**
* U0 `UOC0_CON2 00000da8, CRU_SOFTRST_CON4 00000000, DCTL 0000002f`;
* U1 `CRU_SOFTRST_CON4 000000e0` (resets asserted; SOFT_CON_SEL was already 0);
* U2 resets released, `DCTL 00000000` after the core reset, 150 ms;
* M2 `CD 1`; `Restarting system with command 'loader'`;
* loader: `SRX`, `Set g_BootRockusb=TRUE`, `UsbBoot,71659`, **`UsbHook,724561`,
  `powerOn,825067`, `UsbConnected`**; laptop `lsusb`: 2207:310b.

`rkflashtool b` from there → test 13 back. Then two plain reboots: both back
by themselves, 1 ROM frame, SRX, 58 s / 54 s.

So the second piece Linux has to undo before a reset is the OTG controller/PHY
state; with both de-inits (eMMC + OTG), plain reboot and `reboot loader` work, and
loader mode no longer needs the reset button.
