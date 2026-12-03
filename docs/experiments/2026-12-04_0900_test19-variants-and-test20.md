# Experiment: after the power-cycle: override check, test-19 variants 2 and 3, test 20 built

**Result:** override PASS both ways; **variant 2 (controller interrupts off before the CMD0) gives `CD 1`
after 1 ms on 3 of 3 reboots**; variant 3 gives `CD 0` (irq +1) as variant 0 does. Test 20 makes variant 2 the
default and refuses the controller-reset variants. Built, **NOT flashed**.

| | |
|---|---|
| Date | 2026-12-03, ≈ 11:00–11:45 IST (after the user's power-cycle out of Mask ROM) |
| Box | test 19 (`40c1315f…0580`), root `/dev/mmcblk1p10`, pen drive plugged in again (`/dev/sda`) |
| Serial | `data/serial-test22-test19kernel-uart2.log` |
| Test 20 image | `out/test20/plan-b/boot-planB-uart2.img`, sha256 `6bba3d04f0bafd3af0c3d4dcaa2418313dcb25f5ad5b996e2cf007801b686cc6`, Rockchip id `d22ffb9d9602735ac7ca93e6536238c7c1aabe0e` |
| Revert point | kernel `b0d0b5a`; rollback test 19 `40c1315f…0580` or test 18 `d5991a68…ebfc` |

## Job 1 step 5: pen drive back, override

| step | result |
|---|---|
| after the power-cycle | test 19, `root=emmc dev=/dev/mmcblk1p10`, `/dev/sda` present, running |
| `touch /rk3188-boot-from-pen` on the pen, reboot | ssh after 57 s; `/` = `/dev/sda`, `root=pen`, `mmcblk1p10` not mounted: **PASS** |
| `rm` it, reboot | ssh after 62 s (shutdown from the pen root); `/` = `/dev/mmcblk1p10`, `root=emmc`, running; 16.3 s kernel + 10.1 s userspace: **PASS** |
| plain reboot, pen plugged, eMMC → eMMC (the matching figure) | ssh after **61 s**; **15.6 s kernel + 10.3 s userspace = 25.9 s** |

Boot time, pen plugged vs unplugged: kernel 15.6–16.3 s vs 20.5 s (+≈ 4.7 s, the 5 s look), total 25.9–26.4 s vs
31.1 s. ssh time after the reboot command: plugged 57–62 s (3 reboots), unplugged 52 s (1 reboot). The ssh figure
includes the shutdown and does not follow the boot time: the shutdown varies by several seconds between runs
(see run 3 below), so the kernel time is the clean comparison.

## Job 2: variants 2 and 3 (one per reboot; 1 and 4 never run again)

| reboot | variant | M2 | dw_mmc irq 37 during the CMD0 | ROM frames | ssh |
|---|---|---|---|---|---|
| 3 × variant 0 (override test + plain) | 0 | `CD 0` after 100 ms | **+1** each | 1 | 57–62 s |
| 1 | **2** | **`CD 1` after 1 ms**, RINTSTS `00000004` | +0 | 1 | 47 s |
| 2 | **2** | **`CD 1` after 1 ms** | +0 | 1 | 61 s |
| 3 | **2** | **`CD 1` after 1 ms** | +0 | 1 | 149 s (*) |
| 1 | 3 | `CD 0` after 100 ms (clock off/update/on/update all taken, CLKENA 1, no HLE) | **+1** | 1 | 49 s |

`M1v interrupts off: INTMASK 00000000 CTRL 00000000` (or `00000020`, the DMA-enable bit left as it was).

(*) Run 3's slow ssh is a userspace shutdown stall, not the eMMC: the journal of that boot shows a root
login on the USB gadget console (`serial-getty@ttyGS0`, session c1) ignoring SIGTERM until systemd's 90 s
stop timeout (`State 'stop-sigterm' timed out. Killing.` at 139 s), then the normal reboot; 1 ROM frame,
27.1 s boot. The same stop-job wait explains the 117 s loader entry noted in test 17.

## Root cause (complete)

* `CD 0` = dw_mmc's interrupt handler, still registered at restart-prepare time with the controller's
  interrupts on (INTMASK `0000b7cf`/`0000b7ff` incl. CMD_DONE, CTRL int_enable), takes the CMD0's
  command-done interrupt and clears RINTSTS before the hook's poll (irq +1, 4 of 4 with variant 0, 1 of 1 with 3).
  Switching the controller's interrupts off first leaves the raw bit for the poll: `CD 1` in 1 ms, irq +0 (3 of 3).
* PWREN (test 18) and the card clock handling (variant 3) do not matter.
* The CMD0 has always completed since test 14, and it is the step that resets the card for the ROM: without
  it (test-19 variant 1: controller reset, CMD0 never sent) the reboot failed into Mask ROM.

## Test 20 (built, NOT flashed)

Patch 0027 on top of 0026: `restart_emmc_variant` default **2** (interrupts off before the CMD0); 0 (test 18)
and 3 (checked clock updates, diagnostic) stay selectable; the controller reset (old 1 and 4) is removed, and any
other value is logged as refused and runs 2. M0x/M2x logging stays. Nothing else changes; the guards
0020/0023/0025 are byte-identical to test 18.

Checks: build 0 warnings; config = test 19 except the name; DTBs identical; 27 patches apply to pristine
6.18.66 byte-identically (`build/pristine-patch-check-t20/`); **301 tests OK** (5 skipped as before; new
`tests/test_test20.py`; `test_test11` accepts the new os-release wording). Protected eMMC areas on test 19:
loader `32148783…`, misc `bb9f8df6…`, backup `1496cd6e…`, system `1c3764e5…` (= backup), boot `40c1315f…` (= test 19).

Expected on the box after flashing: every reboot `M1v interrupts off`, `M2 … (CD 1, HLE 0) after 1 ms`, `M2x … (+0)`,
1 ROM frame; `reboot loader` works; override unchanged.
