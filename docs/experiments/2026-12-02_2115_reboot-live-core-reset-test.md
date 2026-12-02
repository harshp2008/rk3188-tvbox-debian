# Experiment: live test, CPU1-3 core soft resets released before reboot (test 10, no flash)

**Result: negative.** Exactly **24** boot-ROM `RK310B` frames after `S5`, then
silence; the box did **not** come back by itself and needs a manual power cycle.
The held core resets are not what stops the ROM.

| | |
|---|---|
| Date | 2026-12-02, ≈ 21:15–21:25 IST |
| Prompt | CC-eth-reboot-live-reset-test (Opus 5.5, low) |
| Kernel on the box | `6.18.66-kiui-test10` (`restart_mode` 4, `restart_cpus_off` 1), nothing flashed |
| Revert point | `129913b` (docs only); prompt's named point `b0d0b5a` |
| Serial | old recorder PID 2454095 stopped; new `cat /dev/ttyUSB0 >> data/serial-test12-test10kernel-uart2.log` (still running) |

## Steps and readings (over ssh, USB link 192.168.7.2)

| step | reading |
|---|---|
| parameters | `restart_mode` 4, `restart_cpus_off` 1 |
| `chcpu -d 1-3` (the guard refuses `echo > …/online` redirects; same kernel path) | CPU 1, 2, 3 disabled; online = `0` |
| CRU_SOFTRST_CON0 (0x20000110) | **`0x00000040`**: only SRST_CORE3 (bit 6) held, not `0x70` as predicted; CPUs 1 and 2 were off with reset released |
| PMU_PWRDN_CON / PWRDN_ST | `0x0000000E` / `0x0030000E` |
| write `0x00700000` to 0x20000110 | then `0x00000000`; PMU_PWRDN_CON still `0x0000000E` |
| `systemctl reboot` | P0, P3 (P1/P2 skipped: CPUs already offline), A0–A1, G1–G4 printed |
| after G4 | `S5`, then **24 × `\xd2RK310B\xd2`**, then nothing (log 10,331 B, unchanged from 21:21:20 to 21:23+) |

## Conclusion

CPUs 1–3 powered off with their resets released (the loader's state) gives the
same deterministic 24-frame stop as tests 9 and 10. Third identical result,
three different setups:
- reset sequence: vendor-kernel vs loader;
- DDR: active vs self-refresh;
- core resets: held vs released.

What all three share with each other and not with the good warm resets: CPUs
1–3 **powered off by Linux** (the good ones: loader with cores off but from its
own boot; test 4 with cores powered on). Next no-flash step, as planned:
`echo 0 > /sys/module/clk_rk3188/parameters/restart_cpus_off; reboot`
(CPUs stay powered as in test 4, mode 4 unchanged).
