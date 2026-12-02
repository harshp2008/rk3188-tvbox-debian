# Experiment: why test 14 cannot initialise the eMMC (read-only diagnosis on the box)

**Result: not a pin-mux problem.** The pins and the eMMC/flash select are already
right. The card answers, but in **CMD1 (SEND_OP_COND)** it never reports
"power-up done" (OCR bit 31) within Linux's 1 s poll. "Card stuck being busy" here is the
CMD1 poll timing out (`mmc_send_op_cond` uses `__mmc_poll_for_busy`), **not** DAT0 busy
after a CMD6. Linux never gets past CMD1: no CMD2/3/7/8/6 was ever sent.

| | |
|---|---|
| Date | 2026-12-03, ≈ 20:05–20:15 box time |
| Box | test 14 (`41a1e236…613f`), no flash, Debian running |
| Evidence | `data/2026-12-03-emmc-diag/rebind-dyndbg-dmesg.txt` (dmesg after the rebind marker) |
| Revert point | kernel `b0d0b5a`; rollback image test 13 `146880a5…9bf3` |

## 1. Pin and mode registers (devmem, read only)

| register | value | meaning |
|---|---|---|
| GRF+0x6c (GPIO0_D iomux, 2 bits/pin) | `0x000000A2` | D0 = 2 (emmc_clk), D1 = 0, D2 = 2 (emmc_cmd), D3 = 2 (emmc_rstn): **correct** |
| GRF+0x60/0x64/0x68 (GPIO0_A/B/C) | `0` | GPIO |
| GRF+0xa0 (GRF_SOC_CON0) | `0x0000180A` | bit 11 = 1: flash data pins routed to **eMMC** (mainline mux route for emmc-clk sets the same bit) |
| GRF+0xa4/0xa8/0xac | `0x1006`, `0x0980`, `0x04006541` | for the record |
| pinctrl debugfs | pins 24/26/27 claimed by `1021c000.mmc`, groups emmc-clk/cmd/rst | |

The data pins have no iomux of their own; their only switch is SOC_CON0 bit 11, and it is set.
**No pin-mux fix for test 15 follows from this.**

## 2. Unbind/bind with `dyndbg` on `drivers/mmc/core/*` and `dw_mmc.c`

Per frequency attempt (400, 300, 200, 100 kHz, all the same):

```
clock 400000Hz busmode 2 powermode 2 ... Vdd 21 width 1      (no vmmc/vqmmc: "Initial signal voltage of 3.3v")
CMD0 arg 00000000                -> done
busmode 1 (open drain)
CMD1 arg 00000000                -> resp 40ff8080
CMD1 arg 40ff8080  (×~18, 10→70 ms apart, ~1 s) -> resp 40ff8080 every time
mmc1: Card stuck being busy! __mmc_poll_for_busy
```

Totals in the log: CMD0 ×4, CMD1 arg 0 ×4, CMD1 arg `0x40ff8080` ×71, **every** response
`0x40ff8080`. Then `Failed to initialize a non-removable card`.

OCR `0x40ff8080`: bit 31 = 0 (busy, still powering up), bit 30 = 1 (sector mode, > 2 GB),
bits 23–15 = 2.7–3.6 V, **bit 7 = 1.70–1.95 V (dual-voltage card)**.

## 3. What that points to

The 6.18 core (eMMC 5.1 §6.4.3 change) polls in the *query* phase with
`arg = response | BIT(30)` = `0x40ff8080`, i.e. it echoes the card's whole OCR,
**including the 1.8 V bit**, while the bus signals at 3.3 V. The 2014 vendor kernel (3.0.36) and older
mainline sent one query CMD1 (arg 0), then CMD1 with the narrowed window
(`mmc_select_voltage`: host 3.2–3.4 V → `0x40300000`) and polled that. Hypotheses, in order:

1. **The card does not finish power-up when asked for the dual-voltage window `0xff8080`**
   (some older eMMCs stay busy or hang in that case); with `0x40300000` it would. This is the leading candidate,
   because the vendor kernel worked on this card and differs exactly here.
2. The card needs more than 1 s (less likely: 4 attempts × 1 s, each after a CMD0, never once showed bit 31).
3. Something about the card state left by the loader (8-bit transfer state at handoff); CMD0 should clear that.

## 4. Not done, and why

A hand-made CMD0/CMD1 probe (driver unbound, dw_mmc registers via devmem, comparing arg
`0x40300000` with `0x40ff8080`, 3 s polls) would test hypothesis 1 directly with no data
command. It was **not run**: the shell guard blocked the inline script, and it goes beyond the
register dump + rebind that was asked for. Box state afterwards = as booted (driver bound, card
not initialised, dyndbg back off).

## 5. Candidate for test 15 (kernel, not pin mux)

* Board quirk in `mmc_send_op_cond()` for this host: in the query phase keep polling with
  `arg = (resp & host->ocr_avail) | BIT(30)` (= `0x40300000`) instead of the full OCR, i.e. the
  pre-5.1 behaviour narrowed to 3.3 V; and log the CMD1 response and poll count.
* Optionally a longer CMD1 timeout (e.g. 3 s) as a second switch, so hypotheses 1 and 2 separate
  in one boot.
* Everything else in test 14 unchanged (read-only guard, clock ungate).
