# Experiment: test-7 build — Ethernet TX FIFO underflow (UFLO)

**Status: test 7 built and checked on the laptop, NOT flashed.** Session 2
(12:40–13:05) finished the docs, ran the QEMU Debian scenario and ran the
no-reflash checks on the box (test 6 still running; control over the USB
link 192.168.7.2). No rkflashtool, adb, sudo or pen-drive writes; SSH private
key not read (agent socket only); nothing pushed.

## Metadata

| | |
|---|---|
| Date / time | 2026-12-02, session 1 ≈ 11:58 – 12:25 IST; session 2 ≈ 12:40 – 13:05 IST; session 3 (check C) ≈ 13:10 – 13:20 IST |
| Prompts | CC-eth-tx-underflow (session 1), CC-eth-tx-underflow-continue (session 2), CC-eth-tx-underflow-checkC (session 3); effort medium for 2 and 3 |
| Commits | `14b43f6` (patches, DT, images, tests), `f6d9ffa` (docs), `b65079d` (checks baseline/A/B), then the check-C commit. Revert point for all test-7 work stays **`b0d0b5a`**; the box-check commits only add data, docs and `tools/box-tx-check.sh` |
| Prompt | CC-eth-tx-underflow; Opus 5.5 (claude-opus-5-5), effort high |
| Start commit / **revert point** | **`b0d0b5a`** — `git reset --hard b0d0b5a`, then reverse 0013, 0012 in `src/` (`patch -p1 -R`) and rebuild test 6 |
| Inputs | user's test-6 box report (in the prompt), vendor `data/images/kernel.img` (unpacked/disassembled in the scratchpad only), kernel 6.18.66 |

## Findings (offline)

1. **The reported `reg_ctrl` hex was mis-converted**: 2155873305 = `0x80800419`
   (not 0x80700019): RX/TX ring 128, full duplex (ENFL) **set**, EN/TXRN/RXRN. Duplex is fine.
   grf_soc_con1 4102 = 0x1006, grf_io_con3 51471 = 0xc90f (0xc904 at probe).
2. **Vendor EMAC path = mainline** (disassembled `vmac_open`, `vmac_start_xmit`,
   `vmac_handle_link_change`): CONTROL = 0xffff0019 (rings 255/255, no other bits),
   ENFL bit 10 on duplex, POLLRATE = 200 (mainline 127), ENABLE = 0x100e (no TXINT),
   same single-BD TX, TXPL per frame. No FIFO threshold / burst bit exists in what the vendor writes.
3. **Vendor sets CPU AXI QoS, mainline never does.** `rk30_map_io` (0xc040e24c), static map
   0xfeb28000 → **0x10128000**: priority (+0x8) DMAC 0x1000 = 0, CPU0 0x2000 = 0, CPU1R 0x2080 = 0,
   CPU1W 0x2100 = 0, **PERI 0x4000 = 0xa**, GPU 0x5000 = 9, LCDC0 0x7000 = LCDC1 0x7180 = 0xf;
   memory scheduler +0x14 = 0x3f. Mainline rk3xxx.dtsi has the same QoS layout for GPU/LCDC
   (save/restore only), no PERI node. PERI is the master behind EMAC, USB, SD/eMMC.
   **Hypothesis (unproven): EMAC TX DMA starved of DDR at the loader's QoS → UFLO.**
4. Bus clock: vendor hclk_periph 148.5 MHz (GPLL 891/6), mainline keeps the loader's 127.3 (891/7). Not changed.
5. **1 KiB crossing NOT ruled out by tx-bounce**: any single buffer > 1024 B crosses a 1 KiB
   boundary; the bounce only proved start alignment irrelevant.
6. Barriers/cache: stale data would give bad payloads, not UFLO; the TX path has
   data → wmb → info → wmb as upstream. IRQ latency cannot underflow a single-BD frame.

## Changes

