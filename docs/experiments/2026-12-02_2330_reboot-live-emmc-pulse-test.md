# Experiment: live test, eMMC RST_n + PWREN pulse before reboot (test 10, no flash)

**Result: negative.** After the loader-style eMMC pulse, `reboot` (restart_mode 4)
gave `S5`, then exactly **24** ROM `RK310B` frames, then silence (no USB
device). Power cycle needed. The 5th identical 24-frame stop.

| | |
|---|---|
| Date | 2026-12-02, ≈ 23:28–23:34 IST |
| Kernel | `6.18.66-kiui-test10`, up 54 min after the last power cycle; `restart_mode` 4, `restart_cpus_off` 1; nothing flashed |
| Revert point | `b1576e0`; prompt's named point `b0d0b5a` |
| Serial | test-14 recorder stopped (file 353,992 B: the mode-0 run, then the power-cycle boot); new `cat /dev/ttyUSB0 >> data/serial-test15-test10kernel-uart2.log` (still running) |

## Readings (eMMC dw_mmc controller 0x1021c000, before touching it)

| reg | value | meaning |
|---|---|---|
| CTRL +0x00 | `0x00000010` | |
| PWREN +0x04 | `0x00000001` | card power enable on |
| **CTYPE +0x18** | **`0x00010000`** | **8-bit bus**: the loader left the card in 8-bit mode |
| STATUS +0x48 | `0x00008906` | controller idle |
| RST_n +0x78 | `0x00000001` | |

No bus error: hclk_emmc is on (`clk_ignore_unused`).

## Steps

1. PWREN = 0, RST_n = 0 (read back 0/0), `sleep 1` (loader: 5 ms), PWREN = 1,
   RST_n = 1 (read back 1/1). No kernel messages; the system kept running.
2. `systemctl reboot`. Log: P0–P3, A0–A1, G1–G4, `S5`, **24 frames**, nothing
   more (10,945 B, static from 23:31:58); `lsusb`: no 2207 device.

## What it means

* The pulse alone does not give the ROM a readable eMMC. Either this board's
  eMMC ignores RST_n (EXT_CSD RST_n_FUNCTION not enabled; the default is off) and
  PWREN is not wired to its supply, or the pulse is not the missing part.
* Still missing from the loader's pre-reset sequence: the partition switch
  (op 14) and **CMD0 `0xF0F0F0F0`** (GO_PRE_IDLE, a reset every eMMC obeys)
  with the controller set back to 1-bit (CTYPE = 0). The card is at 8-bit now.
* Next: send CMD0 pre-idle through the controller. Live with devmem (CMDARG
  +0x28 = `0xF0F0F0F0`, CMD +0x2c with start + send-init bits) is possible but
  fiddly. Done properly, it is a small kernel change (test 11), which would also
  add the partition switch the loader does.

## Five 24-frame stops

test 9; test 10; live core resets released; live CPUs powered; live eMMC pulse.
FST (live mode 0): endless frames, Mask ROM on USB, no boot.

## Test 11 built (≈ 23:35 IST, not flashed)

Patch 0017 (clk-rk3188): in the restart-prepare handler, after `device_shutdown()` and before the
CPUs go offline, the loader's eMMC de-init:
1. M0: dump the controller registers.
2. M1: enable the card clock if it is off.
3. M2: CMD0 with arg `0xF0F0F0F0` (start + use_hold + send_initialization + wait_prvdata), wait up to 100 ms for command-done.
4. M3: CTYPE = 0 (1-bit), BLKSIZ = BYTCNT = 512, INTMASK = 0.
5. M4: PWREN + RST_n low 5 ms.
6. M5: back high, 1 ms.

Then, unchanged: CPUs 1–3 off, the loader SRAM reset (mode 4). Switch
`restart_emmc_reset` (default 1). Config: only `-kiui-test11`.

| check | result |
|---|---|
| compile W=1 / build 23:33–23:36 | 0 warnings, 0 config mismatches |
| zImage | 6,397,768 B, sha256 `955565f46afa7f7764b13edd4bc48e78d9ae69a2b414dc541a7565ce230e66eb` |
| **`out/test11/plan-b/boot-planB-uart2.img`** | sha256 **`443838baa83b9856ef3da352ff115225506a748ef1910877bdee578885391b79`**, Rockchip id **`5a84611ffd0934cc8d2cddf460fd3b6506d48ceb`** |
| uart0/1/3 | `afdc5ad0…d619`, `54d3e56f…cd35`, `6c52654a…960e` |
| tests | ALL CHECKS PASSED, 193 tests, 4 skipped; new `tests/test_test11.py` |

Expected on `reboot`: P0, then M0 (CTYPE 00010000), **M2 with `CD 1`**, M3
(CTYPE 00000000), M4, M5, P1–P3, A, G1–G4, `S5`, then ROM frames. **More than
24** (ideally ending in `DDR Version … SRX` and a boot) means the eMMC state was
the cause. If M2 shows `start taken NO` or `CD 0`, the command did not reach the
card; send the log.

## Test 11 flashed (2026-12-03 ≈ 00:00–00:07 IST)

Serial: `data/serial-test16-test11kernel-uart2.log` (recorder `cat /dev/ttyUSB0 >>`, still running).

1. Test 10 halted cleanly over ssh (`sync; systemctl poweroff` → `Power off not
   available: System halted instead`); Harsh: power off, reset held ~5 s through power-on.
2. Loader mode: `lsusb` `2207:310b` (lsusb names it "Mask ROM", but the serial
   log shows the loader: banner, `RECOVERY key is pressed`, `UsbBoot`, `UsbConnected`).
3. `rkflashtool r 0x8000 0x8000 > build/pre-test11-boot.img`: 16,777,216 B,
   sha256 `bb5bcbb3…d4ad` = test 10 ✓.
4. `rkflashtool w 0x8000 0x8000 < out/test11/plan-b/boot-planB-uart2.img`: `Done!`, rc 0.
5. `rkflashtool r 0x8000 0x8000 > build/rb-test11-after.img`: sha256
   `443838baa83b9856ef3da352ff115225506a748ef1910877bdee578885391b79` = the image ✓.
6. `rkflashtool b`: Linux `6.18.66-kiui-test11` boots. dmesg: `test-11: eMMC
   de-init before reboot on, … (CTYPE 00010000)`; Debian `running`, `/` on
   `/dev/sda`; `restart_mode` 4, `restart_cpus_off` 1, `restart_emmc_reset` 1.

**Reference point:** the loader's own warm reset (`rkflashtool b` from rockusb)
got through the boot ROM after **1** frame this time, with `SRX` (warm: PMU
kept). Test 2 needed 7,423 frames for the same reset.

Not yet done: the reboot test on test 11 (plain `reboot`, count frames after `S5`, check M2 `CD 1`).
