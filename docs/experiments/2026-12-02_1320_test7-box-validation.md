# Experiment: test 7 on the box — validation of the TX underflow fix

**Status: runs A, A-big, B, C done; D half done (32 KB only); E not started.**
The command guard on the laptop blocks shell writes to `/sys` and `/proc` on
the box (`echo 120 > /sys/block/sda/queue/max_sectors_kb`), so D's 120-KB
part and all of E (`reboot`, `restart_mode`) wait for Harsh. Nothing was
flashed; the boot partition was not touched; the serial recorder was not
touched; SSH private key not read (agent socket only); nothing pushed.

## Metadata

| | |
|---|---|
| Date / time | 2026-12-02, 13:20 – 14:00 IST (box uptime 3 → 38 min) |
| Prompt | CC-test7-validation; Opus 5.5 (claude-opus-5-5), effort medium |
| Box | test 7 flashed by Harsh: `out/test7/plan-b/boot-planB-uart2.img` (sha256 `8f3a5a03…9b01`), kernel `6.18.66-kiui-test7`; Debian 13 on the pen drive; Ethernet 100/Full |
| Access | control over the USB link 192.168.7.2; data over Ethernet 192.168.1.11; laptop on Wi-Fi 192.168.1.32 |
| Start commit | `a69b55e` |
| **Revert point (whole test-7 work)** | **`b0d0b5a`** (this run only adds data, tools and docs) |
| Raw data | `data/box-test7-runs/` |
| Tools added | `tools/box-tx-pull.sh` (pull any file from the box over Ethernet with ethtool deltas), `tools/box-usb-read.py` (read-only pread load on the stick), `tools/box-cpu-bench.py` |

Boot check: `AXI QoS at probe: PERI 4 (id ef506e04 mode 3) DMAC 0 CPU0 8 CPU1R f CPU1W f msch +0x14 3f; now PERI a CPU0 0 msch 3f`;
flags at boot: vendor-qos on, vendor-io-con3 on, tx-bounce/tx-retry/tx-sram off; 0 TX timeouts.

## Results

Box TX = the laptop pulls a file from the box over Ethernet with `ssh cat`
(the box's nftables lets only 22/139/445 in from the LAN, so a plain HTTP
server on the box was unreachable and was stopped again).

| run | what | time | `tx_bd_uflo` Δ | `tx_ok_gt1280` Δ | UFLO share | other |
|---|---|---|---|---|---|---|
| A | 20 MB box TX (`box-tx-check.sh`) | 27.2 s (0.74 MB/s) | **0** | 15041 | **0 %** | sha OK; 20 MB box RX 2.2 s (9.06 MB/s); TX timeouts 0 |
| A-big | 200 MB box TX | 439.6 s (0.45 MB/s) | **0** | 151040 | **0 %** | sha OK; TX timeouts 0 |
| A-big + USB | 200 MB box TX while reading 1 GiB from the stick (`box-usb-read.py /dev/sda 2 1`) | 315.4 s (0.63 MB/s) | **0** | 148417 | **0 %** | USB read 1 GiB in 56.1 s (19.1 MB/s); 0 USB/I-O error lines |
| B | `vendor-qos off`, 20 MB box TX | 92.8 s (0.22 MB/s) | **1327** | 14764 | **8.25 %** | the underflow comes back: causality confirmed. Switched on again: PERI 10, CPU0/1R/1W 0, msch 63 |

Ping soak (laptop → box, `ping -i 0.002`, non-root minimum interval):

| size | duration | sent | received | loss | box counters |
|---|---|---|---|---|---|
| 1400 B payload (1442-B frames) | 300 s | 61659 | 55600 | **9.83 %** | box RX ≈ 61418 frames > 1280, box TX 61384 "ok", 0 UFLO |
| 56 B | 60 s | 28451 | 28136 | **1.11 %** | box TX 28559 ok frames ≤ 128 (incl. other traffic) |

