# Live poke table: Ethernet and USB host (test 3 kernel, from the box shell)

Everything here is done **in RAM, from the busybox shell on the serial
console**. A write lasts until it is written back or the box reboots. Nothing
is flashed or stored. **A reboot undoes every row.**

**Needs the test-3 image** (`out/test3/plan-b/boot-planB-uart2.img`). The
test-2 kernel on the box now has **no `/dev/mem`** (`CONFIG_DEVMEM` was off,
so busybox `devmem` cannot open it), no `mii` and no debugfs. On the test-2
kernel, only the sysfs rows (U2, U3, U4) work.

Labels:
- **VERIFIED FROM VENDOR BINARY**: read from the disassembled vendor 3.0.36 kernel (`_bk/boot.img`).
- **VERIFIED FROM SOURCE**: read from the mainline 6.18.66 sources in `src/`.
- **ASSUMED**: not proven (for example, RTL8201F page-7 bit meanings come from memory of the datasheet, which is not on the laptop).

Register bases (RK3188): GRF `0x20008000`, CRU `0x20000000`,
GPIO0 `0x2000a000`, GPIO3 `0x20080000`, EMAC `0x10204000`, dwc2 host
`0x101c0000`, dwc2 OTG `0x10180000`. GRF `*_CON*`, `*_IOMUX` and CRU
`CLKSEL`/`CLKGATE`/`SOFTRST` registers are **write-masked**: bits 31:16 choose
which of bits 15:0 change, so `devmem ADDR 32 0xMMMMVVVV` touches only the
masked bits. GPIO data registers are not masked (not written in any row).

## 0. First, always: capture `diag`

```
ip link set eth0 up        # mii needs the interface up (init normally does this)
diag                       # read only: PHY, EMAC, GRF, CRU, GPIO, dwc2, gpio/clk/regulator debugfs
```

`diag eth`, `diag usb`, `diag sys` print one part. Keep the serial log
running and save it as `data/serial-test5-*.log`. Run `diag eth` or `diag usb` again
after every row, so the log shows each before and after.

What diag prints, in order:

1. Kernel view of eth0 (operstate, carrier, speed) and the last Ethernet messages from dmesg.
2. `mii dump`: PHY registers 0–31, with BMCR, BMSR, ADVERTISE, LPA and ANER decoded.
3. GRF: SOC_CON1 (MAC mode and speed), IO_CON3, the GPIO3_C and GPIO3_D pin mux decoded per pin.
4. CRU: GPLL, CLKSEL21 (MAC clock source and divider), clock gates, SOFTRST_CON4.
5. GPIO3 levels: PHY reset on D2, OTG VBUS on D5.
6. EMAC registers. Skipped if the driver is not bound or `hclk_emac` is gated.
7. USB: lsusb, the device tree, autosuspend state, `/sys/kernel/debug/usb/devices`.
8. GRF UOC0/UOC1 PHY control, decoded: SIDDQ, SOFT_CON_SEL, COMMON_ON_N. Also SOC_STATUS0 and the CRU USB clock gates and resets.
9. GPIO0_A3 level (host VBUS).
10. dwc2 host: core registers and HPRT0 decoded, including connect status, line state, power and speed. Also the dwc2 debugfs `state`, `params` and `hw_params`.
11. The same registers for the OTG controller, which works and serves as a baseline.
12. Debugfs: GPIO lines, pin mux of GPIO0_A3 and GPIO3_C/D, `clk_summary` lines (PLLs, MAC, USB), regulators.

## Safe order

1. `diag` (read only).
2. E1: `mii dump` and `mii page7` (reads; `page7` briefly selects page 7 and restores it).
3. U1–U4: sysfs only, no register writes.
4. E2–E3: standard MII writes to the PHY.
5. U5: GRF USB PHY bits.
6. U6: dwc2 unbind, vendor reset sequence, bind.
7. E4, E6, E7: RTL8201F page 7 and GRF bits.
8. **E5 (clock output) last**, and only if its preconditions hold.

