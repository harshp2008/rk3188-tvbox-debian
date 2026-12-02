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

## 0. Before flashing (still on test 6, no reflash)

```bash
ethtool -S end0 > /tmp/s0.txt
devmem 0x1012c008 32            # PERI QoS priority the loader left
devmem 0x10128014 32            # memory scheduler +0x14
```
A: MTU test (frames ≤ 1280 B never failed on test 6):
```bash
ip link set end0 mtu 1266
```
then the 20 MB download (section 2), then `ip link set end0 mtu 1500`.
B: vendor QoS by hand: `devmem 0x1012c008 32 0xa`, 20 MB download again, `ethtool -S end0`.

## 1. Test 7 boot

`dmesg | grep -i -E "AXI QoS|GRF_IO_CON3|tx-sram"` must show
`AXI QoS at probe: PERI <x> … now PERI a CPU0 0 msch 3f`. Note the probe values.
Then `diag qos` and `ethtool --show-priv-flags end0`.

## 2. The measurement (repeat for every variant)

```bash
ethtool -S end0 > /tmp/before.txt
# box: a 20 MB file from tmpfs (no USB-stick reads during the transfer)
head -c 20000000 /dev/urandom > /dev/shm/20m.bin
# laptop:
scp root@<box>:/dev/shm/20m.bin /tmp/ && sha256sum /tmp/20m.bin   # compare with the box's sha256sum
ethtool -S end0 > /tmp/after.txt; diff /tmp/before.txt /tmp/after.txt
```
Record: time / stall point, and the deltas of `tx_bd_uflo`, `tx_err_gt1280`,
`tx_ok_gt1280`, `tx_err_len_min`, `tx_uflo_alone`, `tx_uflo_retried`, `tx_uflo_lost`.
Repeat once with the file on the USB stick (USB + EMAC share the PERI bus).

## 3. Variants, in this order

| run | commands | expectation if the QoS theory holds |
|---|---|---|
| A (as booted) | – | UFLO ≪ 6 %, transfer completes |
| B | `ethtool --set-priv-flags end0 vendor-qos off` | UFLO back near 6 % |
| C | `echo 15 > /sys/module/emac_rockchip/parameters/qos_peri; ethtool --set-priv-flags end0 vendor-qos off; ethtool --set-priv-flags end0 vendor-qos on` | UFLO lowest |
| D | `echo -1 > …/msch_readlatency`, flag off → on | separates priority from the scheduler value |
| E | `ethtool --set-priv-flags end0 tx-retry on` | transfer completes even if UFLO remains; `tx_uflo_lost` ≈ 0 |
| F | `ethtool --set-priv-flags end0 tx-sram on` (others as A) | if UFLO → 0: DDR latency is the cause; if unchanged: AHB/PERI side or the MAC |
| G | idle box, laptop: `ping -f -c 20000 -s 1472 <box>` and sizes 1238…1472 | `tx_err_len_min` = smallest failing frame; `tx_uflo_alone` > 0 means it fails even with an idle ring |

Several flags at once: `ethtool --set-priv-flags end0 vendor-qos on tx-retry on`.
Send back: the serial log, `dmesg`, `diag qos`, and the before/after files per run.
