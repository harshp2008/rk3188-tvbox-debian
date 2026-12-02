# Experiment: why a soft reboot never comes back (test 9)

**Status: laptop work DONE, test 9 built, NOT flashed, NOT tried on the box.**
The box was only **read** in this session, over the USB link
(192.168.7.2, ssh, test-8 kernel): `uname`, `/proc/cmdline`, `dmesg`,
debugfs `clk_summary`, and `devmem` **reads** of CRU, GRF, PMU and the first
SRAM words. No register writes, no reboot, no flash, no serial port opened.
Nothing pushed.

## Metadata

| | |
|---|---|
| Date | 2026-12-02 |
| Session | ≈ 18:58 IST (first command) – see end commit |
| Prompt | CC-eth-reboot-root-cause |
| Model / effort | Opus 5.5 (claude-opus-5-5) / high |
| Workspace | <repo>, branch `master`, no remote |
| Start commit | `5148a4b` (Test 8: large-frame loss = RTL8201F RMII TX sampling offset) |
| **Revert point** | **`5148a4b`**: `git reset --hard 5148a4b` undoes this session (patch 0015, test-9 config/os-release, `tests/test_test9.py`, the two relaxed test-8 checks, `out/test9/`, this record, the doc sections). `src/` then still contains 0015: reverse it (`patch -p1 -R -d src/linux-6.18.66 < kernel/patches/0015-*.patch`) before rebuilding test 8. Revert point named in the prompt for the test-7/8 work: `b0d0b5a`. |
| End commit | the commit that adds this record (HEAD) |
| Inputs (read only) | vendor `data/images/kernel.img` (KRNL → 3.0.36 Image, kallsyms with `tools/vendor-kallsyms.py`, disassembled with the project objdump); the vendor **loader** `RK3188Loader(L)_V1.28.bin` from `~/tv-box-backup/kiui3188-20261201/_bk/backup.img` (offset 0x1000, sha256 `41913ae6…a0`, the one `flash-and-rollback.md` §5 names; RC4 per 512-B block, entries `FlashData` = DDR init, `FlashBoot` = loader); all `data/serial-*.log`; `data/box-dumps/proc-clocks.txt` (vendor clock tree); live box registers (table below); kernel 6.18.66 sources |
| Downloaded | nothing |

## The serial recorder

**Not running.** No process has `/dev/ttyUSB0` open (CP2102, `usb-Silicon_Labs_CP2102…`).
`data/serial-test7-test5kernel-uart2.log` was last written at **11:51:50**
(77,625 B, 1,082 lines; it ends with the test-6 kernel's Debian login on
ttyS2). So **none of today's reboot attempts (plain `reboot`, modes 0/2/3)
is in any log**: the facts about them are only what Harsh saw (lsusb).
The file's growth since its last commit (34,852 → 77,625 B) is left
uncommitted, as found. **The recorder must be restarted before the next box test.**

## Facts

### Vendor reboot path, in execution order (disassembled)

`kernel_restart` (VMA c04cc330):
1. `printk "RESTART_DEBUG…"`, `kernel_restart_prepare`: reboot notifiers →
   `rk3188_cpufreq_reboot_notifier_event` (CPU to its reboot frequency via
   `cpufreq_driver_target`), `ddrfreq_reboot_notifier_event`
   (`ddrfreq_set_sys_status(6)` = SYS_STATUS_REBOOT, then polls up to 10 s
   until the DDR clock equals its target); `system_state = 4`;
   `usermodehelper_disable`; `device_shutdown`; `syscore_shutdown`.
2. **`disable_nonboot_cpus()`**: each secondary core runs `platform_cpu_die`
   (cache flush, sets its "dead" bit, `wfi`) and CPU0 runs
   **`platform_cpu_kill` → `pmu_set_power_domain(cpu, 0)`**: CPUs 1–3 are
   **powered off** in PMU_PWRDN_CON.
3. `machine_restart` → `machine_shutdown` (`smp_send_stop`, nothing left to stop)
   → `arm_machine_restart`: IRQ/FIQ off, `setup_mm_for_reboot`, flush caches,
   `cpu_v7_proc_fin` (**caches off**), flush, `arch_reset` = `rk30_arch_reset`,
   then `mdelay(1000)` and `Reboot failed -- System halted` (no fallback reset).

`rk30_arch_reset` (c0497058), exactly:

| # | write | value | note |
|---|---|---|---|
| 1 | PMU_SYS_REG0 (PMU+0x40) | 0x5242c301 for `loader`/`bootloader`, 0x5242c303 `recovery`, **0 otherwise** | |
| 2 | PMU_SYS_REG1 (PMU+0x44) | **6** (BOOT_MODE_REBOOT; 3 for `charge`, 7 = panic) | |
| 3 | `dsb` | | |
| 4 | GRF_SOC_CON0 (GRF+0xa0) | 0x10000000 | clear bit 12 (remap) |
| 5 | CRU_MODE_CON (CRU+0x40) | 0x33030000 | APLL, CPLL, GPLL slow; DPLL untouched |
| 6 | `dsb` | | |
| 7 | CRU_GLB_SRST_SND (CRU+0x104) | 0xeca8 | |
| 8 | `dsb`, return | | no delay between steps; no FST write ever |

### Mainline 6.18 ARM reboot path

`kernel_restart` → `kernel_restart_prepare` (reboot notifiers: syscon-reboot-mode
writes PMU_SYS_REG0; `device_shutdown`) → `do_kernel_restart_prepare` →
`migrate_to_reboot_cpu` (disables CPU hotplug) → `syscore_shutdown` →
`machine_restart`: `local_irq_disable`, **`smp_send_stop()`** (secondaries
spin in `ipi_cpu_stop`: WFE loop, **still powered**), restart handlers
(Rockchip: callback, then `GLB_SRST_FST = 0xfdb9`). ARM's
`machine_shutdown()` (which would call `smp_shutdown_nonboot_cpus`) is not
called on a reboot, and `CONFIG_HOTPLUG_CPU` was off in tests 4–8.

### The live box (test-8 kernel, running; reads only)

| register | value | meaning |
|---|---|---|
| `/proc/cmdline` | `earlycon clk_ignore_unused pd_ignore_unused regulator_ignore_unused panic=0` | no clock is gated for being unused |
| PMU_PWRDN_CON (PMU+0x08) | 0x00000000 | all CPU power domains on |
| PMU_SYS_REG0 (PMU+0x40) | **0xc3524200** | the loader's "flag consumed, mode 0" value (see loader) |
| PMU_SYS_REG1 (PMU+0x44) | 0x00000000 | |
| GRF_SOC_CON0 (GRF+0xa0) | 0x0000180a | bit 12 (remap) = 1 |
| CRU_MODE_CON (CRU+0x40) | 0x00001001 | APLL, GPLL normal; CPLL, **DPLL slow** |
| CRU_CLKSEL26 (CRU+0xac) | 0x00000102 | **DDR from GPLL** /4 |
| clk_summary | gpll 891 MHz, **ddrphy 222.75 MHz** (gpll_ddr), dpll 24 MHz, apll 600 MHz, **sclk_uart2 1.8432 MHz from uart2_frac ← GPLL** | |
| SRAM 0x10080000 [0..1] | **e51ff004 60012000** | mainline trampoline `ldr pc, [pc, #-4]` → 0x60012000 = phys of this kernel's `secondary_startup` (`c0012000` in kallsyms) |

### The vendor loader (V1.28, the same version the box prints)

* **Entry code**: a core whose MPIDR is not 0 parks in `wfe; b .`. CPU0
  writes `24` to **SRAM word 0** (0x10080000), then (warm path)
  **PMU_PWRDN_CON = 0xe → CPUs 1–3 powered off**, sets the GRF remap bit,
  relocates itself.
* **Boot flag** (loader offset 0x19aa4): `flag = PMU_SYS_REG0; mode =
  (flag & ~0xff) == 0x5242c300 ? flag & 0xff : 0; PMU_SYS_REG0 = 0xc3524200 | mode`.
  Mode 1 = rockusb, 3 = recovery, 4 = no-recovery, 6/7 = wipe; **0 and
  `0x5242c300` both boot normally**. A separate value 0x1888aaff also selects rockusb.
  PMU_SYS_REG1 is not read next to these accesses.
* **The loader's own soft reset** (offset 0x3dc): DDR_PCTL SCTL
  (0x20020004) = 3 (**DDR to self-refresh**), ~4096-loop delay,
  **CRU_MODE_CON = 0x33330000 (all four PLLs, DPLL too)**, delay,
  GRF_SOC_CON0 = 0x10000000, CRU_GLB_SRST_SND = 0xeca8, `b .`.
  The DDR-init blob has a matching `SRX` (self-refresh exit) message.
* **`RK310B` is not in the DDR blob or the loader** → it is printed by the
  **boot ROM**. Test 4's 2,839 back-to-back `RK310B` banners after
  `reboot: Restarting system` mean the failure is **inside the ROM**,
  before any loader code (a cold boot prints one banner, then `DDR Version 1.04`).

### What was ruled out