Reboot between the Ethernet and USB series if anything looks odd.

## Do not try (can hang the bus, kill the box or harm hardware)

- **Never write the CRU PLL or mode registers** `0x20000000`–`0x20000043`
  (APLL/DPLL/CPLL/GPLL_CON, MODE_CON). The vendor runs DDR from GPLL
  (`ddr_gpll_path 891 MHz` in its `/proc/clocks`). Any PLL change can hang
  the box at once.
- **Never read or write a block whose clock is gated or which our DT leaves
  disabled**: eMMC `0x1021c000` (also, never touch Android), SDIO
  `0x10218000`, HSIC, GPU, VPU, LCDC. An access to an unclocked AHB/APB block
  stalls the bus. `diag` checks the CRU gate bit before reading EMAC or dwc2.
- **Never read dwc2 `+0x020` (GRXSTSP)**: reading it pops the RX FIFO.
  Avoid the EMAC `+0x14`/`+0x18` counters too: the driver accumulates them,
  so a read steals counts.
- **Never assert a CRU soft reset of a block while its driver is bound.**
  For USB: unbind dwc2 first (U6). Never touch SOFTRST bits other than
  SOFTRST_CON4 bits 8–10 (host USB) and, if needed, bit 2 (MAC).
- **Never drive GPIO3_D5 high** (OTG VBUS): the micro-USB port is cabled to the laptop and would get 5 V pushed back into it.
- **Never touch GPIO0_A0**: the vendor holds it high as the PMIC "power on" pin (`poweronpin`); its power-off routine drives it low.
- **No `i2cset` on i2c1 0x5a** (ACT8846): DDR, CPU and logic rails.
- **Never write a GRF/CRU register without the bit-mask half.** For example,
  `devmem 0x20008098 32 0x0800` would set *nothing* (mask 0), but a wrong
  mask can re-mux all eight RMII pins.
- **Never leave the PHY on a page other than 0** (`mii w 31 X`). phylib keeps
  polling register 1 and would read a page-7 register as "link". `mii pr/pw/page7`
  restore the page themselves. If in doubt, run `mii w 31 0`.

## Short table (most likely first, per problem)

