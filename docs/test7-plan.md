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

## 0. Before flashing (on test 6) — DONE 2026-12-02 except check C

Results (details: the experiment record): box TX loses 8.27 % of 1514-B
frames to UFLO (0.26 MB/s); MTU 1266 → 7.10 % of 1280-B frames (the size
idea is dead, MTU is no workaround; one run hung TX until the watchdog);
PERI priority 0xa alone → 10.30 % (no help). The loader leaves CPU1R/CPU1W
at priority 0xF, CPU0 0x8, PERI 0x4.

Still open, no reflash, reverted by a reboot — **check C, the full vendor set**:
```bash
for a in 0x1012a008 0x1012a088 0x1012a108; do devmem $a 32 0; done
devmem 0x1012c008 32 0xa
```
then one run of `tools/box-tx-check.sh C-vendor-qos data/box-test6-prechecks`
from the laptop (it needs the http.server and `/dev/shm/up.bin`, see its header).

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

## 3. Variants, in this order (changed after the test-6 checks)

| run | commands | what it decides |
|---|---|---|
| A (as booted: `vendor-qos` on = CPU 0, PERI 0xa) | – | if check C was not run: the full vendor QoS set. UFLO ≪ 8 % → bus priority is the cause |
| E | `ethtool --set-priv-flags end0 tx-retry on` | the practical fix: transfer at near wire speed even if UFLO remains; `tx_uflo_lost` ≈ 0 |
| F | `ethtool --set-priv-flags end0 tx-sram on` (tx-retry off) | UFLO → 0: DDR read latency is the cause; unchanged: AHB/PERI side or the MAC. If traffic stops, switch it off |
| B | `ethtool --set-priv-flags end0 vendor-qos off` | only if A helped: UFLO must come back (causality) |
| C | `echo 15 > /sys/module/emac_rockchip/parameters/qos_peri`, then vendor-qos off → on | only if A helped: does more PERI priority help more |
| G | `echo 200 > /sys/module/arc_emac/parameters/pollrate; ip link set end0 down; ip link set end0 up` | vendor poll rate; low expectation |

Several flags at once: `ethtool --set-priv-flags end0 vendor-qos on tx-retry on`.
Send back: the serial log, `dmesg`, `diag qos`, and the before/after files per run.
