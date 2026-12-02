# Experiment: is there a USB VBUS switch for the pen drive, and could it explain the reboot failure? (read only)

**Answer: the switch exists, but it cannot be the cause, and it was not toggled.**
The boot ROM never boots from the USB pen drive. It loads the IDB, the DDR
blob and the loader from the **internal eMMC**, and every failed warm reset
fails in the ROM before even the DDR blob runs. The pen drive is only used by
Linux, long after that.

| | |
|---|---|
| Date | 2026-12-02, ≈ 22:15 IST |
| Prompt | CC-eth-reboot-usb-vbus-check (Opus 5.5, medium) |
| Box | `6.18.66-kiui-test10` after a power cycle; read-only ssh; nothing written, nothing toggled, no reboot, nothing flashed |
| Revert point | `6620849`; prompt's named point `b0d0b5a` |

## 1. VBUS control: yes

* DT (`kernel/dts/rk3188-kiui-box.dtsi`): `vcc_host: regulator-usb-host`,
  `regulator-fixed`, **GPIO0_A3 active high**, `regulator-always-on`,
  `regulator-boot-on`, `vbus-supply` of the dwc2 host (`101c0000`). Verified
  from the vendor kernel earlier: vendor GPIO 163 = GPIO0_A3, driven high by the
  host platform `hw_init`/`power_enable`. It feeds the internal 4-port hub
  (1a40:0101) with the Wi-Fi and the USB-A socket(s).
* Live: `regulator_summary`: `vcc_host` use 2, open 1, consumer `101c0000.usb-vbus`;
  debugfs gpio: `gpio-3 (regulator-usb-host) out hi`; GPIO0 DR = `0x00000009`,
  DDR = `0x00000009` (bit 3 output, high).
* The OTG switch (`vcc_otg`, GPIO3_D5) is off and unrelated (the micro-USB
  port goes to the laptop).
* GPIO0 is the always-on bank, so a SoC soft reset very likely leaves it high:
  the pen drive keeps its 5 V through a warm reset. That part of the theory holds.

## 2. Live toggle: not done

* There is no clean software path: the regulator is `always-on`, so the
  regulator framework will not switch it off, and no userspace consumer exists.
  The only way is a raw GPIO0 DR write with `devmem`.
* **The pen drive is `/dev/sda`, mounted as `/` (ext4).** Cutting its power
  would pull the root filesystem away under a running system. Test 4's capture
  shows what happens: I/O errors, `Aborting journal`, remounted read-only,
  plus a risk of filesystem damage. So it was not toggled.

## 3. Why it cannot fix the reboot anyway

* Every loader boot in every capture reads `SdmmcInit=0 20` (SD slot: no card)
  and `SdmmcInit=2 0` (**eMMC**: OK), then `FwPartOffset=2000`: the loader and
  `boot` come from the eMMC. The RK3188 boot ROM does not boot from a USB host
  port at all; its USB role is the Mask ROM *device* mode on the OTG port
  (2207:310b).
* The failures happen **before the DDR blob prints anything**: 24 ROM frames
  (SND) or endless frames with Mask ROM on USB (FST). The ROM can't load the
  IDB from the **eMMC**. The pen drive isn't involved at that stage; the theory is dead.

## Recommendation

Look at the eMMC side, which is what the ROM fails to read after a Linux warm reset:
* The vendor loader has an `emmc reset for reinit` path (string at FlashBoot
  0xe0ee). Disassembling it shows how the vendor itself recovers a warm eMMC
  (RSTn pin, power, or CMD0 sequence), read-only work on the laptop.
* Compare the eMMC pin mux, eMMC power/RSTn GPIOs and eMMC controller state
  that a warm reset keeps, between what the loader leaves and what Linux leaves.
  Our DT keeps the eMMC node disabled, so Linux should not touch it, but GRF
  iomux written for other devices could overlap eMMC pins.
