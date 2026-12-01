# First boot checklist (for Harsh)

Status: the images are **built and checked on the laptop only**. Nobody has
booted them on the box. Flashing procedure and rollback: `docs/flash-and-rollback.md`.

## What to prepare

* The laptop with the serial adapter on CN1 (GND, TX, RX; 3.3 V; 115200 8N1)
  as before.
* For later (not needed for the first test): an SD card or USB stick with an
  ext4 partition 1 labelled `rootfs` (`mkfs.ext4 -L rootfs /dev/sdX1`) that
  holds an armhf root filesystem with `/sbin/init`. Without such a card the
  test simply ends in the busybox shell, which is the goal of test 1.
* An Ethernet cable to the router (DHCP), plugged in before power-on.
* Proof that loader mode works (pre-flight in `docs/flash-and-rollback.md` §1).

## Recording the serial output

The same way as the earlier captures:

```bash
stty -F /dev/ttyUSB0 115200 raw -echo
cat /dev/ttyUSB0 | tee ~/tv-box-backup/serial-test-kernel-uart2-$(date +%Y%m%d-%H%M).log
```

Start the capture **before** the box is powered/rebooted. Keep the log of
every attempt (they are the evidence for the next step). To type into the
busybox shell, use your usual terminal program (e.g. `picocom -b 115200
/dev/ttyUSB0`) instead of `cat`.

## Which image, in which order

1. `out/kernel-uart2.img` — uart2 is the likely CN1 UART (its clock is the
   only UART clock held by the vendor kernel; uart0 and uart3 are used by
   other drivers; uart2 is the RK3188 SDK/loader debug port).
2. `out/kernel-uart1.img` — the only other UART not used by the vendor kernel.
3. `out/kernel-uart3.img`
4. `out/kernel-uart0.img`

Move to the next one **only** if the previous one gave "no output at all"
(case 2 below). Any other outcome means the UART is right.

## What you should see, stage by stage

| stage | expected output |
|---|---|
| 1. Loader (unchanged) | `DDR Version 1.04 …`, `Memory OK`, `SdmmcInit=…`, `Boot ver: 2013-11-21#1.28`, `start_linux=====…`, `Starting kernel...@0x60408000` |
| 2. Decompressor | **nothing** for about 1–3 s (the zImage unpacks itself silently; there is no early debug UART code in this build) |
| 3. Kernel (earlycon) | `Booting Linux on physical CPU 0x0` / `Linux version 6.18.66-kiui-test1 …` / `Machine model: KIUI-3188 RK3188 box - TEST - console uart2` / `earlycon: uart0 at MMIO 0x20064000 …` ("uart0" is just earlycon's own counter; the address tells which UART) then many driver lines, `SMP: Total of 4 processors activated`, `printk: console [ttyS2] enabled` |
| 4. Our init | a block starting with `RK3188 test kernel: up`, then os-release, uname, cpuinfo (4 CPUs), meminfo (~2 GB), the regulator list, `ip link`, the dmesg tail |
| 5. Network | `[init] eth0 found …`, `carrier=1`, `udhcpc: … bound`, an IP address |
| 6. Root fs | `no filesystem labelled 'rootfs' found` (expected without a card), then a `#` prompt. Try `uname -a`, `cat /proc/interrupts`, `ping -c 3 <router>`, `cat /proc/partitions` |

`reboot` in the shell should reboot the box (via the CRU soft reset). Each
reboot runs the test kernel again until the kernel partition is restored.

## Failure patterns and the single most likely cause

| what you see | most likely cause | what to do |
|---|---|---|
| **A. The old Android kernel boots** (`Linux version 3.0.36+ … #159`, Android starts as before) | The loader takes the kernel from inside `boot.img` and ignores the `kernel` partition (docs/formats.md §2). | Harmless. This answers the biggest open question. Restore `ORIGINAL-kernel.img` (tidy), then decide about plan B (`out/plan-b/boot-planB-uart2.img` into the `boot` partition; Android recovery stays). |
| **B. Nothing at all after `Starting kernel...@0x60408000`** (wait 30 s) | Wrong console UART. | Flash the next variant in the order above. If all four are silent: the kernel dies before earlycon (bad load/entry assumption) — next step is a build with DEBUG_LL low-level output (ask Claude; needs the UART known, so do it with uart2 first). |
| **C. Kernel output starts, then stops** without a panic | A driver hangs on hardware that differs from the guess (most likely the PMIC on i2c1, the EMAC clock, or USB VBUS). | Send the log. The last line names the driver; that node gets disabled in the DT for the next try. |
| **D. `Kernel panic - not syncing: …`** | Read the line. `No working init found` / `VFS: Unable to mount root fs` = initramfs problem (should not happen: it is embedded). Anything in `clk`/`regulator`/`i2c` = PMIC/clock guess. | Send the log; the panic waits on screen (`panic=0`). |
| **E. Banner and shell OK, but no `eth0`** | The EMAC driver did not probe: PHY power or the 50 MHz clock (see `dmesg | grep -i -e emac -e phy -e mdio`). | In the shell: `dmesg | grep -i -e emac -e phy -e mdio -e regulator` → send the output. |
| **F. `eth0` exists, but carrier=0 / DHCP fails** | No cable/link, or the PHY is held in reset/unpowered by a GPIO we do not know. | Check the cable and the router LED; `ip link set eth0 up; cat /sys/class/net/eth0/carrier`; send the output. |
| **G. Box resets in a loop** | A watchdog left running by the loader (not seen in the vendor log) or a crash before printing. | Restore the original kernel, send the log. |

After the test (any outcome): restore `out/ORIGINAL-kernel.img` with
`docs/flash-and-rollback.md` method B, read back, compare, and check that
Android boots as before.

## What is still unknown (and how this test answers it)

1. **Kernel source of the loader** (kernel partition vs boot.img) → outcome A vs anything else.
2. **Console UART** → the first variant that prints.
3. **PMIC bus/address** → the regulator list in stage 4 (`vdd_arm 1000000 enabled` etc. if found; if missing, nothing was changed).
4. **PHY power/reset** → stage 5.
5. **SD power/card detect, USB VBUS** → `cat /proc/partitions` with a card/stick inserted.