| candidate | why not |
|---|---|
| Linux gating clocks the ROM needs (hclk_rom, imem, eMMC) | `clk_ignore_unused pd_ignore_unused` is on the command line |
| boot-flag value (0x5242c300 vs vendor 0) | loader code treats both as mode 0 |
| eMMC left in a bad state by Linux | eMMC node is disabled in our DT; the vendor kernel has no eMMC shutdown hook either |
| PMIC | `act8846_device_shutdown` is the power-off path, not used on reboot |

## Every difference, vendor vs. test 8 (patch 0011 mode 1)

| # | vendor 3.0.36 | test 8 | weight |
|---|---|---|---|
| 1 | **CPUs 1–3 powered off at the PMU** before the reset (`disable_nonboot_cpus`) | **powered, in a WFE loop**; SRAM base still jumps into the old kernel | **the one difference that can act inside the boot ROM** (see below) |
| 2 | no reset after SND; halt after 1 s | `udelay(10)` after SND, then the generic **FST 0xfdb9** | a second reset can land on a pending SND |
| 3 | PMU_SYS_REG1 = 6 | not written | the loader does not read it; parity only |
| 4 | PMU_SYS_REG0 = 0 (plain reboot) | 0x5242c300 | same meaning to the loader |
| 5 | caches off (`cpu_v7_proc_fin`), identity map | caches on | none expected for a reset write |
| 6 | reboot notifiers: CPU to reboot frequency, DDR to its reboot rate | no DVFS: CPU 600 MHz, DDR 222.75 MHz from GPLL | **DDR clock at reset:** 0x33030000 drops DDR to ~6 MHz on this box; which PLL the vendor's DDR was on at that moment was **not determined** |
| 7 | console UART2 on xin24m (vendor clock dump) | UART2 on GPLL via frac | slowing GPLL garbles our console after that write |
| 8 | (loader's own reset: DDR self-refresh, DPLL slow too, delays) | none of that | the vendor kernel does not do it either |

## Hypothesis (reasoned, not proven on the box)

The PMU is not reset by a soft reset (that is why PMU_SYS_REG0 carries the boot
flag), so on test 4–8 CPUs 1–3 are still powered when CRU_GLB_SRST_* resets
the SoC. They restart in the boot ROM next to CPU0. Both kernels' RK3188 SMP code
relies on the ROM sending a powered secondary core to the start of the SRAM.
The vendor copies a 16-byte `rk30_sram_secondary_startup` there and powers the
core on, and mainline does the same with its trampoline. On test 8 that address
holds `ldr pc` → the old kernel's `secondary_startup`, so after the reset three
cores run stale kernel code from DDR (or, once CPU0's ROM loads the DDR-init
blob into SRAM, that blob) while CPU0's ROM tries to boot. That fits a failure
inside the ROM (the `RK310B` loop, maskrom 2207:310b with FST) and a hang with
SND. The vendor never has that situation (cores off), and the loader goes out of
its way to avoid it (cores off, SRAM word 0 overwritten, non-zero cores parked).
**Not proven:** what the ROM does with a powered secondary core (the ROM was not
read, to avoid any bus risk on the running box), and whether difference 6 (DDR
at ~6 MHz for the last instructions) also matters.

## Test 9 = test 8 + patch 0015 + `CONFIG_HOTPLUG_CPU=y`

* **Restart-prepare handler** (after `device_shutdown`, before
  `migrate_to_reboot_cpu`, process context): `remove_cpu()` for CPUs 1–3 →
  mainline `rockchip_cpu_die` (coherency exit, WFI) + `rockchip_cpu_kill`
  (core reset assert, PMU power-off). Same as the vendor's step 2. Switch:
  `/sys/module/clk_rk3188/parameters/restart_cpus_off` (1 default, 0 = test-8 behaviour).
* **Restart callback, mode 1 = vendor sequence exactly**: PMU_SYS_REG1 = 6,
  `dsb`, GRF_SOC_CON0 = 0x10000000, CRU_MODE_CON = 0x33030000, `dsb`,
  GLB_SRST_SND = 0xeca8, `dsb`. **No FST afterwards**: it waits ~1 s and
  halts like the vendor. Modes 0/2/3 unchanged in content (FST).
* The last two writes (MODE_CON, reset) run from **one 32-byte I-cache line**
  (8 instructions, no loads, no stack), pre-loaded by a dry run on a dummy
  buffer, so nothing is fetched from DDR after it drops to ~6 MHz.
* The console UART is switched to xin24m (divisor 13) just before the PLL write
  (where the vendor had UART2), so a line after it stays readable.
* **Logging**: `kiui-rst:` lines. In restart-prepare via `pr_emerg`; in the
  callback polled straight into the console UART (IRQs off, one CPU) plus
  `printk_deferred` for the kernel log. At boot: `kiui-rst: test-9 restart
  path ready: console UART 2 …, restart-prepare registered, cpus 4, CPU hotplug on`.

### What to expect on the serial console (`reboot`, defaults)

```
reboot: ...                                (systemd)
kiui-rst: P0 restart-prepare: online 0-3, PMU_PWRDN_CON 00000000 PWRDN_ST ..., PMU_SYS_REG0 5242c300 REG1 00000000
kiui-rst: P0 restart-prepare: GRF_SOC_CON0 0000180a (remap 1), CRU_MODE_CON 00001001, CLKSEL26 00000102 (ddr from GPLL), SRAM[0..1] e51ff004 60012000
kiui-rst: P1 CPU1: offline + PMU power-off (vendor: disable_nonboot_cpus -> platform_cpu_kill)
   (a kernel line "CPU1: cpu didn't die" here would mean the core did not stop)
kiui-rst: P2 CPU1: remove_cpu -> 0, PMU_PWRDN_CON 00000002 PWRDN_ST ...
   ... same for CPU2 (00000006) and CPU3 (0000000e)
kiui-rst: P3 after offlining: online 0, PMU_PWRDN_CON 0000000e ...
reboot: Restarting system
kiui-rst: A0 restart callback: restart_mode 1, restart_cpus_off 1, running on CPU0
kiui-rst: A1 before: ...  (two lines)
kiui-rst: B1 write PMU_SYS_REG1 (PMU+0x44) = 00000006 ...
kiui-rst: B2 PMU_SYS_REG1 now 00000006, PMU_SYS_REG0 5242c300
kiui-rst: C1 write GRF_SOC_CON0 (GRF+0xa0) = 10000000 ...
kiui-rst: C2 GRF_SOC_CON0 now 0000080a
kiui-rst: D1 console UART 2 -> xin24m (CLKSEL15 = 03000200, divisor 13) ...
kiui-rst: D2 console UART now on xin24m: CLKSEL15 000002xx
kiui-rst: E1 next, back to back: CRU_MODE_CON = 33030000 (...), CRU+0x104 = 0000eca8, then the reset. Nothing more should print.
<ROM> RK310B DDR Version 1.04 20130517 / In / ... / Boot ver: 2013-11-21#1.28 / start_linux / Starting kernel
Linux version 6.18.66-kiui-test9 ...
```

How to read the outcome:

| what the log shows | meaning | next |
|---|---|---|
| E1, **one** ROM banner, loader, test 9 boots | **fixed**: powered secondaries were the cause | keep; then try `reboot loader` (expect 2207:310b **and** the loader banner) |
| P2 `remove_cpu -> ` non-zero, or P3 PMU_PWRDN_CON ≠ 0000000e | the fix did not take effect | send the log; nothing learned about the cause yet |
| E1, then `RK310B` repeated / nothing more and 2207:310b | ROM still fails with CPUs 1–3 off → hypothesis wrong or incomplete | next suspect = difference 6 (DDR clock / self-refresh as the loader's own reset does): needs a new build; **no blind retries** |
| E1, then silence, no USB device | SND reset hung with CPUs off | power cycle; then `echo 3 > …/restart_mode` (remap + slow + FST, cores still off) is a no-flash comparison |
| `F1 STILL RUNNING ~1 s after the reset write` | the reset write had no effect within 1 s | send the log (MODE_CON/GRF values are in it) |
| ROM banner + loader banner, then the loader stops in rockusb | boot flag path | look at the B2 line's PMU_SYS_REG0 |

Telling maskrom from the loader's rockusb mode (both are 2207:310b): the
serial log (maskrom prints only `RK310B`; the loader prints its banner first),
or `rkflashtool p` (read only; answers only in loader mode).

## Build and checks (laptop)

| check | result |
|---|---|
| patch stack | 0011 then 0015 applied to `clk-rk3188.c` from the pristine `linux-6.18.66.tar.xz`: rc 0, no fuzz, result **byte-identical** to `src/` |
| single-file compile, W=1 | 0 warnings |
| box build (initramfs + kernel + 4 DTBs + images) | 19:18:04–19:26:21, **0 warnings**, 0 config mismatches |
| config test 8 → 9 | `LOCALVERSION`, `HOTPLUG_CPU` n→y, and selected by it `GENERIC_IRQ_MIGRATION`, `HOTPLUG_CORE_SYNC`, `HOTPLUG_CORE_SYNC_DEAD` |
| `rk3188_reset_tail` in vmlinux | at `c02d4b00` (32-byte aligned), 8 instructions `str dsb str dsb mov subs bne bx` |
| zImage | 6,395,864 B, sha256 `c681f887e6d428fcd3fff39d1cb7a4691919cfaf326ab9a5dbe7fde412040110` |
| DTBs | byte-identical to test 8's (all four) |
| **`out/test9/plan-b/boot-planB-uart2.img`** | sha256 **`14af83b8514ac3b852110651b287ebdc04eb019a5c584ca86b2d9578afe20cdf`**, Rockchip id **`0fd5ddfcb6b3fd00188c16d98348d3955f4d2736`**, verify-android OK |
| `…-uart0.img` | `d3615ff0d6a96c2016680f140f12ff3367baaaa28a5dd9e469443c61ebf83c75`, id `8d20d25e…0533` |
| `…-uart1.img` | `590b16e200c826e4eed50a495468d91fd3e1f81f02602ad05b57f0d45d7cbffd`, id `62232a08…6250` |
| `…-uart3.img` | `46ca37edb51a772619988f85767e417eb5ed292e68fc7c489aea0862c6f70f1c`, id `e27a3ca7…a791` |
| older images | `out/SHA256SUMS` all OK (test 8 lines unchanged) |
| tests | `bash tests/run-all.sh`: **ALL CHECKS PASSED**, 165 tests, 2 skipped; 17 new in `test_test9.py` |
| not tested | anything on real hardware; QEMU (no RK3188 model, change is RK3188-only) |

## Running log

### Done
- [x] Recorder state checked (dead since 11:51:50; no process on ttyUSB0).
- [x] Vendor `kernel_restart`, `arm_machine_restart`, `rk30_arch_reset`, both reboot notifiers, `platform_cpu_kill/die`, `boot_secondary`, `act8846_device_shutdown` disassembled.
- [x] Vendor loader extracted from the backup and decrypted; boot-flag, entry and reset code read.
- [x] Live box registers read (no writes).
- [x] Patch 0015, config (HOTPLUG_CPU, -kiui-test9), os-release, `tests/test_test9.py`; test-8 checks that pinned "current build" relaxed to ≥ 8.

### To do
- [ ] Harsh: restart the serial recorder; flash test 9 (go-ahead given separately); `reboot` once; send the log.
- [ ] Not done here: QEMU smoke (no RK3188 model; the change is RK3188-only, the QEMU tag stays test8).
- [ ] Open: what the boot ROM does with powered secondaries; the vendor's DDR PLL at reboot time.

### Bugs (in the order found)
1. dcg guard blocked a redirect to a path in a shell variable and an objdump
   call whose `-D -b` it read as git-branch flags; redone with literal paths
   and a Python wrapper (`subprocess`), nothing forced past the guard.

## Decisions made without asking
1. One functional change for the cause (CPUs off) plus vendor parity for the
   register sequence (PMU_SYS_REG1, no FST after SND). The loader's DDR
   self-refresh step is **not** added (the vendor kernel does not do it; it
   would be a second, unreasoned variable).
2. Console UART moved to xin24m before the PLL write: only for readable logs,
   and it is where the vendor had UART2.
3. `restart_cpus_off` and `restart_mode` stay run-time switches, so a later
   comparison needs no flash.
4. No commit trailers (your rule).

---

## Follow-up 2026-12-02 ≈ 19:55–20:15 IST: test 9 on the box → test 10 (prompt CC-eth-reboot-ddr-clock)

Revert point for this follow-up: the commit before it (`781a95c`); the prompt's
named point is `b0d0b5a`. Box access: one read-only ssh session (uname, uptime,
`devmem` of PMU_SYS_REG0; a `devmem` read of the boot ROM at `0x101027fc`
gave **Bus error** → the ROM is not readable from Linux, nothing further was
tried there). Nothing flashed, nothing written.

### What `data/serial-test10-test9kernel-uart2.log` actually shows

The recorder (`cat /dev/ttyUSB0`, PID 1793161) was running the whole time and
still is. Every step printed as predicted: P0–P3 (`remove_cpu -> 0` ×3,
`PMU_PWRDN_CON 0000000e`), A0–A1, B1–B2, C1–C2 (`GRF_SOC_CON0 now 0000080a`),
D1–D2, E1. **After E1 there are 25 ROM frames** `\xd2RK310B\xd2` (they look like
noise in a terminal), then **silence**, then a `0x00` byte (the line dropping
when power is cut) and a cold boot (`In / 3 3 DDR3`, no `SRX`). So:

* **The reset write executed** and the SoC did reset: the boot ROM ran and
  printed. It did not hang between the GPLL write and the reset.
* **CRU+0x104 is GLB_SRST_SND** (mainline `RK2928_GLB_SRST_SND`; the vendor
  kernel and the vendor loader both write 0xeca8 there; the ROM banner follows
  it in the log).
* The last writes ran from one 32-byte I-cache line (`c02d4b00`, checked in
  vmlinux), and they did complete. The failure is after the reset, inside the
  ROM: it made 25 attempts and then stopped making any (no more frames, no USB device).

### Every warm reset in the captures (script over all `data/serial-*.log`)

| capture | reset by | ROM frames before `DDR Version` | `0x00` (power cut) before it | blob path | result |
|---|---|---|---|---|---|
| test 2 (`serial-test2-planB…`) | **vendor loader** (`rkflashtool b` from rockusb) | **7,423** | no | **SRX** | **came back by itself** |
| test 4 capture, 1st | **vendor loader** (`rkflashtool b`) | (frames cut by the capture start) | no | **SRX** | **came back by itself** |
| test 4 capture, after `reboot` | mainline (FST, PLLs running, CPUs on) | 2,840 | no | normal | booted; a power cut is not visible but not excluded |
| **test 9** | vendor-kernel sequence (SND, A/C/G PLLs slow, DDR active) | **25, then nothing** | **yes** | normal | **hung** |

**A long run of `RK310B` frames is normal after a warm reset on this box**
(the ROM retries; the loader's own reset needed 7,423 of them). The earlier
reading of test 4 ("loop until power was removed") was wrong: that capture
continues into a test-4 boot. That also means the "2207:310b, never
continues" seen with modes 0/2/3 may have been the ROM's retry phase cut short by
the power cycle. How long each attempt takes is not known (`cat` has no timestamps).

### The DDR-init blob after a warm reset (FlashData, disassembled; it runs at 0x10080800)

* Entry `0x10080810`: returns without printing if its own magic is missing, or if
  **PMU_SYS_REG0 == 0xEF08A53C** (the ROM's "download" magic). Then it sets the
  PLLs and calls `main`, which **first** prints `DDR Version`, then `In`.
* `main` then tests **PMU_SYS_REG2 (PMU+0x48) != 0** → prints `SRX` and restores
  the controller from the DDR configuration saved there (the blob writes it on
  every cold boot; on the box it is `0x00006aa1`) **assuming DDR is in
  self-refresh**. PMU_SYS_REG2 survives an SND reset, so **after every warm reset
  that keeps the PMU, the blob takes the SRX path**.
* Only the vendor loader's reset routine puts DDR into self-refresh first
  (DDR_PCTL SCTL = 3). The vendor kernel never touches PMU_SYS_REG2 or
  DDR_PCTL SCTL (searched: no literal, no PMU+0x48 store). The vendor kernel's
  plain reboot was **never observed** on this box. "adb reboot bootloader → 2207:310b"
  is the same ID as the ROM's own download mode.

### Where test 9 fails, and what is and isn't known

* Known: the failure is in the boot ROM, before the DDR blob prints anything.
  The ROM made 25 attempts and then stopped, with no USB. The only warm reset logged to come
  back by itself through SND is the loader's routine. Its differences from test 9:
  **DDR into self-refresh before anything else**, all four PLLs slow (DPLL is
  already slow here, so no change), a ~4096-iteration delay after each of those
  two writes, the remap clear right before SND, no PMU_SYS_REG1 write, and no
  console-UART clock change.
* Not known: what exactly the ROM does on its 26th attempt (the ROM cannot be
  read from Linux). So "DDR self-refresh" is the best-evidenced difference,
  **not a proven cause**. It is also required on its own grounds: the blob's
  SRX path, which every SND warm reset takes here, assumes it.

Read on the box (test 9 running, read only): DDR_PCTL STAT (0x20020008) =
`0x00000003` (access), SCTL (0x20020004) = `0x00000002` (last command GO),
PMU_SYS_REG2 = `0x00006aa1`. This matches the uPCTL layout the loader routine writes.

### Test 10 = test 9 + patch 0016 (`restart_mode` 4, default)

The vendor loader's routine (FlashBoot 0x3dc), instruction for instruction,
copied to **SRAM 0x10086000** (above the DDR blob, which ends at 0x10083200)
and run from there, as the loader does. That way nothing is fetched from DDR
after it goes to sleep:
`SCTL = 3` → 4096 loops → console marker **`S` + DDR_PCTL STAT** (want `S5` =
low power) → wait for UART empty → `CRU_MODE_CON = 0x33330000` → 4096 loops →
`GRF_SOC_CON0 = 0x10000000` → `GLB_SRST_SND = 0xeca8` → spin. Before that, still
in C: a dry run of the SRAM copy on SRAM dummy registers (checked: the dummy
MODE_CON/SND slots must read 33330000/0000eca8), one read of every real target
register (TLB), and console drain. CPUs 1–3 still powered off first.
No PMU_SYS_REG1 write, no UART clock change (loader parity). Modes 0–3 unchanged.

New log lines: at boot `kiui-rst: test-10: restart_mode 4, DDR_PCTL STAT 00000003,
PMU_SYS_REG2 00006aa1, SRAM routine area …`. At reboot, after P0–P3 and A0–A1,
which now include `DDR_PCTL STAT … PMU_SYS_REG2 …`:
```
kiui-rst: G1 mode 4 = vendor loader reset routine, copied to SRAM 10086000 (152 bytes)
kiui-rst: G2 dry run in SRAM done: dummy SND slot 0000eca8 (want 0000eca8), dummy MODE_CON slot 33330000 (want 33330000)
kiui-rst: G3 next, from SRAM: DDR_PCTL SCTL = 3 (STAT now 00000003), 4096 loops, prints S<STAT> (want S5), ...
kiui-rst: G4 after that: ROM frames (RK310B), possibly thousands for seconds to minutes, then 'DDR Version ... In / SRX'. ...
S5
<RK310B frames ...>  DDR Version 1.04 20130517 / In / SRX / DDR3 / ... / Boot ver / start_linux / Linux version 6.18.66-kiui-test10
```

| log | meaning |
|---|---|
| `S5`, frames, `DDR Version … In / SRX`, test 10 boots | **fixed** (the loader recipe works from Linux too) |
| `S5`, frames keep coming for minutes | ROM still retrying; keep waiting (test 2 needed 7,423) |
| `S5`, ≤ a few dozen frames, then silence | same failure as test 9 with DDR asleep → DDR state is not the cause; next suspect from this list: PLL/CRU state left by Linux. **No blind retries** |
| `S` + other digit (e.g. `S3`) | DDR did not reach low power; reset still sent; read the rest |
| nothing after G4, no `S` | hung inside the SRAM routine before the marker (SRAM execution or DDR_PCTL access) |
| `S5` and nothing at all after it | hung between the PLL write and the reset (the case test 9 was suspected of) |
| `G0 mode 4 not possible` | falls back to the test-9 sequence |

### Build and checks (test 10)

| check | result |
|---|---|
| patch stack | 0011 → 0015 → 0016 on the pristine `clk-rk3188.c`: rc 0, byte-identical to `src/` |
| compile (W=1) / box build | 0 warnings; build 20:06:46–20:07:23 (incremental), 0 config mismatches |
| config test 9 → 10 | only `LOCALVERSION` |
| `rk3188_sram_reset` | `c02d4b20`, 152 bytes, 8-byte aligned, position independent (no literal pool) |
| zImage | 6,396,288 B, sha256 `5568934506011d1e7fb61ed5bac19d877ace04f011aa3fc11cd838690dc2a664` |
| DTBs | identical to test 9's |
| **`out/test10/plan-b/boot-planB-uart2.img`** | sha256 **`bb5bcbb3640794169cad79d4d7bc63015a902fd88cdd111585f36b278eecd4ad`**, Rockchip id **`61853c1b26685bf29e0549bc675c894018f8d6be`**, verify-android OK |
| `…-uart0/1/3.img` | `8ae7d6c9…6798`, `bac7c3f3…48ed`, `f92442ee…50dc` |
| tests | `bash tests/run-all.sh`: ALL CHECKS PASSED, 183 tests, 3 skipped; `tests/test_test10.py` new; test-9 checks that pinned the current build relaxed to ≥ 9 |

### Decisions made without asking (follow-up)
1. Mode 4 is an exact copy of the loader's routine (order, delays, 0x33330000)
   rather than test 9 plus a self-refresh step: that is the only SND warm reset
   with a logged recovery. The one addition is the `S<STAT>` marker, written before
   the PLL write so it stays readable.
2. Executed from SRAM (as the loader does) rather than from an I-cache line: no
   cache or TLB assumptions about DDR after SCTL = 3.
3. Default changed to 4; 0–3 kept for no-flash comparisons.

---

## Follow-up 2026-12-02 ≈ 21:00 IST: test 10 on the box (prompt CC-eth-reboot-rom-retry-stop)

Revert point: the commit before this follow-up (`f9ec4cb`); the prompt's named
point is `b0d0b5a`. Box access: read-only ssh (test 10 running): `uname`, CPU
online mask, `devmem` reads of CRU_SOFTRST_CON0 (0x20000110) = `0x00000000`
and PMU_PWRDN_CON = `0x00000000`, the two module parameters (`restart_mode` 4,
`restart_cpus_off` 1). Nothing written, nothing flashed, no new build.

### `data/serial-test11-test10kernel-uart2.log`, raw bytes after G4

```
...Do not cut power while they keep coming.\r\n
S5                                            <- DDR_PCTL STAT = 5: DDR in self-refresh
\xd2RK310B\xd2 x 24                            <- boot ROM, 24 attempts
(silence, > 8 min)
\xff x 64                                     <- the line while power is off/on
\xd2RK310B\xd2DDR Version 1.04 ... In / 3 3 DDR3 / ... Memory OK   <- cold boot (no SRX: PMU was reset)
```
No other byte between the 24th frame and the `0xFF` run. The routine from SRAM
did everything up to and including the reset: `S5` printed, then the ROM ran.

**Test 9 stopped after exactly 24 frames as well.** The 25th frame counted
earlier comes after its `0x00` power-cut byte. Two different reset sequences
gave the same, deterministic stop:
* test 9: DDR active, PLLs A/C/G slow, PMU_SYS_REG1 = 6, UART on xin24m;
* test 10: DDR in self-refresh, all four PLLs slow, loader delays.

So the reset sequence, DDR included, is not what stops the ROM. The ROM's
retrying is not blind: it ran 7,423 times (test 2) and 2,840 times (test 4)
and came back, and here it stops at 24. Without the ROM code (not readable
from Linux) the condition it checks cannot be named.

### What tests 9 and 10 share that the good resets don't

| warm reset | CPUs 1–3 at reset time | CRU_SOFTRST_CON0 bits 4–6 (SRST_CORE1..3) | outcome |
|---|---|---|---|
| test 2: loader `rkflashtool b` | powered **off** (loader entry: PMU_PWRDN_CON = 0xe) | not asserted (loader never writes them) | came back by itself, 7,423 frames |
| test 4: mainline FST | powered **on** (WFE) | not asserted | came back, 2,840 frames |
| tests 9 and 10: our offlining | powered **off** | **asserted** | 24 frames, then stuck |

* Vendor kernel (`platform_cpu_kill` → `pmu_set_power_domain` → SRAM routine at
  `0xfef01a10`, disassembled from image `0xc0ba2910`): sets the core's bit in
  PMU_PWRDN_CON, waits for PWRDN_ST, nothing else. **No CRU core reset.**
* Mainline `rockchip_cpu_kill` → `pmu_set_power_domain(cpu, false)`: because the
  rk3188 cpu nodes have `resets = <&cru SRST_COREn>`, it first
  **asserts SRST_CORE1..3** (CRU_SOFTRST_CON0 bits 4–6, ids 4/5/6) and leaves
  them asserted after the power-off. It deasserts them only when it powers a core on again.
* The CRU is not (fully) reset by GLB_SRST_SND (that is why the vendor and the
  loader put the PLLs in slow mode first). If the soft-reset register survives too,
  the ROM starts with CPUs 1–3 powered off **and held in reset**, a state
  neither the vendor kernel nor the loader ever produces.

This is the best explanation, not a proof. Two things are unknown: whether
CRU_SOFTRST_CON0 survives SND, and what the ROM does with secondary cores. It is
the only difference I can find that tests 9 and 10 share and tests 2 and 4 lack.
The dry-run question: the dry run proves the SRAM copy executes and writes the
right values to the right offsets. The real run's `S5` and the ROM frames that
follow prove the real writes landed. And test 9 stopped the same way with
different writes, so the write path is not the issue.

### Live test, no flash (test 10 as flashed)

Makes the CPU state exactly the loader's (off, reset released). Everything else
is identical to the failed run:

```
echo 0 > /sys/devices/system/cpu/cpu1/online
echo 0 > /sys/devices/system/cpu/cpu2/online
echo 0 > /sys/devices/system/cpu/cpu3/online
/run/rk3188/bin/devmem 0x20000110 32          # expect 0x00000070: SRST_CORE1..3 asserted
/run/rk3188/bin/devmem 0x20004008 32          # expect 0x0000000E: CPUs 1-3 powered off
/run/rk3188/bin/devmem 0x20000110 32 0x00700000   # release SRST_CORE1..3 only (mask bits 20-22, values 0)
/run/rk3188/bin/devmem 0x20000110 32          # expect 0x00000000
/run/rk3188/bin/devmem 0x20004008 32          # still 0x0000000E
reboot                                        # restart_mode 4 as before; P1/P2 lines skip offline CPUs
```

| result | meaning | next |
|---|---|---|
| ROM frames continue past 24 (hundreds+), then `DDR Version … SRX`, boot | **the asserted core resets were the cause** | test 11: release SRST_CORE1..3 after offlining (one change in the restart-prepare handler) |
| 24 frames, then silence again | core resets are not it | next: `restart_cpus_off=0` with mode 4 (CPUs stay on, as in test 4), also no flash |

Alternative (the prompt's item 4), also no flash: `echo 0 > /sys/module/clk_rk3188/parameters/restart_cpus_off; reboot`.
It changes two things at once (CPUs stay powered **and** their reset is never
asserted) and brings back the stale SMP trampoline, which test 4 got through.
Better as the second experiment.
