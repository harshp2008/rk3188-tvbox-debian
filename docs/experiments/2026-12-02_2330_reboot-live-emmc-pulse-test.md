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
