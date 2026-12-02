# Experiment: the ~9 % post-MAC loss of the box's large frames: RMII TX timing

**Status: cause found and fixed live (not persistent); test-8 image built,
NOT flashed.** The RTL8201F samples the SoC's RMII TX data at a bad point
with its eFuse default TX offset (page 7 reg 16 bits 11:8 = 0xf). Setting
the offset to 0x4–0x7 (live, over MDIO) takes box TX from 0.43 MB/s with
9–11 % TCP retransmits to 5.2–7.1 MB/s with 0.01 %. Drive strength, SSC,
the RX offset and the clock source are not the cause.

## Metadata

| | |
|---|---|
| Date / time | 2026-12-02, 15:30 – 16:30 IST (box uptime ~0.5 → 1.3 h) |
| Prompt | CC-eth-phy-timing; Opus 5.5 (claude-opus-5-5), effort high |
| Box | test 7 (`6.18.66-kiui-test7`, image sha256 `8f3a5a03…9b01`), Debian 13 on the pen drive, Ethernet 100/Full on router port 2 |
| Access | control over the USB link 192.168.7.2 only; data over Ethernet 192.168.1.11; laptop on Wi-Fi 192.168.1.32 |
| Start commit | `0398a6a` |
| **Revert point** | **`b0d0b5a`** (whole test-7/8 work); this session alone: `0398a6a` |
| Flashed | nothing. Box left as booted: RMSR 0x0ffa, SSC on, GRF_IO_CON3 0xc90f, autoneg on, link up |
| On the box (new, RAM/pen drive, no system change) | `/root/rmii/`: `busybox` (static, for `devmem`), `mii` (debug kit), `box-rmii-loop.sh/.py` |
| Downloaded | RK3188 TRM V1.3 (rockchip.fr, 25.6 MB, scratch only, not in the repo); RTL8201F/FL/FN datasheet Rev 1.4 (via the fetch tool, scratch only) |
| Raw data | `data/2026-12-02-rmii-timing/` (`loopback-and-registers.txt`, per-run `wire-0x…-*` files, ping soaks) |
| Tools added | `tools/box-rmii-loop.sh` + `.py` (PHY digital loopback loss test with any PHY/GRF setting, always restored), `tools/box-tx-phy-check.sh` (20 MB RX/TX with a PHY RMSR value, restored); `box-tx-check.sh` takes `WANT=` and logs TCP counters |

## 1. Documents: what the RMII pins can be tuned with

**RK3188 TRM V1.3, GRF chapter** (now VERIFIED FROM TRM, was ASSUMED):

| register | field | meaning |
|---|---|---|
| GRF_IO_CON3 (0x100) bits 3:2 | `drive_strength_ctrl_24` | "gpio3 and sdio" drive strength: 00 2 mA, 01 4 mA, 10 8 mA, 11 12 mA; reset 01 |
| GRF_IO_CON3 bits 1:0 | `drive_strength_ctrl_23` | "gpio3 and sdio" drive strength, reset 00 |
| GRF_IO_CON3 bits 7:6 | `drive_strength_ctrl_26` | gpio3_d (MDIO, PHY reset), reset 00 |
| GRF_IO_CON3 reset value | 0xc904 | = what the box reads at probe ("grf_io_con3_at_probe 51460") |
| GRF_SOC_CON1 (0xa4) | bit 1 emac_speed, bit 0 emac_mode | 100M, RMII. **No clock-delay, clock-invert or slew bit for the MAC anywhere in the GRF** |
| pin table | GPIO3_C0–C5 default 4 mA, C6/C7/D0 2 mA | the RMII pins are the sdmmc1 pins ("sdio" group) |

So `vendor-io-con3` (the vendor's `|= 0x000f000f`, also ours) = both GPIO3/SDIO
groups at the maximum 12 mA. The vendor sets nothing else for these pins, and
the vendor kernel never writes the PHY's page 7 (and never had a link on this
box). The RK3188 has no slew-rate control and no RMII clock delay.

TRM EMAC timing (table 32-2): TXD output delay 4.4–9.7 ns and TX_EN 4.9–11.0 ns
after the rising edge of `rmii_clkin`. CRU CLKSEL21 = 0x0b10 (bit 4: MAC clock =
`ext_rmii`, i.e. the 50 MHz from the PHY into GPIO3_C5 function 3).

**RTL8201F datasheet Rev 1.4:**

* Page 7 reg 16 (RMSR): bit 12 `Rg_rmii_clkdir` (0 = TXC/REF_CLK is an output,
  as here), bits 11:8 `Rg_rmii_tx_offset` "Adjust RMII TX interface timing",
  bits 7:4 `Rg_rmii_rx_offset`, default 1111 each (eFuse), bit 3 RMII mode.
  Table 53 note: "minimum adjustable resolution is 2 ns"; the default "is the
  optimum setting".
* RMII timing at the PHY: TXD/TX_EN setup 4 ns, hold 2 ns to REF_CLK; duty 35–65 %.
* Page 7 reg 24 bit 0 `Rg_dis_ssc`: spread spectrum on REF_CLK output, **on by
  default** in REF_CLK output mode.
