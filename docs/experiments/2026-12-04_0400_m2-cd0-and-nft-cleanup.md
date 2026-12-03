# Experiment: why M2 says `CD 0` at reboot, and the stray `/root/nftables.conf.new`

**Result:** `CD 0` is explained and is harmless for now. No fix is needed to keep the box working. A
one-line hardening (test 18) is described below; it is **not built**. The nft file was an unused, byte-identical
copy and has been **deleted** from the eMMC root. The pen drive has the same copy, left unchanged.

| | |
|---|---|
| Date | 2026-12-03 (box on test 17, root `/dev/mmcblk1p10`) |
| Flash | none |
| eMMC writes | one file deleted inside `emmcroot` (`/root/nftables.conf.new`); nothing else |
| Pen drive | mounted `ro,noload` for one read, then unmounted; nothing written |
| Revert point | kernel `b0d0b5a`; this experiment changed no code |

## A. M2 `CD 0`

### Evidence from all reboots so far

ROM frames counted after each `reboot: Restarting system` in the serial logs:

| log | kernel | reboots | M2 | ROM frames |
|---|---|---|---|---|
| `serial-test16-test11kernel-uart2.log` | tests 11–13 (eMMC node disabled) | 18 | `CD 1` after 1 ms, every time | 1 each |
| `serial-test17-test14kernel-uart2.log` | test 14 | 3 | `CD 0` after 100 ms | 1 each |
| `serial-test18-test15kernel-uart2.log` | test 15 | 3 | `CD 0` | 1 each |
| `serial-test19-test16kernel-uart2.log` | test 16 | 3 | `CD 0` | 1 each |
| `serial-test20-test17kernel-uart2.log` | test 17 (root on eMMC) | 4 | `CD 0` | 1 each |

So 13 of 13 reboots with `CD 0` (plain and `loader`) came back on the first ROM attempt. That includes
4 reboots with the root on the eMMC.

### M0 registers, before and after dw_mmc took over the controller