| file | change |
|---|---|
| patch 0012 (emac.h, emac_main.c) | `arc_emac_post()` shared by xmit and UFLO re-send; flags `tx-retry` (≤3 re-sends under the TX lock), `tx-sram` (16 × 1536 B SRAM slots, ≤15 in flight); counters listed in docs/archive/test7-plan.md; `pollrate` param |
| patch 0013 (emac_rockchip.c) | flag `vendor-qos` (default on), params `qos_peri`=0xa, `qos_cpu`=0, `msch_readlatency`=0x3f; live QoS stats; GPU/LCDC QoS never touched (power domains) |
| DT | `syscon@10128000` (0x5000, ends at qos_gpu), SRAM pool `emac-tx-sram@1000` (0x6000), emac `kiui,cpu-axi-bus`, `kiui,tx-sram` |
| initramfs | `diag qos` (read only), os-release test7 |
| config | only LOCALVERSION → -kiui-test7 |
| tests | `tests/test_test7.py`; test 6/initramfs/debugkit tests adjusted |

## Exact results

| item | value |
|---|---|
| W=1 compile of changed files | 0 warnings; checkpatch: 1 blank-line style CHECK |
| box build | incremental, 28 s, 0 warnings, 0 dtc warnings |
| patch stack 0001–0013 on pristine tarball files | all rc 0, no fuzz, 7 files byte-identical to `src/` |
| zImage | 6,386,456 B; DTB 24,556 B each |
| `test7/plan-b/boot-planB-uart2.img` | sha256 `8f3a5a032a38c440703a8e799ea09ee885ebbb0a23ab892003ce7ac384789b01`, id `476fd663c028d1430cfd4fa096f7196b9436a093`, verify OK |
| uart0 / uart1 / uart3 | `96f40304…897e` / `c8ca7218…e96` / `63c75ebd…24f9` |
| older 26 images in out/ | sha256 unchanged (`build/pre-test7-out-sha256.txt`) |
| compiled DTB vs test 6 | only the 2 new nodes + 2 emac properties (phandles renumbered) |
| QEMU noroot | PASS 35 s (params 10/0/63/0 present) |
| QEMU debian (session 2) | **PASS**, 132 s, 33 checks OK, 0 FAIL (Debian boot, kit in /run/rk3188/bin, kuser OK, test-7 params, fsck, nft, clean poweroff); disk = sparse copy of `build/qemu/disk-debian.img` (original sha256 `7167ef51…b16e` unchanged) |
| `bash tests/run-all.sh` (session 2, after the docs) | 130 tests, ALL CHECKS PASSED |
| `bash tests/run-all.sh` | 130 tests, ALL CHECKS PASSED |


## Box checks on test 6, no reflash (session 2, 12:52–12:58 IST)

Setup: laptop on Wi-Fi 192.168.1.32 serves a 20,000,000-byte random file
(sha256 `313fff73…7a85`) with `python3 -m http.server`; the box (end0
192.168.1.11, 100/Full) downloads it with Python urllib (box **RX**). Because
the fault is on the box's **TX** side, every run also pulled the same file
from the box over Ethernet (`ssh root@192.168.1.11 cat /dev/shm/up.bin`, box
**TX**). Counters over the USB link before/after. Script:
`tools/box-tx-check.sh`; raw captures: `data/box-test6-prechecks/`.

Loader's QoS left on the box (read with devmem, all five blocks have an ID
register, mode +0xc = 3 everywhere, so a regulator mode with bandwidth
+0x10 / saturation +0x14 = 0x40): **DMAC 0, CPU0 0x8, CPU1R 0xF, CPU1W
0xF, PERI 0x4** (bandwidth 0x5 / 0x33 / 0x33 / 0x20 for CPU0/1R/1W/PERI),
msch +0x14 = 0x3f (already the vendor value). The vendor kernel writes CPU
0 and PERI 0xa: under the loader the CPU ports have the highest priority.

| run | box RX 20 MB | box TX 20 MB | TX frames > 1280 B ok / UFLO | TX frames ≤ 1280 B ok / UFLO | UFLO share |
|---|---|---|---|---|---|
| baseline (MTU 1500, PERI 0x4) | done, 2.0 s, 10.21 MB/s, sha OK | done, **78.2 s, 0.26 MB/s**, sha OK | 14457 / **1303** | 1 / 0 | **8.27 %** |
| A (MTU 1266) | **stalled** at 2,752,512 B (30 s timeout) | **failed** (ssh could not connect, 8 s) | 0 / 0 | – | – |
| A2 (MTU 1266, repeat) | done, 2.0 s, 10.18 MB/s, sha OK | done, 50.0 s, 0.40 MB/s, sha OK | 0 / 0 | 17374 / **1328** (all 1280 B) | **7.10 %** |
| B (MTU 1500, PERI 0x4 → 0xa by devmem) | done, 2.1 s, 9.57 MB/s, sha OK | done, 90.8 s, 0.22 MB/s, sha OK | 14431 / **1657** | 1 / 0 | **10.30 %** |

