# Experiment: live test, CPUs 1-3 left powered at reboot (test 10, restart_mode 4, no flash)

**Result: negative.** `S5`, then exactly **24** boot-ROM `RK310B` frames, then
silence. The box did **not** come back by itself; it needs a manual power cycle.
Powering CPUs 1–3 off is not what stops the ROM.

| | |
|---|---|
| Date | 2026-12-02, ≈ 21:25–21:31 IST |
| Prompt | CC-eth-reboot-cpus-powered-test (Opus 5.5, low) |
| Kernel | `6.18.66-kiui-test10`, after a power cycle; nothing flashed |
| Revert point | `fd652f5`; prompt's named point `b0d0b5a` |
| Serial | test-12 recorder stopped (that file ends at 45,610 B with the power-cycle boot); new `cat /dev/ttyUSB0 >> data/serial-test13-test10kernel-uart2.log` (still running) |

## Steps and readings

| step | reading |
|---|---|
| `echo 0 >> …/clk_rk3188/parameters/restart_cpus_off` (append form: the guard refuses `>`; same sysfs write) | read back `0`; `restart_mode` `4` |
| CPUs | `nproc` 4, online `0-3`, PMU_PWRDN_CON `0x00000000`, CRU_SOFTRST_CON0 `0x00000000` |
| `systemctl reboot` | `P1 restart_cpus_off=0: CPUs 1-3 stay powered`; A1: `PMU_PWRDN_CON 00000000` (online 0: the other CPUs were stopped by `smp_send_stop`, still powered) |
| after G4 | `S5`, **24 × `\xd2RK310B\xd2`**, nothing more (log 9,940 B, unchanged 21:27:41 → 21:31) |

## The four 24-frame stops so far

| run | CPUs 1–3 | core resets | DDR | sequence | frames |
|---|---|---|---|---|---|
| test 9 | off | held | active | vendor kernel (A/C/G slow, SND) | 24 |
| test 10 | off | held (CPU3) | self-refresh | loader (all slow, SND) | 24 |
| live 1 | off | released | self-refresh | loader | 24 |
| live 2 (this) | **powered** | released | self-refresh | loader | 24 |

Good warm resets: test 2, the loader's own reset from its rockusb mode (7,423
frames, then SRX boot), and test 4, mainline FST with PLLs running and DDR
active (2,840 frames, then boot).

**CPUs, core resets, DDR state and reset sequence are all ruled out.** The
common factor of the four stops is a running Linux 6.18 kernel that ends in
**SND** (GLB_SRST_SND = 0xeca8). Test 4 is the only Linux reset that came back,
and it used **FST** (0xfdb9). Next candidates: FST instead of SND
(`restart_mode` 0 or 2, no flash), and state Linux leaves that SND keeps but
FST resets (GRF iomux/USB PHY/GPIO, CRU dividers and gates).
