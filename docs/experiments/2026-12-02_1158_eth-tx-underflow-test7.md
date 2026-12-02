# Experiment: test-7 build — Ethernet TX FIFO underflow (UFLO)

**Status: laptop-only, built and checked; NOT tried on the box.** No box,
adb, serial, rkflashtool, sudo or pen drive used; SSH private key not read;
nothing pushed. Session cut short by the usage limit: docs/README/kernel-config
not updated (see To do).

## Metadata

| | |
|---|---|
| Date / time | 2026-12-02, ≈ 11:58 – 12:25 IST |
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
| patch 0012 (emac.h, emac_main.c) | `arc_emac_post()` shared by xmit and UFLO re-send; flags `tx-retry` (≤3 re-sends under the TX lock), `tx-sram` (16 × 1536 B SRAM slots, ≤15 in flight); counters listed in docs/test7-plan.md; `pollrate` param |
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
| QEMU noroot | PASS 35 s (params 10/0/63/0 present) — debian scenario NOT run |
| `bash tests/run-all.sh` | 130 tests, ALL CHECKS PASSED |

## Running log

### Done
- [x] Vendor EMAC + AXI QoS disassembled; patches 0012/0013, DT, diag qos; test-7 images; tests.

### To do
- [ ] Harsh: docs/test7-plan.md section 0 on test 6 (MTU 1266, devmem QoS) then test 7 runs A–G.
- [ ] Next session: README / flash-and-rollback / kernel-config test-7 sections (not written, usage limit); QEMU debian scenario.
- [ ] Unproven: QoS as the cause; EMAC DMA access to SRAM; meaning of msch +0x14; TX FIFO size.

### Bugs
1. dcg blocked objdump with a variable path and a Python `shutil.rmtree`; redone with literal paths / a fresh `mkdtemp` dir, nothing deleted.
2. dcg timed out under build load; edits done with the editor instead.
3. My first `test_test7` DT parser produced `//` paths; fixed.
4. `test_debugkit` allowlist rejected the new `diag qos` reads; allowlist extended precisely.
5. Early in the session I misread the user's reg_ctrl hex as "ENFL clear"; corrected after converting the decimal.

## Decisions without asking
`vendor-qos` on by default, `tx-retry`/`tx-sram` off (first run isolates QoS);
only always-on QoS blocks written; scratchpad used instead of `/tmp/w11c-sandbox` (as before);
no Co-Authored-By trailer (your rule).