Other counters in every run: LTCL/DEFR/DROP/CRLS 0, RX errors 0, the only
error is UFLO. PERI was set back to 0x4 after B (read back 0x4); MTU back to
1500; `/dev/shm/up.bin` removed; the box was not rebooted.

### Check C and variants (session 3, 13:12–13:14 IST, box still on test 6, uptime 1 h 20)

Saved "before" (`C-qos-before.txt`): MSCH +0x14 0x3f, DMAC 0, CPU0 0x8,
CPU1R 0xF, CPU1W 0xF, PERI 0x4 (mode 3), the same as in session 2. Each
setting was written with devmem over USB and read back (`*-qos-written.txt`);
the variants start from the loader values. Afterwards all six registers
were written back and read back identical to "before" (`C-qos-restored.txt`);
`/dev/shm/up.bin` removed; no new TX timeout (dmesg count still 1, from run A).

| run | QoS CPU0 / CPU1R / CPU1W / DMAC / PERI / MSCH | box TX 20 MB | `tx_bd_uflo` Δ | `tx_ok_gt1280` Δ | UFLO share |
|---|---|---|---|---|---|
| baseline | 8 / F / F / 0 / 4 / 3f (loader) | 78.2 s, 0.26 MB/s | 1303 | 14457 | 8.27 % |
| A2 (MTU 1266) | loader | 50.0 s, 0.40 MB/s | 1328 (1280-B frames) | 0 (17374 ok ≤ 1280) | 7.10 % |
| B | 8 / F / F / 0 / **A** / 3f | 90.8 s, 0.22 MB/s | 1657 | 14431 | 10.30 % |
| **C (vendor)** | **0 / 0 / 0 / 0 / A / 3f** | **9.1 s, 2.19 MB/s** | **0** | 14461 | **0.00 %** |
| **C2 (repeat)** | same | **15.7 s, 1.27 MB/s** | **0** | 14548 | **0.00 %** |
| V1 | **0 / 0 / 0** / 0 / 4 / 3f | 30.9 s, 0.65 MB/s | 106 | 14663 | 0.72 % |
| V2 | 8 / F / F / 0 / **F** / 3f | 21.5 s, 0.93 MB/s | 144 | 14697 | 0.97 % |

All runs: box RX 20 MB in 1.9–2.1 s (about 10 MB/s), sha256 OK both ways,
LTCL/DEFR/DROP/CRLS 0, no TX timeout. The C/C2 TX time (9–16 s) is probably
limited by ssh encryption on the box's CPU and the laptop's Wi-Fi, not by the
EMAC (not measured separately).

**What this proves:** the TX underflow comes from the CPU AXI QoS priorities
the loader leaves. What matters is PERI's priority *relative* to the CPU
ports: PERI below the CPU read port (B: A vs F) gives 10 %; PERI level with
it or the CPU ports lowered alone (V2, V1) gives under 1 %; PERI clearly above
all CPU ports (C, the vendor kernel's values) gives 0 of 29,009 full-size
frames in two runs. Test 7's default (`vendor-qos` on: `qos_peri` 0xa,
`qos_cpu` 0, `msch_readlatency` 0x3f; DMAC 0) is exactly C.
**Not proven:** that the CPU side loses nothing noticeable at priority 0 (the
vendor kernel ran that way; not measured here), and the behaviour under heavy
USB-stick traffic (also on PERI), and over transfers longer than 20 MB.

**Run A: a TX hang, not UFLO.** During A the box stopped transmitting: TX BDs
in flight rose 118 → 123 with no completions, R_STATUS 0, RX still working,
the laptop's ARP to the box failed. The ring reached 127, the netdev
watchdog fired at 3819 s (`TX timeout #1: 127 TX BDs in flight (curr 6,
dirty 7), R_STATUS 00001000 … restarting EMAC`) and the EMAC recovered by
itself (tx_timeout_restarts 0 → 1). I then also did `ip link set end0
down/up` over USB (DHCP back in ~10 s). The repeat A2 did not hang. Cause
unknown; the test-5 watchdog is what saved it.