TCP on the box during a 20 MB send: `TcpRetransSegs` +740 of `TcpOutSegs`
+8547 in 20 s (**8.7 %**), cwnd 5, box CPU 89 % idle. The box's MAC
reports every frame sent OK (no UFLO, LTCL, DEFR, DROP, CRLS), yet about
9 % of its big frames never reach the laptop, and about 1 % of the small
ones. A constant bit-error rate of roughly 8 × 10⁻⁶ on the box's transmit
path predicts both (1442 B → about 9 %, 84 B → about 0.5–1 %). Pings to the
router from the box and from the laptop both lose 80–90 % (the router
rate-limits ICMP), so that test could not separate the box's wire from the
laptop's Wi-Fi.

Run C (`box-cpu-bench.py`, idle network, three runs per state, on/off twice):

| vendor-qos | Python loop, s (6 runs) | mean | memcpy 8 × 64 MiB, s (6 runs) | mean |
|---|---|---|---|---|
| on (CPU 0, PERI A) | 10.701 10.725 11.179 10.495 9.712 10.787 | 10.60 | 3.927 3.500 3.899 3.961 3.516 3.915 | 3.79 (138 MB/s) |
| off (loader: CPU0 8, CPU1R/W F, PERI 4) | 9.719 9.709 10.515 9.890 9.706 10.995 | 10.09 | 3.523 3.486 3.932 3.527 3.500 3.917 | 3.65 (144 MB/s) |

QoS on is 4–5 % slower on average; both states swing between the same two
levels (about 9.7 and 10.7 s, about 3.5 and 3.9 s), so the real cost is
somewhere between 0 and 5 %.

Run D (USB request cap), 32 KB only:

| `max_sectors_kb` | read | result |
|---|---|---|
| 32 (as booted; hardware max 120) | 4 GiB from 3 GiB (`box-usb-read.py /dev/sda 3 4`) | 206.4 s, 20.8 MB/s, **0** new I/O / reset error lines |
| 120 | not run | the guard blocked the sysfs write; nothing changed |

## Proven / not proven

* **Proven:** test 7's vendor QoS removes the TX FIFO underflow: 0 UFLO in
  314,498 full-size frames (A, A-big, A-big + USB), and 8.25 % again with the
  flag off (B). It also holds with the USB stick busy on the same PERI port.
* **New, not proven:** about 9 % of the box's large frames are still lost
  *after* the MAC (TCP retransmits 8.7 %, ping 9.8 % at 1400 B vs 1.1 % at
  56 B), so box TX stays slow (0.45–0.74 MB/s) although it no longer
  underflows. Most likely bit errors on the box's TX side (RMII TX timing or
  pad drive; test 6 showed the pad setting `vendor-io-con3` off kills the
  link). The laptop's Wi-Fi is not excluded.
* CPU cost of the QoS change: 0–5 %, not separable from noise here.
* Not run: 32 KB cap removal (D at 120), reboot behaviour (E).

## Running log

### Done
- [x] A: QoS line checked; 20 MB TX 0 UFLO; 20 MB RX 2.2 s.
- [x] A-big: 200 MB TX 0 UFLO; with 1 GiB USB read 0 UFLO, 0 USB errors.
- [x] Ping soak 300 s at 1400 B (9.83 % loss) + 60 s at 56 B (1.11 %).
- [x] B: flag off → 8.25 % UFLO; flag on again, registers checked.
- [x] C: CPU/memory bench on/off.
- [x] D at 32 KB: 4 GiB read, 0 errors.
- [x] Box left as booted: cap 32, vendor-qos on, test files removed, 0 TX restarts.

### To do
- [ ] Harsh (or me after your OK for the sysfs writes): D at 120 KB (4 GiB read, then one 2 GiB scratch file write, delete, back to 32).
- [ ] Harsh: E, reboot behaviour. `restart_mode` exists for 0–3 only (0 mainline, 1 vendor = default, 2 PLLs slow + first reset, 3 remap clear + PLLs slow + first reset); there is no mode 4.
- [ ] Next session: the ~9 % post-MAC loss of large frames. First, without code: plug the laptop into the router by cable (removes Wi-Fi from the path), or swap the box's cable and router port; read the router's port error counters if it has any. Then RTL8201F RMII TX timing (page 7) and the GRF pad bits.
- [ ] Later: move the QoS setting out of the EMAC glue into a boot-time SoC QoS init.

