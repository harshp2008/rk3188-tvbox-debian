# Test 7 plan: Ethernet TX underflow (UFLO) of full-size frames

Image: `out/test7/plan-b/boot-planB-uart2.img` (sha256 `8f3a5a03…9b01`), kernel
`6.18.66-kiui-test7`. Flash and roll back exactly as for test 6
(`docs/flash-and-rollback.md`, test-6 section, with the test-7 file name).
Save the serial log as `data/serial-test8-test7kernel-uart2.log`.

## What changed (all switchable at run time)

| switch | default | what it does |
|---|---|---|
| priv flag `vendor-qos` | **on** | the vendor kernel's CPU AXI QoS: PERI priority 0xa, DMAC/CPU 0, memory scheduler +0x14 = 0x3f. Off = values read at probe (loader's) |
| `/sys/module/emac_rockchip/parameters/qos_peri`, `qos_cpu`, `msch_readlatency` | 0xa (10), 0, 0x3f (63) | the values `vendor-qos` writes; -1 = leave alone. Take effect at the next flag off → on |
| priv flag `tx-retry` | off | re-post a frame that ended in UFLO (up to 3 times) |
| priv flag `tx-sram` | off | send from on-chip SRAM (the EMAC never reads DDR for TX data). **Unproven that the EMAC can read SRAM**: if traffic stops, switch it off |
| `/sys/module/arc_emac/parameters/pollrate` | 0 (= hclk MHz, 127) | R_POLLRATE at the next `ip link set end0 down/up` (vendor: 200) |
| `diag qos` | – | read-only dump of the QoS registers |

New `ethtool -S end0` lines: `tx_uflo_retried tx_uflo_lost tx_uflo_alone tx_retry_ok
tx_sram_frames tx_sram_fallback tx_err_len_min tx_err_len_max tx_ok_len_max`
and `qos_peri_prio qos_peri_mode … msch_readlatency …_at_probe`.

## 0. Before flashing (on test 6) — DONE 2026-12-02

Box TX of 20 MB over Ethernet, UFLO share of full-size frames (details and
raw files: the experiment record, `data/box-test6-prechecks/`):

| setting | UFLO | 20 MB box TX |
|---|---|---|
| loader QoS (CPU0 8, CPU1R/W F, PERI 4) | 8.27 % | 78 s |
| MTU 1266 | 7.10 % (1280-B frames) | 50 s |
| PERI A only | 10.30 % | 91 s |
| **vendor set: CPU 0, PERI A (= test-7 default)** | **0 % (twice)** | **9–16 s** |
| CPU 0, PERI 4 | 0.72 % | 31 s |
| PERI F, CPU loader | 0.97 % | 22 s |

Cause found: the CPU AXI QoS priorities. Test 7 sets the vendor values by default.

## 1. Test 7 boot

`dmesg | grep -i -E "AXI QoS|GRF_IO_CON3|tx-sram"` must show
`AXI QoS at probe: PERI <x> … now PERI a CPU0 0 msch 3f`. Note the probe values.
Then `diag qos` and `ethtool --show-priv-flags end0`.

## 2. The measurement (repeat for every variant)

From the laptop: `tools/box-tx-check.sh <name> data/box-test7-runs`
(20 MB box RX and 20 MB box TX over Ethernet, `ethtool -S end0` before and
after over the USB link; prints the UFLO share). What matters is the box
**TX** line and `tx_bd_uflo` / `tx_err_*` deltas, plus `tx_err_len_min`,
`tx_uflo_alone`, `tx_uflo_retried`, `tx_uflo_lost`.

## 3. Runs on test 7, in this order (revised after check C)

| run | commands | expectation |
|---|---|---|
| A (as booted) | – | `dmesg` shows `now PERI a CPU0 0 msch 3f`; 20 MB box TX: `tx_bd_uflo` Δ 0 |
| A-big | box TX of a 200 MB file (or A three times), and once while copying a big file on the USB stick | `tx_bd_uflo` Δ 0 also over long runs and with USB traffic on PERI |
| B (causality) | `ethtool --set-priv-flags end0 vendor-qos off` | UFLO back near 8 %; then switch it on again |
| E (only if UFLO > 0 in A) | `ethtool --set-priv-flags end0 tx-retry on` | `tx_uflo_lost` about 0 |
| F (optional) | `ethtool --set-priv-flags end0 tx-sram on` | curiosity: can the EMAC read SRAM; switch it off if traffic stops |

### Results (2026-12-02, `docs/experiments/2026-12-02_1320_test7-box-validation.md`)

A: 0 UFLO (20 MB); A-big: 0 UFLO (200 MB, also with the USB stick busy);
B: 8.25 % with vendor-qos off. E and F not needed. Remaining: about 9 % of
the box's large frames are lost *after* the MAC (TCP retransmits, ping
1400 B 9.8 % vs 56 B 1.1 %), so box TX is still slow.

### Still to run (need sysfs writes on the box, the laptop's guard refuses them)

D at 120 KB, from a root shell on the box:
```bash
echo 120 > /sys/block/sda/queue/max_sectors_kb
```
then a 4 GiB read (`python3 box-usb-read.py /dev/sda 3 4`), `dmesg | tail`;
only if clean, one 2 GiB file write on `/` and delete it; always end with:
```bash
echo 32 > /sys/block/sda/queue/max_sectors_kb
```
E (reboot): plain `reboot`; then for each `restart_mode` 0, 2, 3 (1 is the
default; there is no 4): `echo N > /sys/module/clk_rk3188/parameters/restart_mode; reboot`;
finally `reboot loader` and `lsusb | grep 2207` on the laptop.

Next after that: the post-MAC loss. Laptop on a cable to the router (or
another wired host) to remove Wi-Fi from the path; swap cable / router port.

Several flags at once: `ethtool --set-priv-flags end0 vendor-qos on tx-retry on`.
Send back: the serial log, `dmesg`, `diag qos`, and the before/after files per run.

### 2026-12-02: `tx_repolls` checked (no change needed)
`tx_repolls` counts reclaim passes that end with frames still in flight; it is
not a spin. During a 20 MB send TCP's cwnd stays 1–3 with 9.3 % retransmits and
the qdisc never backs up, so `pollrate` and the TX interrupt are not the limit.
Details: experiments/2026-12-02_1320_test7-box-validation.md, last section.
Optional: `pollrate` 200 confirmation run (commands there). The next real target
remains the ~9 % post-MAC loss of large frames.

### 2026-12-02: the post-MAC loss = RMII TX sampling point in the PHY (CC-eth-phy-timing)

Record: `../experiments/2026-12-02_1555_eth-rmii-tx-timing.md`; data
`data/2026-12-02-rmii-timing/`. Nothing flashed; every register restored.

* **Cause:** the RTL8201F samples the SoC's TXD at a bad point with its eFuse
  default RMII TX offset (page 7 reg 16 bits 11:8 = 0xf). In PHY loopback
  (no wire, router or Wi-Fi) 70 % of 1514-B frames come back with a bad CRC.
* **Live fix, verified on the wire:** `mii pw 7 16 0x05fa` (offset 5; 0x4-0x7
  all work): 20 MB box TX 48.7 s → 2.9-4.0 s, TCP retransmits 9-11 % → 0.01 %,
  ping 1400 B 11.2 % → 0.008 %.
