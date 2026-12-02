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