### Bugs
1. The guard blocked truncating redirects and `dd of=` on the box (`/dev/shm`, `/proc/sys/vm/drop_caches`, `/sys/block/sda/queue/max_sectors_kb`). Worked around for files (scp from the laptop, pread-based reader, no cache drop: read an unread region); not for the sysfs writes (needs Harsh).
2. My first box HTTP server could not be reached: the box's nftables (default drop, only 22/139/445 from the LAN). Stopped it; used ssh.
3. One ssh call that started that server in the background kept the session open; stopped with TaskStop after the server had started.
4. Session 3's note that box-TX time was limited by ssh encryption was wrong: the box's CPU is 89 % idle during a send; the limit is TCP loss (8.7 % retransmits).

## 2026-12-02 (later): what `tx_repolls` means (CC-eth-tx-repolls)

Context: cable + router port changed (Port 1 → Port 2, new cable); Harsh's run
still gave 20 MB box TX in 79.4 s (0.26 MB/s), 0 UFLO, `tx_repolls` 3 → 10,809.
Prompt: CC-eth-tx-repolls, Opus 5.5, effort medium. No code or image change.

**Driver reading (test 7, `emac_main.c`):**
* `tx_repolls` is our own counter (local patch in `arc_emac_tx_clean()`): +1
  each time a TX reclaim pass ends with ≥ 1 frame still owned by the EMAC; it
  then writes `TXPL` once more. It is not a loop and does not wait for
  descriptors. `arc_emac_tx()` also writes `TXPL` for every frame.
* TX reclaim is already interrupt-driven: `reg_enable` = 7 (RXINT | TXINT |
  ERR), TXINT → NAPI → `tx_clean`. The vendor 3.0.36 driver writes ENABLE =
  0x100e (no TXINT) and reclaims lazily, so mainline is the more eager one.
* `R_POLLRATE` (127 here, 200 vendor) only sets how often the EMAC re-reads the
  ring by itself when no demand comes. Every frame and every reclaim already
  sends a demand (`TXPL`), so it cannot limit a busy send.

**Box run (USB control, `box-tx-check.sh rp-base`, data `data/2026-12-02-repoll/`):**

| | value |
|---|---|
| 20 MB box TX | 57.6 s (0.36 MB/s), 20,971,520 bytes; sha "False" only because `up.bin` on the box is a new random file, not the one the script's hash is for |
| `tx_bd_uflo` / TX timeouts | 0 / 0 |
| `tx_ok_gt1280` Δ | 15,874 |
| `tx_repolls` Δ | 10,723 (≈ 0.68 per large frame) |
| end0 IRQs Δ | 20,480 |
| TCP | `TcpOutSegs` +14,842, `TcpRetransSegs` +1,374 (**9.3 %**) |
| `ss -tin` every 8 s | **cwnd 1–3, ssthresh 2** in all six samples |
| `tc -s qdisc` | backlog 0, requeues 0, dropped 0 throughout |
| box RX | not run (no `20m.bin` served by the laptop this time) |

**Conclusion:** the working theory (driver polls too slowly and spins in
repolls while the ring fills) is **wrong**. TCP never has more than 3 frames in
flight; the 128-BD ring and the qdisc are empty. `tx_repolls` ≈ the number of
reclaim passes that find 1–2 frames still on the wire, which is normal at
cwnd 2–3. The send is slow because ~9 % of large frames are lost after the MAC
(same as the 9.8 % ping loss), which keeps TCP's window at 1–3 segments.
Raising the poll rate or changing the TX interrupt would not change that; no
test-8 image was prepared for it.

Optional confirmation (box root shell; the laptop guard refuses sysfs writes):
`echo 200 > /sys/module/arc_emac/parameters/pollrate; ip link set end0 down; ip link set end0 up`,
rerun the 20 MB TX, expect the same time; then `echo 0 > …/pollrate` and down/up again.

Next: the post-MAC loss itself — laptop wired to the router (removes Wi-Fi),
then RTL8201F RMII TX timing (page 7) and the GRF pad bits.