### What the checks mean

* **Frame size: the "≤ 1280 B never fail" idea is dead.** With MTU 1266 every
  bulk frame was exactly 1280 B and 7.10 % of them underflowed. Test 6's
  zero for ≤ 1280 B only meant almost none were sent. The rate scales with
  frame length (8.27 % at 1514 B vs 7.10 % at 1280 B; ratio 1.16, length
  ratio 1.18): consistent with stall events that hit any frame on the wire,
  not with a FIFO-size threshold. An MTU workaround does not help.
* (Session 3: check C settled the bus-priority question, see the table above.)
* **Bus priority: PERI alone at the vendor value does not help** (10.30 % vs
  8.27 %, not better; one run each, so the difference itself is not
  significant). This weakens the bus-priority hypothesis but does NOT kill
  it: the vendor also drops the CPU ports from 0xF/0x8 to 0, and in check B
  the CPU read ports (0xF) still out-ranked PERI (0xa). Test 7's default
  `vendor-qos` does both; that combination is untested.
* **Box RX runs at wire speed (10.2 MB/s, 0 RX errors/overflows)** while TX
  underflows: the EMAC's DMA writes keep up; only its TX reads starve.
* TX throughput collapses from ~8 % frame loss (TCP) — 0.22–0.40 MB/s.

## Running log

### Done
- [x] Vendor EMAC + AXI QoS disassembled; patches 0012/0013, DT, diag qos; test-7 images; tests.
- [x] Session 2: README / flash-and-rollback (rollback to test 6) / kernel-config test-7 sections (`f6d9ffa`).
- [x] Session 2: QEMU debian scenario PASS (33/33).
- [x] Session 2: box baseline, A (MTU 1266, twice), B (PERI 0xa) on test 6; numbers above.
- [x] Session 3: check C (full vendor QoS) twice: 0 UFLO; V1 (CPU 0, PERI 4) 0.72 %, V2 (PERI F, CPU loader) 0.97 %; registers restored. Test-7 defaults already = C: no rebuild.

### To do
- [x] Harsh flashed test 7; validation on the box: `docs/experiments/2026-12-02_1320_test7-box-validation.md` (0 UFLO in 314,498 frames; 8.25 % with vendor-qos off). New open item there: ~9 % post-MAC loss of large frames; the earlier "ssh-limited" explanation of the TX time was wrong.
- [ ] Later: move the QoS setting out of the EMAC glue (it is SoC-wide: a boot-time QoS init or a DT-driven driver) once test 7 confirms it.
- [ ] Unproven: CPU-side cost of CPU priority 0; behaviour with heavy USB traffic and long transfers; EMAC DMA access to SRAM (`tx-sram`, now only a curiosity); meaning of msch +0x14; the cause of the run-A TX hang.

### Bugs
1. dcg blocked objdump with a variable path and a Python `shutil.rmtree`; redone with literal paths / a fresh `mkdtemp` dir, nothing deleted.
2. dcg timed out under build load; edits done with the editor instead.
3. My first `test_test7` DT parser produced `//` paths; fixed.
4. `test_debugkit` allowlist rejected the new `diag qos` reads; allowlist extended precisely.
5. Early in the session I misread the user's reg_ctrl hex as "ENFL clear"; corrected after converting the decimal.
6. Session 2: the prompt's check downloads *to* the box (box RX); the fault is box TX. Kept as asked and added the box→laptop pull to every run.
7. Session 2: run A hung the box's TX (watchdog restart at 3819 s); repeated once as A2 to get the TX numbers.
9. Session 3: no new bugs. The MSCH write (0x3f, the vendor value) changed nothing: the loader had already set 0x3f. The guard could not analyse a long inline Python script; it was run from a file instead.
8. Session 2 note: test-plan claim "frames ≤ 1280 B never failed" (session 1, from the test-6 report) was wrong; corrected above and in docs/archive/test7-plan.md.

## Decisions without asking
`vendor-qos` on by default, `tx-retry`/`tx-sram` off (first run isolates QoS);
only always-on QoS blocks written; scratchpad used instead of `/tmp/w11c-sandbox` (as before);
no Co-Authored-By trailer (your rule).