| id | problem | address / reg | mask | new value | expected old (diag) | source |
|---|---|---|---|---|---|---|
| E1 | no link | PHY regs 0–6, page 7 | — | (read only) | BMCR 0x3100 or 0x1000 type, BMSR link=down | VERIFIED FROM SOURCE (mii.h) |
| E2 | no link | PHY reg 0 BMCR | 0x0c00 (PDOWN, ISOLATE) | 0x1200 (aneg on + restart) | PDOWN or ISOLATE set? | VERIFIED FROM SOURCE (IEEE 802.3 bits); state ASSUMED |
| E3 | no link | PHY reg 0 BMCR | 0x8000 | 0x8000 (soft reset) | — | VERIFIED FROM SOURCE |
| E4 | no link; **large-frame loss** | RTL8201F page 7 reg 16 (RMSR) | bit 3, bit 12; **bits 11:8 TX offset** | RMII mode bit 3 = 1; **TX offset 0x5 (`mii pw 7 16 0x05fa`)** | 0x0ffa (read on the box, test 7) | VERIFIED FROM DATASHEET Rev 1.4 + ON THE BOX 2026-12-02 (offset 0xf loses ~9 % of large frames, 0x4-0x7 ~0.01 %) |
| E5 | no link: no 50 MHz reaches the PHY | GRF 0x20008098, CRU 0x20000098, 0x200000d8 | 0x0c00 / 0x1f11 / 0x0020 | C5 func 2, mac_src = GPLL/n, ungate | C5 func 3 (0x0000aeaa), CLKSEL21 bit4 = 1 | VERIFIED FROM VENDOR BINARY (register map) + ASSUMED (board needs it) |
| E6 | LEDs only | RTL8201F page 7 reg 19 | LED bits | (datasheet) | 0x0000 (mainline wrote 0) | mainline write VERIFIED FROM SOURCE; vendor never writes it VERIFIED FROM VENDOR BINARY; meaning ASSUMED |
| E7 | MAC↔PHY signal quality | GRF_IO_CON3 0x20008100 | 0x000f | 0x000f | 0xc904 (TRM reset) | VERIFIED FROM VENDOR BINARY (`rk30_vmac_register_set`); meaning VERIFIED FROM TRM V1.3: two "gpio3 and sdio" drive-strength fields (3:2, 1:0), 00 2 / 01 4 / 10 8 / 11 12 mA. 4/8/12 mA made no difference to loss on the box (2026-12-02) |
| E8 | MAC mode/speed | GRF_SOC_CON1 0x200080a4 | 0x0003 | 0x0002 | 0x0002 (already) | VERIFIED FROM VENDOR BINARY + SOURCE (identical) |
| U1 | host port dead | dwc2 HPRT0 0x101c0440, GRF UOC1, PCGCTL | — | (read only) | see U1 | VERIFIED FROM SOURCE (dwc2 hw.h) |
| U2 | hot-plug silent | sysfs usb1/power/control | — | `on` | `auto` | VERIFIED FROM SOURCE (generic dwc2 params → partial power-down) |
| U3 | port never stable at boot | sysfs usb1/authorized | — | 0 then 1 | 1 | ASSUMED (timing) |
| U4 | port never stable at boot | dwc2 unbind/bind | — | — | — | ASSUMED (timing, PMIC rails moved after port power-up) |
| U5 | host PHY not in normal mode | GRF UOC1_CON0 0x2000811c / CON2 0x20008124 | 0x2000 / 0x0004 | 0 / 0 | SIDDQ = 0, SOFT_CON_SEL = 0 | CON2 value VERIFIED FROM VENDOR BINARY (`usb20host_phy_suspend`); SIDDQ bit VERIFIED FROM SOURCE |
| U6 | host PHY/controller stuck | CRU_SOFTRST_CON4 0x20000120 | 0x0700 | 0x0700 then 0x0000 | bits 8–10 = 0 | VERIFIED FROM VENDOR BINARY (`usb20host_soft_reset`) |
| U7 | hub never seen at all (line state SE0) | — (hardware) | — | — | HPRT0 LINESTATE = 0 | — |

## Ethernet rows

Symptom (test 2, box): EMAC + RTL8201F (`0x001cc816`) probe and MDIO works,
`carrier 0`, "Link is Down", RJ45 LEDs dark, the router sees nothing.
Note: the vendor Android kernel also never showed a link in any log we have
(`PHY: 0:00 - Link is Down`, no "Link is Up" anywhere). So **Ethernet has
never been seen working on this box at all**. The vendor needed a hack for the
MAC clock ("hzb test rmii clk get form clkin": GPLL 891 MHz cannot make
50 MHz, so it switched the MAC to the clock-in pin).
"speed 4294967295 not supported" is harmless: arc_emac reports `SPEED_UNKNOWN`
while the link is down, and `emac_rockchip_set_mac_speed` prints it
(VERIFIED FROM SOURCE).

### E0 (physical, no tool, do first)

Look at the board around the RTL8201F (a 32/48-pin QFN near the RJ45):

- **25.000 MHz crystal next to it** → the PHY makes its own clock and
  outputs 50 MHz on TXC to the SoC (what the vendor configured). Then E5 is
  wrong; focus on E1–E4.
- **No crystal, or a 50 MHz oscillator** → note where the oscillator output
  goes. If the PHY has no clock source of its own, it needs the SoC to drive
  50 MHz on GPIO3_C5 (E5).

Also: is the RJ45 a jack with magnetics, and are its LEDs wired at all?

### E1: read the PHY (read only)