* Not the cause: pad drive strength (GRF_IO_CON3 = two "gpio3 and sdio" drive
  fields, already 12 mA; 4/8 mA no different), SSC on REF_CLK, the RX offset.
  The RK3188 has no MAC clock-delay or slew bit.
* Loss vs size at the default: constant ~1e-4 per byte (random bit errors, no
  length threshold).
* A PHY soft reset restores 0xf → the fix is in the PHY driver (test 8).

## Test 8 (built 2026-12-02, NOT flashed)

`out/test8/plan-b/boot-planB-uart2.img` (sha256 `00a21dea…c755`), kernel
`6.18.66-kiui-test8` = test 7 + patch 0014 (RTL8201F `config_init` writes
RMSR bits 11:8 from DT `kiui,rmii-tx-offset`) + `kiui,rmii-tx-offset = <5>`
on `ethernet-phy@0`. Flash: `docs/flash-and-rollback.md`, test-8 section.

Before flashing, nothing is needed (the fix can be tried on test 7 at once,
from the box's root shell, lost again at reboot or PHY reset):
```bash
/root/rmii/mii -i end0 pw 7 16 0x05fa
```

After test 8 boots:
1. `dmesg | grep RMSR` → `RMSR 0ffa -> 05fa (RMII tx offset 5, rx offset 15)`.
2. `tools/box-tx-check.sh t8-A data/box-test8-runs` (with `WANT=<sha256 of the
   box's /dev/shm/up.bin>` and the laptop's http.server): box TX ≥ 5 MB/s,
   TCP retransmits ≈ 0 (`tools/box-tx-phy-check.sh t8-A data/box-test8-runs 0x05fa`
   also prints them), `tx_bd_uflo` Δ small.
3. Watch `tx_bd_uflo` on a 200 MB send: with TCP ~13× faster the rare TX
   underflow may show more often; then `ethtool --set-priv-flags end0 tx-retry on`.
4. Loss check without the wire: `/root/rmii/box-rmii-loop.sh 10000 64,1514 3000`
   (needs `/root/rmii/busybox`, `mii`, `box-rmii-loop.py` there; Ethernet is down
   for ~10 s): lost ≈ `tx_bd_uflo` Δ, 64 B 0 lost.
Rollback: test 7 image, or live `mii pw 7 16 0x0ffa`.


## Test 9: soft reboot (built 2026-12-02, NOT flashed)

What E showed (Harsh, no serial capture: the recorder had stopped at 11:51):
plain `reboot` (mode 1) hangs; modes 0, 2, 3 end at USB 2207:310b and never
boot; every attempt needed a power cycle.

**Cause found (vendor binary, reasoned; not yet proven on the box):** the
vendor kernel powers CPUs 1–3 **off** at the PMU before it writes the reset
(`kernel_restart` → `disable_nonboot_cpus` → `platform_cpu_kill` →
`pmu_set_power_domain(cpu, off)`). Mainline leaves them **powered** (WFE loop),
and the start of the SRAM still holds mainline's trampoline into the old
kernel (`e51ff004 60012000`, read on the box). The PMU survives a soft reset,
so after it the three cores restart with CPU0 in the boot ROM. `RK310B` is
printed by the ROM itself, so test 4's `RK310B` loop is a failure inside the
ROM. The vendor loader also powers CPUs 1–3 off (PMU_PWRDN_CON = 0xe) and
clears SRAM word 0. The rest of the vendor sequence was already in patch 0011,
except PMU_SYS_REG1 = 6 and the fact that the vendor never follows SND with an
FST reset. Details: `../experiments/2026-12-02_1858_reboot-root-cause.md`.

Test 9 = test 8 + patch 0015 + `CONFIG_HOTPLUG_CPU=y`: CPUs 1–3 offlined and
powered off before the reset, the vendor register sequence exactly (mode 1),
and a `kiui-rst:` console line around every write. Flash:
`docs/flash-and-rollback.md`, test-9 section.

On the box, with the serial recorder running:
1. After boot: `dmesg | grep kiui-rst` → `test-9 restart path ready: console UART 2 …, restart-prepare registered, cpus 4, CPU hotplug on`;
   `cat /sys/module/clk_rk3188/parameters/restart_cpus_off` → `1`, `restart_mode` → `1`.
2. `reboot` (plain). Expected: lines P0–P3 (P3: `online 0, PMU_PWRDN_CON 0000000e`),
   A0–E1, then **one** ROM banner, the loader, and test 9 boots again by itself.
3. Only if 2 worked: `reboot loader` → `lsusb | grep 2207` shows 2207:310b and
   the serial log shows the loader banner (not just `RK310B`). Leave with `rkflashtool b`.
4. If 2 fails: power cycle, send the log. Read it with the table in the
   experiment record before trying anything else (no blind retries). The
   run-time switches `restart_cpus_off` (0 = test-8 behaviour) and
   `restart_mode` (0/2/3) allow later comparisons without a flash.

## Test 10: soft reboot with the vendor loader's own reset (built 2026-12-02, NOT flashed)

What test 9 showed (`data/serial-test10-test9kernel-uart2.log`): the CPU fix
worked (`remove_cpu -> 0` ×3) and every step up to E1 printed. After E1 the
**boot ROM printed 25 `RK310B` frames and then nothing** (no USB device) until
the power cut. So the reset did happen; the ROM gave up. A long run of
`RK310B` frames is **normal** here after a warm reset: the vendor loader's own
reset (`rkflashtool b`, test 2) needed 7,423 frames, then came back by itself
with `SRX`. The DDR-init blob takes its `SRX` (self-refresh exit) path after
every reset that keeps the PMU, because PMU_SYS_REG2 holds the saved DDR
config (`0x6aa1`). Only the loader's routine puts DDR into self-refresh first;
the vendor kernel and test 9 do not. Details: `../experiments/2026-12-02_1858_reboot-root-cause.md`, "Follow-up".

Test 10 = test 9 + patch 0016: `restart_mode` 4 (default) runs the loader's
routine from SRAM: DDR self-refresh, all PLLs slow, remap clear, SND. It
prints `S<DDR state>` just before the PLL write. Flash:
`docs/flash-and-rollback.md`, test-10 section.

On the box, with the serial recorder running:
1. After boot: `dmesg | grep kiui-rst` → `test-10: restart_mode 4, DDR_PCTL STAT 00000003, PMU_SYS_REG2 00006aa1, …`.
2. `reboot`. Expect P0–P3, A0–A1, G1–G4, then `S5`, then `RK310B` frames.
   **Wait while frames keep arriving** (watch the log size grow: `ls -l` every
   30 s). Possibly minutes. Expected end: `DDR Version … In / SRX / …` and test 10 boots.
3. Cut power only if the log stops growing for 5 minutes with no `DDR Version`.
   Then send the log; the table in the experiment record says what each ending means.
4. Optional, no flash, on test 9 or test 10: the mainline FST reset that
   came back in the test-4 capture: `echo 0 > /sys/module/clk_rk3188/parameters/restart_mode; reboot`,
   again waiting while frames arrive.

### 2026-12-02: test 10 on the box: S5, then 24 ROM frames, then stuck

`S5` printed (DDR in self-refresh), then exactly **24** `RK310B` frames and
silence until the power cut. Test 9 also stopped at exactly 24 frames, so the
reset sequence (DDR or not) is not the cause. Shared by tests 9 and 10, and by
neither good warm reset (test 2 loader, test 4 mainline): mainline's CPU kill
**asserts the CPU 1–3 soft resets** (CRU_SOFTRST_CON0 bits 4–6) and leaves them
asserted. The vendor kernel and loader only power the cores off. Details and
the outcome table: `../experiments/2026-12-02_1858_reboot-root-cause.md`, last follow-up.

Live test on test 10, no flash, recorder running into a new file
(`data/serial-test12-test10kernel-uart2.log`):
```
echo 0 > /sys/devices/system/cpu/cpu1/online
echo 0 > /sys/devices/system/cpu/cpu2/online
echo 0 > /sys/devices/system/cpu/cpu3/online
/run/rk3188/bin/devmem 0x20000110 32
/run/rk3188/bin/devmem 0x20000110 32 0x00700000
/run/rk3188/bin/devmem 0x20000110 32
/run/rk3188/bin/devmem 0x20004008 32
reboot
```
Expected reads: `0x00000070`, then `0x00000000`; PWRDN_CON `0x0000000E`. Then
wait while ROM frames keep coming (more than 24 is already the answer).

### 2026-12-02: live test, core resets released: still 24 frames

On test 10, no flash: CPUs 1–3 offlined (`chcpu -d 1-3`), CRU_SOFTRST_CON0 read
`0x40` (only CPU3's reset held), released to `0x0`, PMU_PWRDN_CON `0xE`, reboot:
`S5`, **24** ROM frames, stuck (power cycle needed). The held resets are not the
cause. Next, no flash: `restart_cpus_off=0` with mode 4. Details:
`../experiments/2026-12-02_2115_reboot-live-core-reset-test.md`.

### 2026-12-02: live test, CPUs left powered: still 24 frames

On test 10, no flash: `restart_cpus_off` 0 (CPUs 1–3 powered, resets
released), `restart_mode` 4, reboot: `S5`, **24** ROM frames, stuck (power cycle
needed). Four runs now stop at exactly 24, whatever the CPUs, core resets, DDR
state or SND sequence. The only Linux reset that ever came back (test 4) used
FST. Next, no flash: `restart_mode` 0 (mainline FST) or 2 (PLLs slow + FST),
waiting while frames arrive. Details: `../experiments/2026-12-02_2125_reboot-live-cpus-powered-test.md`.

### 2026-12-02: live test, restart_mode 0 (FST): ROM keeps retrying, no boot in 30 min

On test 10, no flash: `restart_mode` 0, reboot. The ROM did **not** stop at 24:
**17,607** frames in 30 min (~10/s), `lsusb` shows `2207:310b` Mask ROM, no
`DDR Version`. So SND makes the ROM stop after 24 attempts, and FST makes it
retry forever without finding the eMMC loader. Power cycle needed. Details:
`../experiments/2026-12-02_2132_reboot-live-mode0-fst-test.md`.

### 2026-12-02: USB VBUS check (read only): switch exists, not the cause

`vcc_host` (GPIO0_A3, always-on, high) powers the hub and the pen drive, so a
warm reset very likely keeps the pen drive powered. But the boot ROM never boots
from USB: the loader comes from the **eMMC** (`SdmmcInit=2 0`), and the failures
are in the ROM before the DDR blob. The pen drive is the mounted root fs, so it was
not toggled live. Next: the eMMC side (the loader's `emmc reset for reinit`
path; pin mux/RSTn/power that survive a warm reset). Details:
`../experiments/2026-12-02_2215_reboot-usb-vbus-check.md`.

### 2026-12-02: vendor loader's eMMC reset before its warm reset (disassembled)

Before its own soft reset the loader de-inits the eMMC:
1. partition switch;
2. **CMD0 0xF0F0F0F0** (GO_PRE_IDLE);
3. controller back to 1-bit;
4. **RST_n + PWREN low for 5 ms** (eMMC controller 0x1021c000, regs +0x78 / +0x04).

It also does the pulse before every eMMC init (`emmc reset for reinit` is the retry).
Our reboots never do this, which fits every failure. Proposed live test (not run):
pulse 0x1021c004/0x1021c078 low with devmem, then `reboot`. Details:
`../experiments/2026-12-02_2235_loader-emmc-reset-path.md`.

### 2026-12-02: live test, eMMC RST_n + PWREN pulse before reboot: still 24 frames

On test 10, no flash: eMMC controller regs readable; the loader left
**CTYPE = 0x10000 (8-bit bus)**. Pulsed PWREN (+0x04) and RST_n (+0x78) low for
1 s, then `reboot`: `S5`, **24** frames, stuck (power cycle needed). The pulse
alone is not enough. Next: CMD0 0xF0F0F0F0 (pre-idle) and a 1-bit bus as the
loader does, best as a kernel change (test 11). Details:
`../experiments/2026-12-02_2330_reboot-live-emmc-pulse-test.md`.

## Test 11: eMMC de-init before reboot (built 2026-12-02, NOT flashed)

Test 10 + patch 0017: before the reset, CMD0 `0xF0F0F0F0` + 1-bit bus +
RST_n/PWREN pulse, as the vendor loader does before its own reset. Flash:
`docs/flash-and-rollback.md`, test-11 section. On `reboot`, check M2 shows `CD 1`,
then count ROM frames after `S5` (more than 24 = progress). Switch:
`restart_emmc_reset`.

2026-12-03: test 11 flashed (read-back test 10 `bb5bcbb3…d4ad` before, `443838ba…1b79`
after), boots, Debian running. The loader's own `rkflashtool b` warm reset went
through the ROM after 1 frame (SRX). Next: plain `reboot` on test 11.

### 2026-12-03: test 11 plain `reboot`: works

M2 `CD 1` (CMD0 pre-idle accepted), M3 CTYPE 0, then `S5`, **1** ROM frame,
`DDR Version … SRX`, loader, Linux test 11; Debian running, no power cut.
Soft reboot is fixed by the eMMC de-init; 5 repeat reboots also all came back (6 of 6, 1 ROM frame each). Optional next:
then, one switch at a time, check whether `restart_cpus_off=0` or `restart_mode=0`
still work with the eMMC de-init. Details: `../experiments/2026-12-03_0005_reboot-test11-works.md`.

### 2026-12-03: reduction: the eMMC de-init alone fixes reboot

No flash, parameters set before each reboot: `restart_cpus_off=0` 3/3 back;
`restart_cpus_off=0` + `restart_mode=0` (plain mainline FST) 3/3 back. 1 ROM frame
each, SRX, Debian running. So only patch 0017's eMMC de-init is needed; the CPU
power-off and the loader SRAM/DDR-self-refresh reset are not. A later clean-up
build can default to `restart_mode` 0.

## Test 12: clean-up (built 2026-12-03, NOT flashed)

Defaults = the reduced recipe: eMMC de-init + mainline FST reset; CPU power-off
off; CPU hotplug off (config = test 8 + name). Flash: `docs/flash-and-rollback.md`,
test-12 section. On the box: params read `0 0 1`; a plain `reboot` comes back
by itself (1 ROM frame).

2026-12-03: test 12 flashed (read-back before `443838ba…1b79`, after `14368337…01be`),
boots, switches `0 0 1`, a plain reboot comes back by itself (1 ROM frame).
Open: `reboot loader` hangs in the loader at `UsbBoot` (no USB). Candidate fix:
USB PHY soft reset + OTG soft-disconnect before the reset, as the loader does.

## Test 13: OTG reset before reboot, for `reboot loader` (built 2026-12-03, NOT flashed)

Test 12 + patch 0019: OTG PHY/controller soft reset + soft disconnect before the
reset, as the loader does. Flash: `docs/flash-and-rollback.md`, test-13 section
(reset button needed once). Then `systemctl reboot --reboot-argument=loader`
must reach `UsbConnected` and 2207:310b; a plain `reboot` must still come back.

2026-12-03: test 13 flashed (read-back before `14368337…01be`, after `146880a5…9bf3`).
`systemctl reboot --reboot-argument=loader` reaches `UsbConnected` and 2207:310b,
`rkflashtool b` returns to test 13, and plain reboots still come back (2/2).
Loader mode now works from software; the reset button is only needed if Linux does not boot.

## eMMC migration: scope (2026-12-03, laptop only, nothing written)

Goal: Debian root from the pen drive to the internal eMMC. eMMC user area
**7.22 GiB** (0xe70800 sectors). The loader path needs sectors 0 – 0x41fff (IDB,
`parameter`, misc, kernel, boot, recovery, backup). The rest is Android. Proposed
rootfs location: the Android `user` ("sdcard") region at sector 0x584000,
**4.46 GiB**, so Android `system`/`userdata` stay intact. No partition table on the
card: `blkdevparts=` in the forced command line. New label `emmcroot`; the initramfs
tries the eMMC first and falls back to the pen drive (marker `/rk3188-boot-from-pen`).
Needed in the same build as the DT node: patch 0017 must ungate HCLK/SCLK_EMMC in
the CRU first, because dw_mmc runtime PM gates them and the reboot de-init would hang.
Proposed **migration test 1**: `&emmc` on (8-bit, ≤ 37.5 MHz, alias `mmc1` →
`/dev/mmcblk1`), new patch 0020 creates the disk read-only (`kiui_force_ro=1`),
root still on the pen drive. Check: size 15140864, `boot` read at sector 0xa000 hashes to
the test-13 image `146880a5…9bf3`, EXT_CSD/wear/WP, and both reboots still work.
Details: `../experiments/2026-12-03_0105_emmc-migration-scope.md`.

## Test 14 = eMMC migration test 1: see and read the eMMC, read-only (built 2026-12-03, NOT flashed)

Test 13 + `&emmc` on (alias `mmc1` → `/dev/mmcblk1`) + patch 0020 (`mmcblk.kiui_force_ro=1`,
fixed at boot: eMMC disks created read-only, writes/discards/raw ioctls/boot WP refused in
the mmc layer) + patch 0021 (eMMC clocks ungated in the CRU before the reboot de-init).
Root stays on the pen drive; the initramfs only looks at `/dev/sda*`. Image
`out/test14/plan-b/boot-planB-uart2.img`, sha256 `41a1e2365511ce444f3a2638b9bf77ebe3206932f45401531a32ae3ae0d5613f`;
flash: `docs/flash-and-rollback.md`, test-14 section.

On the box, all read-only (save outputs under `data/2026-12-03-emmc-t1/` on the laptop):

1. `dmesg | grep -E 'mmc1|mmcblk1|dwmmc'`: card found, 8-bit, high speed, ≤ 37.5 MHz,
   `mmcblk1: mmc1:0001 <name> 7.22 GiB (ro)`; any partitions the kernel found.
2. `cat /sys/block/mmcblk1/size` = **15140864**; `/sys/block/mmcblk1/ro` = 1;
   `ls /sys/block | grep mmcblk1`, `cat /sys/block/mmcblk1boot0/size`.
3. **Offset proof**: `dd if=/dev/mmcblk1 bs=512 skip=$((0xa000)) count=$((0x8000)) status=none | sha256sum`
   = `41a1e236…613f` (test 14 itself). Also `system`: `skip=$((0x484000)) count=$((0x100000))`
   vs `_bk/system.img` `1c3764e5…582a` (may differ if Android ever remounted `/system` rw).
4. `misc` still zero: `skip=$((0x4000)) count=$((0x2000))` → `bb9f8df6…` (= `_bk/misc.img`).
5. Card facts: `cat /sys/bus/mmc/devices/mmc1:0001/{name,cid,csd,manfid,date,rev,life_time,pre_eol_info,erase_size,preferred_erase_size}`
   and `cat /sys/kernel/debug/mmc1/mmc1:0001/ext_csd > /root/ext_csd.txt` (EXT_CSD read,
   allowed; `mmc-utils` will fail: raw ioctls are refused on purpose).
6. Loader area for the record: `dd if=/dev/mmcblk1 bs=512 count=$((0x4000)) status=none of=/root/emmc-0-4000.img`
   (8 MiB onto the pen drive), `sha256sum` it, `xxd /root/emmc-0-4000.img | head -40`.
7. `df -h /` (size of the root to copy later).
8. Optional guard check (skip if any doubt): `dd if=/dev/zero of=/dev/mmcblk1 bs=512 seek=$((0xe707ff)) count=1 oflag=direct`
   must fail (`Read-only file system`), last sector of `user`.
9. **Reboots**: `systemctl reboot` must come back by itself: serial `M0g … (hclk_emmc was GATED|on)`,
   `M0 … CLKENA …`, `M2 … CD 1`, 1 ROM frame. Then `systemctl reboot --reboot-argument=loader`
   must reach `2207:310b`; `rkflashtool b` back to test 14.

Pass = 2, 3 and 9. If a plain reboot hangs: power cycle, save the log, roll back to test 13.

2026-12-03 evening: test 14 flashed (read-back before `146880a5…9bf3`, after `41a1e236…613f`), boots,
Debian running, root `/dev/sda`. **The eMMC card does not initialise**: `Card stuck being busy` at
400/300/200/100 kHz, then `Failed to initialize a non-removable card`, so there is no `/dev/mmcblk1`. Checks:
size FAIL, boot-hash FAIL (no device), plain reboot comes back (1 ROM frame, `M0g` shows both
eMMC clocks were gated, but M2 `CD 0`), `reboot loader` PASS. Details:
`../experiments/2026-12-03_1950_emmc-test14-on-box.md`.

### 2026-12-03: test 14 eMMC init diagnosis (read-only, no flash)

Pin mux is correct (GPIO0_D iomux `0xA2` = clk/cmd/rst function 2; GRF_SOC_CON0 bit 11 = data
pins to eMMC). With dyndbg on an unbind/bind: only CMD0 and CMD1 are ever sent; the card
answers every CMD1 with OCR `0x40ff8080` (busy bit 31 never set), so "stuck being busy" is
the CMD1 power-up poll timing out, not DAT0. 6.18 echoes the full OCR including the 1.8 V bit
(`0x40ff8080`); the vendor kernel narrowed it to 3.3 V (`0x40300000`). Test 15 candidate:
CMD1 with the 3.3 V window (+ longer timeout), not a pin-mux change. A manual CMD1 probe that
would confirm it was not run. Details: `../experiments/2026-12-03_2015_emmc-init-diagnosis.md`.

## Test 15 = eMMC migration test 2: CMD1 switches (built 2026-12-03, NOT flashed)

Test 14 + patch 0022 (non-removable hosts only; SD slot unchanged; 0020 read-only guard and the
0017/0021 reboot de-init unchanged). Vendor loader, disassembled (FlashBoot `0x11954`): eMMC
CMD1 = dw_mmc command word `0x2041` with the **fixed** arg `0x40ff8000`, up to 4000 polls back
to back, accepts `0xc0ff8080`. Image `out/test15/plan-b/boot-planB-uart2.img`, sha256
`cc11811d6a35857db60642859324c25d33d007660286fea6242a616d581985cb`, id `67328d02…8fc9`.

| switch (`/sys/module/…/parameters/`) | default | meaning |
|---|---|---|
| `mmc_core/kiui_cmd1_arg` | `0x40300000` | fixed CMD1 arg for every CMD1 (query and init phase); `0x40ff8000` = loader; `0` = mainline (arg 0, then echo of the response, = test 14) |
| `mmc_core/kiui_cmd1_timeout_ms` | 1000 | busy timeout per CMD1 sequence (both paths) |
| `mmc_core/kiui_cmd1_period_us` | 1000 | gap between fixed-arg polls; `0` = back to back like the loader |
| `mmc_core/kiui_cmd1_log` | 1 | `kiui-cmd1:` lines: 1 = first/changed/ready response + summary, 2 = every response |
| `dw_mmc/kiui_no_lowpwr` | N | Y = card clock keeps running between commands (eMMC slot only) |

Each switch is read at the next CMD1 sequence / clock set-up, so a change is tried with
`echo 1021c000.mmc >> /sys/bus/platform/drivers/dwmmc_rockchip/unbind`, then `… /bind`
(no reboot, no flash).

After boot, read-only:
1. `dmesg | grep -E 'kiui-cmd1|mmc1|mmcblk1'`: `query phase: fixed arg 40300000 …`, the
   responses, **`ready after N CMD1 in M ms, OCR c0ff8080`** (or similar), the init phase, then
   `mmcblk1: mmc1:0001 <name> 7.22 GiB (ro)`.
2. `cat /sys/block/mmcblk1/size` = **15140864**, `/sys/block/mmcblk1/ro` = 1.
3. `dd if=/dev/mmcblk1 bs=512 skip=$((0xa000)) count=$((0x8000)) status=none | sha256sum`
   = **`cc11811d…85cb`** (the test-15 image itself).
4. Then the rest of the test-14 list (misc zero, ext_csd, loader-area dump, `df -h /`) and
   both reboots (`M0g`, `M2`, 1 ROM frame; `reboot loader` → 2207:310b).

If it still stalls, without a flash, one change per unbind/bind, in this order:
(a) `kiui_cmd1_arg=0x40ff8000` (exactly the loader's argument); (b) + `kiui_cmd1_period_us=0`
(back to back); (c) + `dw_mmc.kiui_no_lowpwr=1` (clock running); (d) + `kiui_cmd1_timeout_ms=5000`;
(e) `kiui_cmd1_arg=0` to reproduce the test-14 baseline. If none gets bit 31: the loader's other
step not copied yet, the RST_n/PWREN pulse right before init (`emmc_hw_reset`), needs a new patch.

2026-12-03: test 15 flashed (read-back before `41a1e236…613f`, after `cc11811d…85cb`). **The eMMC
works read-only**: CMD1 arg `0x40300000` → ready after 3 CMD1 (40–80 ms, OCR `c0ff8080`), `mmcblk1`
7.22 GiB (ro). Size 15140864 PASS; `boot` read at 0xa000 = `cc11811d…85cb` PASS (and `system` =
`_bk/system.img`); plain reboot PASS (1 ROM frame; M2 still `CD 0`); `reboot loader` PASS. EXT_CSD:
eMMC 4.41, no write protection, RST_n enabled, no wear info. Sector 0 is empty. Root uses 627 MiB.
Details: `../experiments/2026-12-03_2205_emmc-test15-on-box.md`.

### 2026-12-03: full eMMC backup (read-only)

Whole card (15,140,864 sectors) imaged to `backups/emmc-2026-12-03/emmc-full-15140864s.img`
(git-ignored), sha256 `b1f20ad0…debd8`; a second read hashed on the box matches. Cross-check:
misc, boot (test 15), recovery, backup, kpanic, system match; kernel differs as expected (test-1
image, `b170663e…`). Cuts of loader area, cache, userdata, user saved with hashes. Restore note:
`docs/emmc-backup-and-restore.md`. Details: `../experiments/2026-12-03_2230_emmc-full-backup.md`.

## Test 16 = eMMC migration test 3: cmdline partitions, only `emmcroot` writable (built 2026-12-03, NOT flashed)

Test 15 + `blkdevparts=mmcblk1:…` (vendor table, absolute offsets; p1–p9 `ro`, p10 `emmcroot` =
`user` region) + patch 0023 (mmc layer lets a WRITE through only if every bio was issued on the
partition named `emmcroot` at/after sector 0x584000; discard/write-zeroes off). Image
`out/test16/plan-b/boot-planB-uart2.img`, sha256 `a1bc6498483b6cacf4e51e11894ab99694a35199846d987557af1bba487b0d99`.
Nothing is formatted or copied in this test.

After boot (the only write attempts below target sectors that are already all zero, so even a
failed guard would change nothing; the backup is `backups/emmc-2026-12-03`):
1. `dmesg | grep -E 'mmcblk1|kiui_force_ro'`: `mmcblk1: p1(misc) p2(kernel) … p10(emmcroot)` and
   `kiui_force_ro: read-only except partition 'emmcroot' at/after sector 0x584000 …`.
2. Partition names and sizes against the vendor table:
   `for p in /sys/class/block/mmcblk1p*; do echo $(basename $p) $(grep PARTNAME $p/uevent) $(cat $p/start $p/size $p/ro); done`
   must give exactly the table in `../experiments/2026-12-03_2330_emmc-partitions-test16.md`
   (p10 `emmcroot` 5783552 9357312 **0**, all others ro 1); `cat /sys/block/mmcblk1/queue/discard_max_bytes` = 0.
3. Boot hash: `sha256sum /dev/mmcblk1p3` and `dd if=/dev/mmcblk1 bs=512 skip=$((0xa000)) count=$((0x8000)) status=none | sha256sum`
   both = `a1bc6498…0d99`.
4. Locked partition refused (misc's first sector is zero):
   `dd if=/dev/zero of=/dev/mmcblk1p1 bs=512 count=1 oflag=direct` → `Operation not permitted`.
   Second layer: `blockdev --setrw /dev/mmcblk1p1`, same `dd` → `Input/output error` and dmesg
   `kiui_force_ro: request op 1 at sector 16384 refused`; then `blockdev --setro /dev/mmcblk1p1`.
   Whole disk (sector 0 is zero): `dd if=/dev/zero of=/dev/mmcblk1 bs=512 count=1 oflag=direct` →
   `Input/output error`, dmesg `… at sector 0 refused`. Afterwards misc still `bb9f8df6…` and sector 0 still zero.
   `emmcroot`: only `cat /sys/class/block/mmcblk1p10/ro` = 0; no write in this test.
5. Plain `systemctl reboot` back by itself (1 ROM frame; M2 `CD 0` expected, see the experiment), then
   `systemctl reboot --reboot-argument=loader` → 2207:310b, `rkflashtool b`.

2026-12-03: test 16 flashed (read-back before `cc11811d…85cb`, after `a1bc6498…0d99`), boots, Debian running.
Partitions p1–p10 exactly as the vendor table, p10 `emmcroot` 5783552 + 9357312 sectors, the only `ro` 0;
discard/write-zeroes 0; boot hash via p3 and whole disk `a1bc6498…0d99`; plain reboot (1 ROM frame, M2
`CD 0`) and `reboot loader` PASS. Write refusal (after the user approved the `dd` in the command guard):
misc with ro flag → EPERM; misc after `blockdev --setrw` → EIO (`request op 1 at sector 16384 refused`);
whole-disk sector 0 → EIO; misc and sector 0 unchanged. PASS. Details: `../experiments/2026-12-04_0000_emmc-test16-on-box.md`.

### 2026-12-03: `emmcroot` formatted and the root copied (first eMMC write)

On test 16, root still the pen drive. `mkfs.ext4 -L emmcroot -m 2 -E stride=128,stripe_width=1024,
lazy_itable_init=0,lazy_journal_init=0,nodiscard` on `mmcblk1p10` (UUID `b7edd070…`), then `cp -ax /.`
(rsync is not installed; installing it would change the pen drive): 72 s, 623 MiB. The copy's fstab uses
`LABEL=emmcroot` with `noatime,commit=60`. `e2fsck -f` clean; full tree compare (sha256 of all 11,458
files, metadata, xattrs/ACLs, hard links): only fstab plus volatile journal/clock differ. All other
eMMC ranges = backup; no mmc errors. Next: initramfs tries eMMC first, pen-drive fallback and override
file (test 17, not built). Details: `../experiments/2026-12-04_0100_emmcroot-format-copy.md`.

## Test 17 = eMMC migration test 4: boot the eMMC root, pen drive fallback (built 2026-12-03, NOT flashed)

Kernel = test 16 (only the name differs); new initramfs (`initramfs/root-choice.sh`): wait for the pen
drive (30 s); `/rk3188-boot-from-pen` on it (looked up with `ro,noload`) → pen drive; else the eMMC
`emmcroot` (`/dev/mmcblk1p10`, partition name and label must both be `emmcroot`) → e2fsck -p, mount ro,
`/sbin/init`; any failure → pen drive. Log: `[init] root: …`, `/run/rk3188/root-choice(.log)`. Image
`out/test17/plan-b/boot-planB-uart2.img`, sha256 `ef738bd4627f255ac138f56c516b5aab5b060fd33c2152c9428418d0fa24e3f1`.
Laptop: 13 stub scenarios (ash + dash) and QEMU noroot/fsckstop/debian-with-override PASS.

On the box after flashing:
1. Serial: `root: pen drive /dev/sda present, no /rk3188-boot-from-pen`, `eMMC root /dev/mmcblk1p10 … trying it first`,
   `fsck: exit 0`, `root: emmc /dev/mmcblk1p10: checked and mounted read-only`, `switching to /dev/mmcblk1p10:/sbin/init`.
2. In Debian: `findmnt -n -o SOURCE,OPTIONS /` = `/dev/mmcblk1p10 rw,noatime,commit=60,…`; `cat /run/rk3188/root-choice`
   = `root=emmc dev=/dev/mmcblk1p10`; `systemctl is-system-running`; `uname -r` = test17; `/dev/sda` not mounted;
   `systemctl status systemd-fsck-root` skipped; dmesg: no mmc errors, no `kiui_force_ro … refused`.
3. Plain `systemctl reboot` → back on the eMMC root by itself; `systemctl reboot --reboot-argument=loader` →
   2207:310b, `rkflashtool b`.
4. Override: `mount /dev/sda /mnt && touch /mnt/rk3188-boot-from-pen && umount /mnt`, reboot → root `/dev/sda`
   (`root=pen`); then `rm /rk3188-boot-from-pen`, reboot → back to `/dev/mmcblk1p10`.
5. The fallback branches (eMMC fsck errors, no `/sbin/init`) are covered on the laptop only; testing them on the
   box would mean damaging `emmcroot` on purpose. Not planned.

2026-12-03: test 17 flashed (read-back before `a1bc6498…0d99`, after `ef738bd4…e3f1`). **Debian boots from
the eMMC**: `root order: emmc pen`, `fsck: exit 0`, switch to `/dev/mmcblk1p10`; in Debian `/` =
`/dev/mmcblk1p10 rw,noatime,commit=60`, `root=emmc`, running, 0 failed units, pen drive not mounted (only a
read-only no-journal look for the override). Plain reboot (1 ROM frame) and `reboot loader` work from the eMMC
root. Override: `/rk3188-boot-from-pen` on the pen drive → next boot on `/dev/sda` with the eMMC not mounted;
removed → back on the eMMC. Protected areas unchanged, no mmc errors.
Details: `../experiments/2026-12-04_0300_emmc-root-test17-on-box.md`.

### 2026-12-03: M2 `CD 0` explained; stray nft file removed (no flash)

M2 `CD 0` (tests 14–17, 13 of 13 reboots, every one back on 1 ROM frame; tests 11–13: 18 × `CD 1`): before
our restart-prepare hook runs, `device_shutdown()` → `mmc_shutdown()` puts the card to sleep (CMD5, STATUS
response index 5; eMMC 4.41, no power-off notify), and dw_mmc's power-off clears CLKENA and **PWREN**. M1
turns the clock back on, but PWREN stays 0, and the controller never reports the CMD0 done (most likely
cause; not proven). Harmless so far: all I/O is done and the card is asleep, there is no vmmc and no PWREN
pin (the card stays powered), and M4's RST_n pulse resets the card (`RST_n_FUNCTION` = 1, `emmc-rst`
muxed). The ROM also sends its own CMD0. Possible hardening (test 18, not built): PWREN = 1 before the CMD0 in
0017. `/root/nftables.conf.new` was a byte-identical staging copy of `/etc/nftables.conf` (firewall loaded
and dropping as configured), referenced nowhere: deleted from the eMMC root. The pen drive has the same
copy: left unchanged. Details: `../experiments/2026-12-04_0400_m2-cd0-and-nft-cleanup.md`.

## Test 18 = test 17 + three fixes (built 2026-12-03, NOT flashed)

Patch 0024: PWREN set before the reboot pre-idle CMD0 (log `M1p PWREN 00000000 -> 00000001`, switch
`clk_rk3188.restart_emmc_pwren`, default 1). Patch 0025: the guard's boot line printed after the disk name
is set. Initramfs: the pen-drive look ends after 5 s if no USB disk is present at all (30 s if one is, as
before); if the eMMC root is missing or fails and the pen drive was not found, it is waited for up to 30 s
more. eMMC protections, config (apart from the name) and DTBs as in test 17. Image
`out/test18/plan-b/boot-planB-uart2.img`, sha256 `d5991a6809dd71ec44fe622f67f64527623f9da8b21f371aaab87fce93d0ebfc`,
Rockchip id `68809dee02a17442c4f2c7784440d36428dfa5c2`. Laptop: 282 tests OK (new `tests/test_test18.py`:
13 timed initramfs cases under ash and dash), patches apply to pristine 6.18.66, no warnings, QEMU see the experiment.

On the box after flashing (pen drive plugged in, no override):
1. Serial: `mmcblk1: kiui_force_ro: read-only except partition 'emmcroot' …` (disk name now present);
   `[init] root: pen drive /dev/sda present, no /rk3188-boot-from-pen`, `root order: emmc pen`, switch to
   `/dev/mmcblk1p10`. In Debian: `uname -r` = test18, `findmnt /` = `/dev/mmcblk1p10`,
   `cat /sys/module/clk_rk3188/parameters/restart_emmc_pwren` = 1, `systemd-analyze` (baseline, pen plugged).
2. Plain `systemctl reboot`: serial `M1p PWREN 00000000 -> 00000001`, then **M2 `CD 1`** after ≈ 1 ms,
   M4/M5 as before, back by itself on 1 ROM frame.
3. `systemctl reboot --reboot-argument=loader` → 2207:310b, `rkflashtool b`.
4. Pull the pen drive while Debian runs (it is not mounted), reboot:
   `[init] root: no pen drive: no USB disk at all after 5 s (unplugged)`, eMMC root. `systemd-analyze`
   kernel time = step 1 + about 5 s (test 17 would have added 30 s).
5. Plug the pen drive back, override: `mount /dev/sda /mnt && touch /mnt/rk3188-boot-from-pen && umount /mnt`,
   reboot → `override … found`, root `/dev/sda`, eMMC not mounted; `rm /rk3188-boot-from-pen`, reboot → eMMC.
6. Protected areas unchanged: loader area `32148783…`, misc `bb9f8df6…`, backup `1496cd6e…`, system
   `1c3764e5…`; boot = `d5991a68…ebfc`; dmesg no `refused`, no mmc errors.
Details: `../experiments/2026-12-04_0500_test18-pwren-penwait-guardmsg.md`.

2026-12-03: test 18 flashed (read-back before `ef738bd4…e3f1`, after `d5991a68…ebfc`). Boots from the eMMC;
guard line now `mmcblk1: kiui_force_ro …`; plain reboot (1 ROM frame) and `reboot loader` PASS; override both ways
PASS; protected areas unchanged. **M2 still `CD 0`** although `M1p PWREN 00000000 -> 00000001`: PWREN is ruled
out as the cause; the RST_n pulse still resets the card. Unplugged-pen boot time not measured yet (needs the
drive pulled by hand). Details: `../experiments/2026-12-04_0600_test18-on-box.md`.

### 2026-12-03: test 18 with the pen drive unplugged (no flash)

`no USB disk at all after 5 s (unplugged)` → eMMC root; 20.5 s kernel + 10.6 s userspace = 31.1 s (plugged:
15.8 + 10.3 = 26.1 s); ssh 52 s after `systemctl reboot`. `reboot loader` PASS; protected areas unchanged. Pen drive
back + override: open. Details: `../experiments/2026-12-04_0700_test18-unplugged-boot.md`.

## Test 19 = test 18 + reboot CMD0 diagnostics (patch 0026; flashed 2026-12-03)

`clk_rk3188.restart_emmc_variant` (0 = test 18; 1 controller reset; 2 interrupts off; 3 checked clock updates;
4 = 1+3+2), M0x/M2x logs incl. the dw_mmc irq count. Image `out/test19/plan-b/boot-planB-uart2.img`, sha256
`40c1315f889f6e6d13b7e8cf040b6cbc8d32f72887eda7a6b95a30570c920580`, Rockchip id `8321627305b89384d57cafe0a4e4e6fd3f59260b`.
Flashed (read-backs OK). Variant 0: **dw_mmc irq 37 +1 during the CMD0**: the still-registered dw_mmc handler
acks CMD_DONE before the poll; that is the whole `CD 0`; the CMD0 works. Variant 1: controller reset → CMD0 not
sent (irq +0) → **reboot failed** (5,315+ ROM frames, then Mask ROM): the CMD0, not RST_n, resets the card.
**Box in Mask ROM, needs a power-cycle.** Variants 2–4 not run; never run 1 or 4 again.
Details: `../experiments/2026-12-04_0800_test19-cd0-diagnosis.md`.

### 2026-12-03: after the power-cycle: override PASS, variant 2 = CD 1

Back on test 19, eMMC root, pen drive plugged in. Override on → `/dev/sda`, off → eMMC: PASS. Pen plugged: 15.6 s
kernel + 10.3 s userspace = 25.9 s, ssh 61 s after `systemctl reboot` (57–62 s over 3); unplugged was 20.5 + 10.6 =
31.1 s, ssh 52 s (ssh time includes the shutdown, which varies). Variant 2 (controller interrupts off before the
CMD0): **`CD 1` after 1 ms, irq +0, 3 of 3 reboots**, 1 ROM frame each; variant 3: `CD 0`, irq +1. One slow
shutdown (149 s) = a root login on ttyGS0 ignoring SIGTERM until systemd's 90 s timeout, not the eMMC.
Details: `../experiments/2026-12-04_0900_test19-variants-and-test20.md`.

## Test 20 = test 19 + interrupts off before the reboot CMD0 by default (built 2026-12-03, NOT flashed)

Patch 0027: `restart_emmc_variant` default 2; 0/3 selectable; controller reset removed, other values refused (→ 2).
Image `out/test20/plan-b/boot-planB-uart2.img`, sha256 `6bba3d04f0bafd3af0c3d4dcaa2418313dcb25f5ad5b996e2cf007801b686cc6`,
Rockchip id `d22ffb9d9602735ac7ca93e6536238c7c1aabe0e`. 0 warnings, config = test 19 except the name, 27 patches
apply to pristine, 301 tests OK. On the box after flashing: `M1v interrupts off`, M2 `CD 1` after 1 ms on every
reboot, 1 ROM frame; `reboot loader`; override; protected areas unchanged.

2026-12-03: test 20 flashed (read-back before `40c1315f…0580`, after `6bba3d04…6cc6`). **M2 `CD 1` after 1 ms,
+0 dw_mmc interrupts, on all 6 test-20 reboots** (3 plain, `reboot loader`, override on/off), 1 ROM frame each;
`reboot loader` → 2207:310b; override PASS both ways; protected areas unchanged. ttyGS0 shell stopped before each
reboot (no shutdown stalls; loader entry 15–20 s). Side note: two USB resets with a retried sector-0 read on the
pen drive (not mounted, nothing written). Details: `../experiments/2026-12-04_1000_test20-on-box.md`.

## 2026-12-03: publication prep (no box work; private GitHub repo only)

Audit of all history: Android serial/id/BT address, home Wi-Fi name, the home network's global IPv6
prefixes, the box MAC, laptop paths, and 22 commits of built + vendor images under `out/`.
History rewritten with git-filter-repo (every blob scrubbed, `out/` dropped), re-audit clean,
pushed to the PRIVATE repo `harshp2008/rk3188-tvbox-debian`. Per-unit values now come from
git-ignored `local.env`; the kernel build counter is pinned (`KBUILD_NUMBER` 22) and **test 20
rebuilds byte-identical** (`6bba3d04…6cc6`). New: `tools/safe/` (read-only doctor, double-read
backup, boot-only flasher; tested on a fake rkflashtool, not on the box), first-test profile
(`PROFILE=firsttest`: no writable eMMC partition, USB-stick root; built, not booted),
`boards/kaiboer-kiui-3188/`, porting docs, licences. RAM boot over USB: not verified.
Details: `../experiments/2026-12-04_1100_publish-prep.md`.

## 2026-12-03: safe-test toolkit on the box (test 20 at start and end)

`publish-prep` merged into `master` (old master tagged `pre-publish-merge`); test 20 still rebuilds
byte-identical. The merge deleted the untracked-now built images in `out/` from disk: restored from
the tag, all hashes verified. On the box: `doctor` PASS after a fix (rkflashtool 5.2 reads/writes
whole 16 KiB blocks; reads now rounded and trimmed, writes only whole aligned blocks, the flasher
writes the whole boot partition); loader-way and ssh-way backups PASS (read twice each); against
`b1f20ad0…` every range except boot and `emmcroot` matches, loader area included; flasher refuses
without a backup, re-wrote test 20 over itself, flashed the first-test profile and test 20 back
(read-backs OK, rollback printed first). First-test profile: root on the pen drive, eMMC fully
read-only, plain reboot and `reboot loader` OK, eMMC identical before and after its reboots.
Box: test 20, eMMC root, protected areas unchanged. New `tools/publish/publish-sync.sh`.
Details: `../experiments/2026-12-04_1200_toolkit-on-box.md`, `toolkit-real-runs.md`.

## 2026-12-03: ttyGS0 shutdown stall fixed (no kernel change); pen drive resets explained

Box on test 20 throughout, eMMC root, pen drive plugged in, nothing flashed; only `emmcroot` written.
**A (PASS):** the stall was two waits on the USB gadget's undrained TX queue (laptop not reading
ttyACM0): bash hangs in `tcsetattr(TCSADRAIN)` after SIGHUP (90 s stop timeout), and u_serial's last
close waits 15 s (inside the exiting bash's vhangup; no `flush_buffer`). Every shutdown with a live
ttyGS0 session had that 15 s (≈ 21 s total). Fix: `rk3188-ttyGS0-hangup.service` (stopped before the
getty; at shutdown soft-disconnects the UDC, then SIGHUP/SIGKILL; script `rk3188-tty-hangup`) +
getty drop-in (`TimeoutStopSec=10s`) + `session-.scope.d` ordering; in `rootfs/overlay/`, installed
with `tools/box-install-ttygs0-stop.sh`. No session killed by hand: shutdown 4.5–6.8 s, `reboot` →
reset 7–12 s, ssh back 43–52 s, 1 ROM frame and M2 `CD 1` on all 5 final runs (3 plain incl. one with
ttyACM0 held open, 2 `reboot loader`: 2207:310b in 9.9 / 12.9 s). Not on the pen drive's rescue root.
**B:** 22 resets in 78 boots with the drive since the 32 KiB cap (journal), mostly within ms of
attach; read-only stress ≈ 12 GiB / 381k requests: 2 resets, 0 failed reads, CRCs identical; eMMC
same load 0 events. Cap active (`max_sectors_kb` 32), no over-current. Drive/USB 2.0 path behind the
FE1.1s + dwc2, not load or data. Next: a plain USB 2.0 stick in the same socket (no build); test 21
(dwc2 halt-reason logging) only if that still resets, not built.
Details: `../experiments/2026-12-04_1300_gadget-console-and-pendrive-resets.md`.

## Test 21 = test 20 + TUN and policy routing; Tailscale on the box (2026-12-03)

Config only: `NET_CORE`, `TUN`, `IP_ADVANCED_ROUTER`, `IP_MULTIPLE_TABLES`, `IPV6_MULTIPLE_TABLES` (test 20 had
no `/dev/net/tun` and no `ip rule`); no new patch, DTBs identical, 329 tests OK. Image
`out/test21/plan-b/boot-planB-uart2.img`, sha256 `f3ef7b019464482df61411823115c1dc39270e422aa0b7ef002709451d8956e6`,
Rockchip id `d5ba6bf9996a9498de6e7bd5c9ac689982f18196`. Flashed with the flasher (before `6bba3d04…`, after
`f3ef7b01…`). Tailscale 1.106.3 armhf from pkgs.tailscale.com (key `2596A99E…957F5868`, `Signed-By=`),
`--accept-dns=false --netfilter-mode=off`, no Tailscale SSH / routes / exit node. Two drop-ins:
`TS_DEBUG_MAX_QUEUES=1` (tailscaled crash-looped: rx queues not in sysfs with `CONFIG_RPS` off) and
`Type=exec` (boot waited 3.7 s for it: userspace 16.6–17.5 s → 10.4–12.0 s). nftables: ssh on `tailscale0`
only from tailnet ranges; no inbound UDP; LAN 22 open, 80/8080 dropped. ssh over the tailnet works (direct).
5 plain reboots, `reboot loader` (12.2 s), override on/off: all back by themselves, tailscaled online
≈ 2.5 s after ssh; shutdown 4.8–8.2 s (was 4.4–6.8), 0 timeouts; ttyGS0 fix OK; protected areas unchanged.
Serial adapter dropped off USB at the flash: no `M2`/ROM-frame lines for test 21 yet.
To do by hand: disable key expiry in the admin console; re-plug the CP2102.
Details: `../experiments/2026-12-04_1400_tailscale-test21.md`, how-to: `tailscale.md`.

## 2026-12-03: the box as an always-on MCP hub (no build, nothing flashed; test 21)

mcp-gateway hub role on the box as unprivileged user `mcpgw` (linger, user services, `Restart=always`), whole
user capped (MemoryHigh 192M / MemoryMax 256M, TasksMax 256, CPUWeight 50); `mcpproxyd` cross-compiled for armv7
(no Go/git/dcg on the box; the hub has no backends of its own = no shell on the box). Funnel from the box (no admin
click needed: policy already grants it), only the MCP/OAuth paths; tailnet port 8766 for devices and approvals.
New in the gateway: remote approver (popups for the headless hub on the PC; `POST /approvals/<id>/trust`),
armv7/prebuilt installer path, hub-with-no-backends installer fix. On the box: `rk3188-tailnet-hosts` (tailnet
names in `/etc/hosts`; `--accept-dns=false` sent them to public DNS = the laptop's Funnel address). Main laptop
paired; via the public URL: fail closed without the PC, offline message 0.3 s, a hung laptop never froze the hub
(call fails after 60 s; status lags, L17), broken backend named with its reason. Old laptop offline all session:
not paired, per-chat choice not exercised. 5 plain reboots, `reboot loader` (13.3 s), override on/off: back by
themselves, hub up ≈ 4 s after ssh, 0 restarts; `multi-user.target` and ssh as before, "Startup finished"
10.9 → ≈ 16 s (the `mcpgw` user manager), shutdown 5.6–6.7 s, 0 kills; ttyGS0 fix OK; memory 110 → ≈ 130 MiB used
(hub user 27 MiB); nftables unchanged; protected areas unchanged. No serial (CP2102 disconnected).
Details: `../experiments/2026-12-04_1500_mcp-hub-on-box.md`, how-to: `mcp-hub.md`.