| | tests 11–13 | tests 14–17 |
|---|---|---|
| PWREN / CLKENA | 1 / 1 | **0 / 0** |
| CTYPE | `0x10000` (the loader's 8-bit) | 0 (1-bit) |
| STATUS response index (bits 16:11) | 17 (loader's READ_SINGLE_BLOCK) | **5 (CMD5 SLEEP_AWAKE)** (test 14: 63, card never initialised) |
| STATUS cmd FSM (bits 7:4) | idle | idle |

### Why CD is 0

The restart-prepare hook (0017) runs after `device_shutdown()`. By then the mmc core has already shut
the card down (`_mmc_suspend(…, MMC_POWEROFF_SHUTDOWN)`, `drivers/mmc/core/mmc.c:2137`):

1. `_mmc_flush_cache()`: nothing to do (EXT_CSD `CACHE_CTRL` [33] = 0).
2. No power-off notification (EXT_CSD_REV [192] = 5, eMMC 4.41; `POWER_OFF_NOTIFICATION` [34] = 0).
   The card supports sleep (`S_A_TIMEOUT` [217] = 0x17), so the core sends **CMD5 sleep**. The response
   index 5 in STATUS matches this.
3. `mmc_power_off()` → dw_mmc `set_ios(MMC_POWER_OFF)` (`dw_mmc.c:1537`): card clock off (CLKENA 0),
   no vmmc to switch, **PWREN bit cleared**.

0017's M1 turns the card clock back on, but it leaves PWREN at 0 until M5. The controller takes the CMD0
(start bit cleared), the command state machine is idle again, and command-done never arrives. Of the
registers that differ between the two cases, only PWREN plausibly matters for a no-response CMD0:
CLKENA has been re-enabled, and CTYPE does not matter for CMD0. The most likely cause is that the dw_mmc
CIU does not run a command for a slot whose PWREN bit is 0. **Not proven:** the dw_mmc databook is not on
the laptop, and the only test is a new build (below).

Ruled out:
* gated clocks: M0g shows `sclk_emmc`/`hclk_emmc` on in tests 15–17 (0021 ungates them in test 14);
* a card still busy: STATUS `data_busy` (bit 9) = 0;
* a card without power: see below.

### Does it matter? Live read-only checks on test 17

| check | value | meaning |
|---|---|---|
| `regulator_summary` | only `10214000.mmc-vmmc` (SD slot); none for `1021c000.mmc` | the eMMC supply is not switched by Linux |
| `pinctrl … pinmux-pins` | gpio0-24/26/27 = `emmc-clk`, `emmc-cmd`, `emmc-rst`; no PWREN pin | PWREN is an internal flag only on this board; the card stays powered |
| EXT_CSD [162] `RST_n_FUNCTION` | `01` | the card honours the RST_n pin (permanent setting) |
| EXT_CSD [179] `PARTITION_CONFIG` | `08` | boot0 enabled for boot; a reset keeps it |
| `/sys/module/clk_rk3188/parameters/restart_emmc_reset` | 1 | de-init on (default) |
| `1021c000.mmc/power/runtime_status` | `suspended` | the controller's AHB clock is gated now, so its registers were **not** read live (a read of a gated AHB slave can hang the bus; this is why 0021 exists) |
| `debugfs mmc1/ios` | 8-bit, HS, 37.5 MHz requested (31.8 MHz actual), power on | normal |

What the eMMC looks like when the warm reset fires (tests 14–17):
* All I/O is finished. systemd has remounted `/` read-only, `mmc_blk_shutdown` has quiesced the queue,
  and the card is in Sleep, so a missing CMD0 cannot affect data.
* M4 pulls RST_n low for 5 ms on a pin that is now muxed to the controller (`emmc-rst`). With
  RST_n_FUNCTION = 1, this is a hardware reset from any state, Sleep included. The card ends up in
  pre-idle with the boot configuration kept. GO_PRE_IDLE would have left it in the same state.
* The boot ROM's own init starts with CMD0, which the eMMC spec accepts from Sleep too.

So the de-init still does useful work, but under dw_mmc the work is now done by **M4 (RST_n pulse)**,
not by M2. M3's controller registers are reset by the global reset anyway.

The 2026-12-02 live test (test 10) does not contradict this. There an RST_n pulse alone did **not**
help: 24 frames. At that time the eMMC node was disabled, so Linux never muxed gpio0-27 to `emmc-rst`.
Its mux then was not recorded and cannot be reconstructed now. The likely reading is that the pulse never
reached the card, and the card was also still awake in the loader's 8-bit transfer state. Since test 14
the card arrives asleep, in 1-bit mode, with RST_n muxed.

**Can CD 0 leave the eMMC in a state the ROM cannot read?** Only if the RST_n pulse also failed (pin mux
lost or the card ignoring RST_n) **and** the ROM's own CMD0 did not reset the card. Neither has been seen.
The risk is that the reset path depends on a single mechanism (RST_n). If RST_n failed, the symptom would
be the old one: many ROM frames, not data loss. The way out is the same as before: a power cycle, or the
pen-drive and rockusb paths.

### Possible hardening (test 18, NOT built)

In `rk3188_emmc_deinit()` (0017), after M1 and before the CMD0:

```c
if (!(readl(kiui_emmc + 0x04) & 1)) {		/* dw_mmc's power-off cleared PWREN */
	writel(1, kiui_emmc + 0x04);
	mdelay(1);
	kiui_log("M1p PWREN was 0: set to 1 for the CMD0");
}
```

Expected effect: M2 is back to `CD 1` after about 1 ms, so CMD0 and RST_n are two independent resets
again. If it still shows `CD 0`, the cause is something else (for example the card holding CMD while
asleep), and the next thing to try is CMD5 awake before the CMD0. Cost: one build plus one flash, with
read-backs, a plain reboot and `reboot loader`. Nothing else changes, and the revert is test 17.
Recommendation: not urgent. Fold it into the next build that is needed anyway.

## B. `/root/nftables.conf.new`

| check | result |
|---|---|
| eMMC root: `/root/nftables.conf.new` vs `/etc/nftables.conf` | both 757 bytes, sha256 `2b9f289b…b913`, `diff` empty. The `.new` file is dated 2026-12-01 15:02:10, ten seconds before `/etc/nftables.conf` (15:02:20). It was the staging copy of the install |
| references | none in `/etc`, `/root`, `/usr/local`, `/lib/systemd`, `/etc/systemd`, `/var/spool/cron`, or in the repo (outside `src/`) |
| firewall today | `nftables.service` enabled + active; `nft list ruleset` = the file (input policy drop; 22/139/445 from 192.168.1.0/24 on end0/eth0 and 192.168.7.0/24 on usb0; 22 on tailscale0; DHCP replies; forward drop). From the laptop: port 22 open; 80 and 8080 time out after 4 s (dropped, not refused) |
| action | **deleted** (`rm /root/nftables.conf.new` on `/dev/mmcblk1p10`) |
| pen drive (`/dev/sda`, mounted `ro,noload`, then unmounted) | has the same stray file: same size, timestamps and sha256, identical to its own `/etc/nftables.conf`. **Left unchanged**, as asked |
