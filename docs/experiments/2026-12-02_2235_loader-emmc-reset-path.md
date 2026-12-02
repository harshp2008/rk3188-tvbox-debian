# Experiment: what the vendor loader does to the eMMC before a warm reset (laptop only)

**Finding: before every soft reset of its own, the vendor loader puts the eMMC
back to a cold-like state:**
1. partition switch;
2. eMMC CMD0 `0xF0F0F0F0` (GO_PRE_IDLE);
3. controller back to 1-bit;
4. a 5 ms **RST_n + PWREN low pulse**.

It also does the RST_n/PWREN pulse before every eMMC init. Linux does none of
this; its eMMC node is disabled, so the card stays as the loader's *boot path*
left it, and the boot ROM cannot read it after our resets. This matches every
failure so far: SND, FST, CPUs on/off, DDR asleep or not.

| | |
|---|---|
| Date | 2026-12-02, ≈ 22:35 IST |
| Source | `RK3188Loader(L)_V1.28.bin` from `_bk/backup.img` (sha256 `41913ae6…a0`), FlashBoot entry RC4-decoded per 512-B block, disassembled at base 0 (code is position-relative; literals are absolute) |
| Box | not touched |
| Revert point | `f555d3e`; prompt's named point `b0d0b5a` |

## The code

**0x12d4 `emmc_power(x)`**, eMMC controller (dw_mmc, `0x1021c000`):
`[+0x04] = x` (**PWREN**, card power enable) and `[+0x78] = x` (**RST_n**,
eMMC hardware-reset pin), with x = 0 or 1.

**0xde5c `emmc_hw_reset()`**: `emmc_power(0)`, delay 5 ms (0xd10 = ms × 1000 →
µs delay 0xca8), `emmc_power(1)`, delay 1 ms.

**0xde84 `SdmmcInit(id)`** (prints `SdmmcInit=%x %x`): for id 2 (eMMC) it
first sets the pin mux (0x11f8: GRF+0x6c = `0x00ff00a2`, GRF_SOC_CON0 bit 11 set
= eMMC on the flash pins), then **always calls `emmc_hw_reset()`**, then
initialises. On failure it prints **`emmc reset for reinit`**, calls
`emmc_hw_reset()` again and retries (2 retries).

**0x1278, the loader's own warm reset** (after "reset"/"reset to rockusb"):
1. IRQs off (0x1564);
2. USB: GRF write `0x40000` and a CRU_SOFTRST_CON4 pulse (`0x00e000e0` → `0x00e00000`) (0x111c);
3. OTG soft disconnect (`[0x10180804] |= 2`);
4. 0x1260: 0xc470 (USB), 150 ms delay, then **0xe148 = eMMC de-init**:
   - if the eMMC was initialised: op 14 (eMMC **partition switch**, value 1, as in the partition helper 0xdf2c);
   - 0x10298: **CMD0 arg `0xF0F0F0F0`** (eMMC GO_PRE_IDLE_STATE, a full device reset), then controller CTYPE = 0 (1-bit), BLKSIZ = BYTCNT = 512, INTMASK = 0;
   - **`emmc_hw_reset()`** (RST_n + PWREN low 5 ms);
5. 0x168a0: cache maintenance;
6. `[0x1013c110] = 0x30`;
7. **0x1b58c → `ldr pc, =0xcc`**: the SRAM copy of the 0x3dc routine (DDR self-refresh, PLLs slow, remap clear, GLB_SRST_SND), r0 = GRF remap register;
8. fallback: GLB_SRST_SND, spin.

So the known-good warm reset (test 2, 7,423 ROM frames then boot) is preceded
by steps 1–6. Tests 9/10 copied only step 7.

## Limits

* RST_n only resets the eMMC if its EXT_CSD[162] RST_n_FUNCTION is enabled;
  PWREN only cuts the eMMC supply if the board wires it to a power switch.
  Neither is known for this board. CMD0(0xF0F0F0F0) works regardless.
* Op 14's value 1: meaning (user area vs boot partition) not decoded.
* Not proven on the box yet.

## Proposed live test (not run; for Harsh to approve)

On test 10, no flash. The pulse is the loader's `emmc_hw_reset()` done by hand
just before `reboot`. Linux does not use the eMMC, so the extra seconds before
the reset don't matter.
```
/run/rk3188/bin/devmem 0x1021c004 32        # read first: must not bus-error (hclk_emmc on)
/run/rk3188/bin/devmem 0x1021c078 32
/run/rk3188/bin/devmem 0x1021c004 32 0
/run/rk3188/bin/devmem 0x1021c078 32 0
sleep 1
/run/rk3188/bin/devmem 0x1021c004 32 1
/run/rk3188/bin/devmem 0x1021c078 32 1
reboot                                      # restart_mode 4 (default)
```
If the ROM then boots (frames end in `DDR Version … SRX`), test 11 puts steps
4–6 (CMD0 pre-idle + RST_n/PWREN pulse) into the restart path. If not, CMD0
pre-idle would need the controller driven properly (a kernel change, test 11).