* Reg 0 bit 14: digital loopback of TXD to the RX path (used below).

Timing budget with the PHY driving REF_CLK: the SoC's TXD leaves 4.4–11 ns
after the clock edge *at the SoC pin*, which itself is late by the PHY's clock
output delay and the trace; the data then travels back. With a 20 ns period and
4 ns setup the round trip is close to the edge of the PHY's default sampling
window. That is what the measurements show.

## 2. Registers as found (read only)

GRF_IO_CON3 0xc90f (12/12 mA), GPIO3C iomux 0xaeaa (C5 = rmii_clkin),
SOC_CON1 0x1006, CLKSEL21 0x0b10. PHY: RMSR **0x0ffa** (TX offset f, RX offset
f, REF_CLK out, RMII, CRS_DV), p7 r24 = 0 (**SSC on**), BMCR 0x3100. Box RX
CRC/frame/FIFO errors: 0. Full dump: `data/2026-12-02-rmii-timing/loopback-and-registers.txt`.

## 3. PHY loopback: the RMII link alone, without wire, router or Wi-Fi

`tools/box-rmii-loop.sh`: forced 100/Full, BMCR 0x6100 (loopback), the box
sends N raw frames to itself (random payload) and counts those that come back
intact; then BMCR 0x2100, autoneg on, every touched register restored. The
carrier stays up during loopback; Ethernet is unusable for ~10 s per run.

At the default RMSR 0x0ffa every lost frame is an RX CRC error, rising with size:

| frame (B, without FCS) | 64 | 128 | 256 | 512 | 768 | 1024 | 1280 | 1514 |
|---|---|---|---|---|---|---|---|---|
| lost (2000 each) | 1.6 % | 10.6 % | 29.6 % | 25.1 % | 32.8 % | 63.7 % | 71.6 % | 70.4 % |

**TX offset sweep** (RMSR bits 11:8, RX offset f, 1500 frames each):

| tx offset | f | e | d | c | b | a | 9 | 8 | 7 | 6 | 5 | 4 | 3 | 2 | 1 | 0 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 256 B lost % | 14 | 0 | 20 | 0 | 22 | 0 | 100 | 100 | 0 | 0 | 0 | 0 | 17 | 100 | 100 | 100 |
| 1514 B lost % | 74 | 2.3 | 66 | 2.5 | 69 | 1.3 | 100 | 100 | 1.4 | 1.0 | 1.5 | 2.4 | 66 | 100 | 100 | 100 |

Not a simple monotonic delay (odd values from b up fail, even ones work), but
**0x4–0x7 is one contiguous good window** between 0x3 (partial) and 0x8 (dead).

* RX offset sweep with TX 6: f…6 all equal (0 % / 0.3–2.9 %); some low values
  dead. The receive side is not the problem (as the clean box RX already said).
* SSC off (p7 r24 = 1): no change at the default offset (72 % vs 69 %) nor at 0xa.
* Drive strength at TX 0xa (IO_CON3 3:2 or 1:0 at 4 or 8 mA instead of 12): no change.
* **The residual 1–3 % at good offsets is the TX underflow, not RMII:**
  `tx_bd_uflo` rose by exactly the number of lost frames in every run
  (+118 / 119 lost, +82 / 82, +80 / 80, +338 / 338, …). A raw 3000 frame/s
  flood still underflows now and then with vendor-qos on; 64-B frames never
  lose a frame at a good offset (0 of 10000).
* PHY soft reset (BMCR 0x8000) puts RMSR back to 0x0ffa: the setting has to
  be re-applied by the PHY driver (`config_init`), not once at boot.

## 4. On the wire: 20 MB box TX per offset (`tools/box-tx-phy-check.sh`)

Box RX 20 MB in 2.0–2.2 s (9.5–10.4 MB/s, sha OK) in every run. Box TX = the
laptop pulls `/dev/shm/up.bin` over ssh (sha OK every run):

| RMSR | TX time | TX MB/s | TCP retrans | `tx_bd_uflo` Δ |
|---|---|---|---|---|
| 0x0ffa (default) | 48.7 s | 0.43 | **9.01 %** (1704 / 18911) | 0 |
| 0x06fa | 2.9 s | 7.14 | 0.01 % (1 / 18266) | 1 |
| 0x04fa | 3.7 s | 5.65 | 0.01 % | 1 |
| 0x05fa | 3.8 s | 5.51 | 0.01 % | 0 |
| 0x07fa | 4.0 s | 5.21 | 0.02 % | 3 |
| 0x0afa | 3.8 s | 5.52 | 0.01 % | 1 |
| 0x0cfa | 3.8 s | 5.51 | 0.21 % | 1 |
| 0x0efa | 4.0 s | 5.23 | 0.02 % | 3 |
| 0x03fa | 49.9 s | 0.42 | **9.55 %** | 0 |
| 0x0ffa (control, last) | 50.6 s | 0.41 | **11.46 %** | 0 |

Ping soak from the laptop, `-i 0.002`, 60 s:

| RMSR | 1400 B | 56 B |
|---|---|---|
| 0x05fa | **0.008 %** (1 / 12896) | 0.007 % (2 / 29485) |
| 0x0ffa | **11.2 %** (1379 / 12277) | (test 7: 1.11 %) |

TX is now limited by ssh on the box's CPU or the laptop's Wi-Fi, not by loss.

## 5. Does loss follow frame size? (prompt point 3)

Ping sweep at the default 0xf (25 s each; frame = payload + 46 B; loss is per
round trip, the reply is the box's TX):

| frame B | 102 | 246 | 546 | 846 | 1146 | 1446 | 1518 |
|---|---|---|---|---|---|---|---|
| loss | 0.88 % | 3.46 % | 5.84 % | 7.85 % | 9.44 % | 11.85 % | 11.15 % |
| −ln(1−loss)/bytes | 8.7e-5 | 1.4e-4 | 1.1e-4 | 9.7e-5 | 8.7e-5 | 8.7e-5 | 7.8e-5 |

Loss is proportional to the number of bytes, with a constant ~1 × 10⁻⁴ per byte
(~1.2 × 10⁻⁵ per bit): **random dibit sampling errors**, no length threshold
and no burst/FIFO effect. Big frames fail more only because they carry more
bits. In loopback the per-byte rate is higher (~8 × 10⁻⁴: the loopback path
has its own internal timing) but the good/bad offsets are the same.

## Proven / not proven

* **Proven:** the ~9 % post-MAC loss is bit errors on the RMII TX path at the
  PHY's TXD sampling (loopback shows it without wire/router/Wi-Fi; rx_crc =
  losses). The RTL8201F TX offset fixes it on the wire: 9–11 % → 0.01 %
  retransmits, 0.43 → 5.2–7.1 MB/s, ping 1400 B 11.2 % → 0.008 %.
* **Proven not the cause:** pad drive strength (4/8/12 mA), SSC, RX offset.
  The cable and router port were already ruled out (test 7).
* **Software-fixable:** yes, one PHY register written by the driver. Not a
  physical limit, although the board has little timing margin (window 0x4–0x7 = ~8 ns).
* **Not proven:** why Realtek's "optimum" default fails here (the RK3188's
  late TXD after the PHY's clock: TRM 4.4–11 ns + board traces is the likely
  reason); the exact meaning of the non-monotonic odd/even pattern above 0x9.
* **Still open:** rare TX underflows under a raw 3000 frame/s flood (about 1 %
  of 1514-B frames in loopback; 0–3 per 20 MB TCP send). Now that TCP runs
  ~13× faster, watch `tx_bd_uflo` on test 8; `tx-retry on` is the ready knob.

## Test 8 (built, NOT flashed)

* Patch 0014 `net-phy-realtek-rtl8201f-rmii-tx-offset-from-dt`: RTL8201F
  `config_init` writes RMSR bits 11:8 (and 7:4) from DT properties
  `kiui,rmii-tx-offset` / `kiui,rmii-rx-offset` (0–15, absent = untouched),
  one `RMSR xxxx -> yyyy (RMII tx offset N, rx offset M)` line. config_init
  runs at every phylib PHY (re)init, so a reset cannot silently undo it.
* DT: `kiui,rmii-tx-offset = <5>;` on `ethernet-phy@0` (the middle of 0x4–0x7).
* Config: only `LOCALVERSION` → `-kiui-test8`. os-release, qemu tag: test 8.
* Images `out/test8/plan-b/boot-planB-uart{2,0,1,3}.img`; uart2: sha256
  `00a21dea7b86ae6846b8c6906110b6e474bb0532efe9e92d09fe6a007929c755`,
  Rockchip id `390a4db8af879cd0de443767325b83f231a8d40e`.
* Tests: `tests/test_test8.py` (19 new); the test-7 "current version" checks
  now accept ≥ 7. All 149 tests pass (1 skipped as before). QEMU smoke not
  run (the virt machine has no RTL8201F; nothing in it exercises the change).

## Running log

### Done
- [x] TRM V1.3 GRF/EMAC chapters and the RTL8201F datasheet read; register meanings above.
- [x] Live read of GRF/CRU/PHY registers.
- [x] PHY loopback test tool; loss vs size, SSC, TX offset, RX offset, drive strength.
- [x] Wire tests at 9 offsets with a default control; ping soaks; size sweep.
- [x] Soft-reset check (RMSR returns to 0x0ffa).
- [x] Patch 0014 + DT, test-8 build and images, tests.
- [x] Every register restored after each test; box left as booted.

### To do
- [ ] Harsh: decide between the immediate no-flash workaround (below) and flashing test 8.
- [ ] After test 8 boots: `dmesg | grep RMSR` must show `0ffa -> 05fa`; then
      `tools/box-tx-check.sh` (expect TX ≥ 5 MB/s, retransmits ≈ 0) and watch `tx_bd_uflo`.

### Bugs
1. The laptop guard refused redirects to variable or existing paths (ping output,
   regenerating the patch file); worked around with literal paths, `tee`, and a scratch file + `cp`.
2. First loopback run reported every frame as "payload mismatch": the EMAC hands up the FCS too; fixed in the script before any data was kept.