```
mii dump
mii page7          # writes the page-select reg 31 = 7, reads, restores 0
```

- `BMCR` shows `POWER-DOWN(!)` or `ISOLATE(!)` → E2.
- `LPA` not `nothing received` → the PHY hears the router; the link is
  failing later (aneg/speed). Try `mii w 0 0x2100` (100 Mbit full, no aneg)
  and then `mii w 0 0x1200` (back to aneg).
- `LPA` = nothing received **and** BMCR is normal → the PHY's analog side is
  not running: clock (E0/E4/E5) or power.
- page 7 reg 16 (RMSR, ASSUMED layout): bit 12 = RMII clock direction
  (1 = 50 MHz is an INPUT on TXC; 0 = PHY outputs it), bit 3 = RMII mode
  (1 = RMII, 0 = MII), bits 11:8 / 7:4 = TX/RX timing offsets.
- page 7 reg 19: mainline `rtl8201_config_intr` wrote `0x0000` here during
  `phy_init_hw` (VERIFIED FROM SOURCE); the vendor Generic PHY never touched
  page 7 (VERIFIED FROM VENDOR BINARY: only genphy functions call
  `mdiobus_write`).

Success output: none (read only). Record the values.

### E2: take the PHY out of power-down / isolate

| | |
|---|---|
| address | PHY addr 0, reg 0 (BMCR) |
| mask / new | clear bits 11 (0x0800 PDOWN) and 10 (0x0400 ISOLATE); set 12 (aneg) and 9 (restart) |
| expected old | from E1. Normal is `0x1000`/`0x3100` (aneg on); bad is any value with `0x0800` or `0x0400` |
| source | IEEE 802.3 clause 22 bits (linux/mii.h), VERIFIED FROM SOURCE; whether the PHY is in that state: diag |

```
mii r 0                 # note the old value
mii w 0 0x1200          # aneg enable + restart (clears PDOWN/ISOLATE)
sleep 4; mii r 1; cat /sys/class/net/eth0/carrier
```

Success: `BMSR: link=UP aneg-complete=yes`, carrier `1`, RJ45 LEDs on, and on
the console `rockchip_emac 10204000.ethernet eth0: Link is Up - 100Mbps/Full`.
Undo: `mii w 0 <old>` (or reboot).

### E3: PHY soft reset

```
mii w 0 0x8000          # phylib re-inits the PHY (phy_init_hw) after a reset write
sleep 4; mii dump
```

Success as in E2. Note that phylib's re-init writes page 7 reg 19 = 0 again.

### E4: RTL8201F RMII mode bit (only if E1 shows RMSR bit 3 = 0)

```
mii pr 7 16             # old value, e.g. 0x....
mii pw 7 16 <old | 0x0008>
mii w 0 0x1200; sleep 4; mii r 1
```

Source: ASSUMED (RTL8201F page 7 register 16 layout from memory; mainline has
no RTL8201F init at all). Success: as E2. Undo: `mii pw 7 16 <old>`.
Do **not** flip bit 12 (clock direction) unless E0 tells you which side
drives the clock: two outputs fighting is what E5's preconditions avoid.

### E5: SoC drives the RMII clock (diagnostic, last)

