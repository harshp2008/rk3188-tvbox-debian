# Experiment: live test, restart_mode 0 (mainline FST) on test 10 (no flash)

**Result: different from every SND run, but no boot.** After the FST write the
boot ROM keeps retrying at about **10 frames/s**: **17,607** `RK310B` frames in
30 min (21:32 → 22:02), still running, no `DDR Version`. `lsusb` meanwhile:
`2207:310b … RK3188 in Mask ROM mode`. It did not come back by itself in
30 min; a power cycle is needed.

| | |
|---|---|
| Date | 2026-12-02, ≈ 21:32–22:03 IST |
| Prompt | CC-eth-reboot-mode0-test (Opus 5.5, low) |
| Kernel | `6.18.66-kiui-test10` after a power cycle; nothing flashed |
| Settings | `restart_mode` 0 (read back `0`), `restart_cpus_off` 1 (default after power cycle), CPUs online `0-3` before reboot |
| Revert point | `2dd2121`; prompt's named point `b0d0b5a` |
| Serial | test-13 recorder stopped (file 45,188 B, ends with the power-cycle boot); new `cat /dev/ttyUSB0 >> data/serial-test14-test10kernel-uart2.log` (still running) |

## Log

`E1 next, back to back: CRU+0x100 = 0000fdb9, then the reset.` then
`\xd2RK310B\xd2` frames without a break: 5,634 at 21:42, 11,623 at 21:52,
17,607 at 22:02 (file 151,751 B, still growing). No `S` marker (mode 0 has no
DDR step) and no other byte between frames.

## What it shows

| reset | frames | ROM state | outcome |
|---|---|---|---|
| SND, 4 setups (tests 9, 10, live 1, live 2) | **24**, then silence | no USB device (test 9) | stuck |
| **FST (this)** | **17,607+ in 30 min**, ~10/s | **Mask ROM on USB** | still retrying, no boot in 30 min |
| test 2: loader SND from rockusb | 7,423, then boot with SRX | – | came back |
| test 4: mainline FST (test-4 kernel) | 2,840, then boot | – | came back (a power cut before the boot cannot be excluded) |

* SND vs FST decides whether the ROM keeps retrying (FST) or stops after 24 (SND).
* With FST, the ROM is in its normal "no bootable medium" loop (Mask ROM USB
  enumerates) and does not find the eMMC loader, at least for 30 min. Test 4's
  2,840-frame recovery is not reproduced here (≈ 5 min at this rate).
* Common to every failing Linux reset, FST or SND: **the ROM cannot boot from
  the eMMC**, which Linux never touches here (eMMC node disabled). Next things to
  examine: eMMC pin mux/GRF and the eMMC device state the loader leaves after
  its last read, versus what the ROM needs. Also compare test 4's kernel/DT
  with test 10's (USB PHY, GRF writes, EMAC pins).