Hypothesis: the PHY has no clock of its own and waits for 50 MHz from the
SoC. We mux GPIO3_C5 as clock-in (the vendor's choice), so nobody drives it.
The GRF and CRU fields are VERIFIED FROM VENDOR BINARY (`iomux_set` computes
GRF+0x98 for GPIO3_C, `0x3c52` = C5 function 2 = clock out) and VERIFIED FROM
SOURCE (`clk-rk3188.c`: CLKSEL_CON21 bit 0 mac_src parent gpll/dpll, bits
12:8 divider, bit 4 sclk_macref parent mac_src/ext_rmii; CLKGATE_CON2 bit 5).
That the board needs it: ASSUMED.

**Preconditions:** E0 found no 25 MHz crystal at the PHY and no 50 MHz
oscillator on that net, **or** E1 shows RMSR bit 12 = 1 (clock input) and
E2/E3 changed nothing. Otherwise two drivers could fight on one pin.

```
# 1. GPLL rate: clk_summary line "gpll" (diag sys). n = round(GPLL / 50 MHz)
#    GPLL 891 MHz -> n = 18 -> 49.5 MHz (1 % low: enough for link pulses/LEDs,
#    NOT for real traffic)     GPLL 594 MHz -> n = 12 -> 49.5 MHz
devmem 0x20000098 32            # old CLKSEL21, note it
devmem 0x20008098 32            # old GPIO3C iomux, expect 0x0000aeaa (C5 = f3)
# 2. mac_src = GPLL / n, sclk_macref = mac_src (bit 4 = 0); n = 18 shown:
devmem 0x20000098 32 0x1f111100   # mask 0x1f11: bits 12:8 = n-1 = 0x11, bit4 = 0, bit0 = 0 (gpll)
devmem 0x200000d8 32 0x00200000   # ungate mac_src (CLKGATE2 bit 5 = 0)
# 3. GPIO3_C5 -> function 2 (RMII clock OUT)
devmem 0x20008098 32 0x0c000800
mii w 0 0x8000; sleep 4; mii dump
```

For n = 12: `devmem 0x20000098 32 0x1f110b00`.
Success: RJ45 LEDs light, `BMSR link=UP` and/or `LPA` not empty, "Link is
Up" on the console. Then the fix for the image is: `emac_xfer` pin group
(function 2) plus a PLL that makes exactly 50 MHz. That is a real design
change, **not** for a blind rebuild.
Undo:
```
devmem 0x20008098 32 0x0c000c00   # C5 back to function 3 (clock in)
devmem 0x20000098 32 0x00100010   # sclk_macref back to ext_rmii
```

### E6: RTL8201F LED / interrupt register (LEDs only)

```
mii pr 7 19
```

If the LEDs stay dark while E2 reports link UP, the LED function bits in this
register are the suspect, since mainline zeroed it. The bit meanings are
ASSUMED, so try nothing blind. Compare with a vendor-side read if Android is
ever booted again with a working shell.

### E7: GRF_IO_CON3 bits 3:0 (vendor sets them)

```
devmem 0x20008100 32              # old, expect bits 3:0 = 0
devmem 0x20008100 32 0x000f000f   # set bits 3:0 (mask 0x000f), others untouched
```

VERIFIED FROM VENDOR BINARY: `rk30_vmac_register_set` does
`GRF_IO_CON3 |= 0x000f000f`. Meaning VERIFIED FROM TRM V1.3 (2026-12-02):
`drive_strength_ctrl_24` (bits 3:2) and `_23` (bits 1:0), "gpio3 and sdio"
(= the RMII pins GPIO3_C*), 00 2 mA, 01 4 mA, 10 8 mA, 11 12 mA; reset 0xc904.
So 0xf = both groups at 12 mA, the maximum. It cannot light the RJ45 LEDs (that is the
PHY's copper side), but it may matter once link is up and packets fail.
Success: after link-up, `udhcpc -i eth0 -n -q` gets a lease.
Undo: `devmem 0x20008100 32 0x000f0000`.

### E8: GRF_SOC_CON1 (expected already right)

Vendor and mainline both write `0x00030002` (bit 0 = 0, bit 1 = 1 = 100 Mbit).
VERIFIED FROM VENDOR BINARY and SOURCE. Only if diag shows otherwise:
`devmem 0x200080a4 32 0x00030002`.

## USB host rows

Symptom (test 2, box): `vcc_host` on (GPIO0_A3), root hub `usb1` has no
device, `usb usb1-port1: connect-debounce failed`,
`dwc2 101c0000.usb: Suspend wasn't generated`, and hot-plugging a pen drive
gives no message. The vendor sees the internal hub `1a40:0101` at 2.8 s, the
Wi-Fi `0bda:0179` behind it.
VERIFIED FROM VENDOR BINARY: the vendor host bring-up is
`hw_init` (GPIO0_A3 = 1) → `clock_init/enable` (otgphy1, hclk_otg1) →
`phy_suspend(0)` = GRF UOC1_CON2 `0x00040000` (SOFT_CON_SEL = 0) →
`soft_reset` = CRU_SOFTRST_CON4 bits 8, 9, 10 set, `udelay(5)`, cleared,
`mdelay(2)` → `dwc_otg_core_init`. It writes **no other GRF/PHY register,
and no GPIO for the hub** (constant-pin scan of all
`gpio_request/direction/set_value` calls: only 163 = GPIO0_A3 for USB).
VERIFIED FROM SOURCE: the mainline host node had only `snps,dwc2`, so dwc2
used generic parameters with partial power-down. "Suspend wasn't
generated" is printed by `dwc2_host_enter_partial_power_down`. **Test 3
fixes this in the DT** (Rockchip compatible → `power_down = NONE`).

### U1: read the port (read only)

`diag usb`. Look at:
- `HOST HPRT0`:
  - `PWR=1` is required (port power).
  - `CONNSTS=1` plus `LINESTATE=1` (J) means the hub's D+ pull-up is there: a device is present but enumeration fails.
  - `LINESTATE=0` (SE0) means nothing pulls up: the hub is not alive (U7).
- `PCGCTL STOPPCLK=1` means the core stopped the PHY clock (partial power-down, the test-2 situation).
- `UOC1_CON0 SIDDQ`, `UOC1_CON2 SOFT_CON_SEL`: expected 0 and 0 (our PHY patch clears SOFT_CON_SEL); see U5.
- `CRU_CLKGATE1 otgphy1 off` must be 0; `CRU_SOFTRST4 host` bits must be 0.
- `101c0000.usb/params`: `power_down` must be 0 on test 3.

### U2: keep the root hub awake (sysfs, test 2 and 3)

```
cat /sys/bus/usb/devices/usb1/power/control       # old: auto
echo on > /sys/bus/usb/devices/usb1/power/control
echo -1 > /sys/module/usbcore/parameters/autosuspend
```

Then unplug and replug the pen drive. Success: `usb 1-1: new high-speed USB
device number 2 using dwc2`, then `hub 1-1:1.0: USB hub found` /
`4 ports detected` (internal hub), then the stick (`usb-storage`,
`sd 0:0:0:0: [sda]`). Undo: `echo auto > …/power/control`.

### U3: re-run the root port connect (sysfs)

```
echo 0 > /sys/bus/usb/devices/usb1/authorized
sleep 1
echo 1 > /sys/bus/usb/devices/usb1/authorized
sleep 5; lsusb; dmesg | tail -n 20
```

Tests whether the port enumerates once the PMIC rails are settled. Our
kernel powers the port at ~1.2 s and the ACT8846 driver then moves vcc_io
3.0 → 3.3 V at ~1.30 s; a hub browning out then could explain the failed
debounce (ASSUMED). Success: as U2.

### U4: re-probe the host controller (sysfs)

```
echo 101c0000.usb > /sys/bus/platform/drivers/dwc2/unbind
sleep 1
echo 101c0000.usb > /sys/bus/platform/drivers/dwc2/bind
sleep 5; lsusb; dmesg | tail -n 30
```

Runs the whole PHY power-on (with our SOFT_CON_SEL + PHY reset patch) and
the dwc2 core init again. Success: as U2. If bind fails, reboot.

**Result on the box (test 3, `data/serial-test5-test3kernel-uart2.log`):
WORKS.** With `sleep 2` between unbind and bind, the hub `1a40:0101`, the
Wi-Fi `0bda:0179` and the pen drive (`sda`) appeared within ~3 s. The unbind
printed two kernel WARNs: `_regulator_put` (vbus enable count, harmless with
an always-on regulator) and `workqueue: cannot queue dwc2_hcd_start_func on
wq dwc2` (a dwc2 timer firing after the controller was freed: a real
use-after-free, fixed in test 4 by `kernel/patches/0002-*`). **Test 4 does
this automatically** in `/init` (at most two rebinds if nothing has
enumerated on the port by ~8 s), and probes USB only after the PMIC
(`phy-supply` on `&usbphy1`).

### U5: host PHY control bits (only if U1 shows them set)

```
devmem 0x2000811c 32              # UOC1_CON0, old
devmem 0x2000811c 32 0x20000000   # SIDDQ (bit 13) = 0: PHY analog on
devmem 0x20008124 32              # UOC1_CON2, old
devmem 0x20008124 32 0x00040000   # SOFT_CON_SEL (bit 2) = 0: exactly the vendor's resume write
# then U3
```

Sources: SOFT_CON_SEL write VERIFIED FROM VENDOR BINARY
(`usb20host_phy_suspend(…, 0)` stores `0x40000` at GRF+0x124); SIDDQ bit
VERIFIED FROM SOURCE (`phy-rockchip-usb.c UOC_CON0_SIDDQ`). The vendor never
writes UOC1_CON0/CON1/CON3 on the normal path (CON3 = `0x2a` only when it
*suspends* the PHY). Success: as U2. Undo: write the old bits back with the
same mask, or reboot.

### U6: vendor reset sequence for the host PHY + controller

```
echo 101c0000.usb > /sys/bus/platform/drivers/dwc2/unbind    # FIRST
devmem 0x20000120 32 0x07000700   # assert USBOTG1, USBPHY1, OTGC1 (bits 8,9,10)
devmem 0x20000120 32 0x07000000   # release (vendor waits 5 us in between; the shell is slower)
sleep 1
echo 101c0000.usb > /sys/bus/platform/drivers/dwc2/bind
sleep 5; lsusb; dmesg | tail -n 30
```

VERIFIED FROM VENDOR BINARY (`usb20host_soft_reset`: CRU+0x120 writes
`0x01000100`, `0x02000200`, `0x04000400`, `udelay(5)`, `0x01000000`,
`0x02000000`, `0x04000000`, `mdelay(2)`). Mainline resets only the PHY
(`SRST_USBPHY1`, our patch) and does a dwc2 core soft reset; the vendor also
resets USBOTG1 and OTGC1. Success: as U2.

### U7: hub never seen (HPRT0 line state SE0 with `PWR=1`)

Then it is hardware, not a register. Measure 5 V on the USB-A socket
(GPIO0_A3 switch). Check that the hub chip (FE1.1s-type, `1a40:0101`) has
power and that its 12 MHz crystal runs. The vendor uses no reset or power
GPIO for it (VERIFIED FROM VENDOR BINARY).

## Success messages on the console

| what | message |
|---|---|
| Ethernet link | `rockchip_emac 10204000.ethernet eth0: Link is Up - 100Mbps/Full - flow control off`; `cat /sys/class/net/eth0/carrier` = 1; `mii r 1` link=UP |
| DHCP | `udhcpc: lease of 192.168.x.y obtained` |
| USB hub | `usb 1-1: new high-speed USB device number 2 using dwc2`, `hub 1-1:1.0: USB hub found`, `hub 1-1:1.0: 4 ports detected` |
| Wi-Fi behind it | `usb 1-1.1: New USB device found, idVendor=0bda, idProduct=0179` |
| pen drive | `usb-storage 1-1.x:1.0: USB Mass Storage device detected`, `sd 0:0:0:0: [sda] … logical blocks`, `sda: sda1` |
| bad | `connect-debounce failed` again, `Suspend wasn't generated` (must not appear on test 3), `cannot reset`, `device descriptor read/64, error -71` (signal problem: U5/U6) |
