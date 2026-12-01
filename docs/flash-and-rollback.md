# Flashing a test kernel and rolling back (KIUI-3188 / RK3188)

**Status: every method below is UNTESTED on this box. Nothing has been
written to the box by this project. This is a procedure for a human.**

## 0. What changes and what never changes

* **Plan A (the first test) changes ONE partition: `kernel`** (8 MiB, mtd
  offset 0x4000 sectors). `boot`, `recovery`, `system`, `misc`, `userdata`
  and everything else stay original, so Android and Android recovery remain.
* The **loader area** (the IDB/boot loader in front of the partitions, eMMC
  sectors 0 … 0x1fff and the "parameter" block) is **not backed up** and is
  **never written** by any step here. Do not use any tool option that writes
  a loader, a parameter file, "erase all/IDB", or a full firmware update.
* Plan B (only if plan A shows the loader ignores the `kernel` partition)
  changes the `boot` partition instead. It needs a separate decision by Harsh,
  because the original plan said "boot stays original". Recovery stays
  original in plan B too.
* Storage note: the "NAND" is really an eMMC behind Rockchip's `rk29xxnand`
  wrapper (docs/formats.md §3). The loader and the tools below address it in
  the same partition units as `mtdparts` (512-byte sectors, relative to the
  firmware offset), so the offsets below are the mtdparts offsets.

| file | goes to | size |
|---|---|---|
| `out/kernel-uartN.img` | `kernel` partition, offset 0x4000, 0x4000 sectors | 8,388,608 (padded) |
| `out/ORIGINAL-kernel.img` | `kernel` partition (rollback) | 8,388,608 |
| `out/plan-b/boot-planB-uart2.img` | `boot` partition, offset 0x8000, 0x8000 sectors (plan B only) | 16,777,216 |
| `out/plan-b/ORIGINAL-boot.img` | `boot` partition (plan B rollback) | 16,777,216 |

All images are padded to the full partition size, so "read the partition
back and compare sha256 with `out/SHA256SUMS`" is a complete check.

## 1. Before the first write (mandatory pre-flight)

1. Check the images on the laptop: `cd ~/rk3188-box && (cd out && sha256sum -c SHA256SUMS) && python3 -m unittest discover -s tests`.
2. **Prove you can get into loader (rockusb) mode with the box's kernel not
   working.** You will need this to roll back if the test kernel hangs. Do it
   now, while everything is still original: power off, enter loader mode the
   same way you got the box to show USB ID `2207:310b` before (reset/recovery
   button held while powering on, or `adb reboot bootloader` from Android),
   and check `lsusb | grep 2207`.
3. With method B (below), **read** the `kernel` partition and compare it with
   the backup: it must be identical to `out/ORIGINAL-kernel.img`
   (sha256 `b9ec1e5b…c293`). Only when this read-back works are you allowed
   to write.

If step 2 does not work, stop: without loader mode there is no easy way back
from a hanging test kernel (see §5).

## Method A: write from Android with root ADB (vendor kernel) — UNTESTED

What you need: `adb` on the laptop (installed), the box on the LAN at
192.168.1.10:5555 with root adb (`id` → uid=0, seen on 2026-12-01).

```bash
adb connect 192.168.1.10:5555
adb -s 192.168.1.10:5555 shell cat /proc/mtd        # mtd1 must be: 00800000 00004000 "kernel"
adb -s 192.168.1.10:5555 shell ls -l /dev/block/mtdblock1
adb -s 192.168.1.10:5555 push out/kernel-uart2.img /data/local/tmp/k.img
adb -s 192.168.1.10:5555 shell dd if=/data/local/tmp/k.img of=/dev/block/mtdblock1 bs=16384
adb -s 192.168.1.10:5555 shell sync
# read back the whole partition and compare on the laptop
adb -s 192.168.1.10:5555 shell dd if=/dev/block/mtdblock1 of=/data/local/tmp/rb.img bs=16384 count=512
adb -s 192.168.1.10:5555 pull /data/local/tmp/rb.img build/rb-kernel.img
sha256sum build/rb-kernel.img out/kernel-uart2.img     # must be equal
adb -s 192.168.1.10:5555 shell rm /data/local/tmp/k.img /data/local/tmp/rb.img
adb -s 192.168.1.10:5555 shell sync
```

Then wait ~30 s (the `rknand_buffer` write-back thread flushes on its own
schedule) and reboot with the serial capture running.

What can go wrong: the rk29xxnand driver's write cache is not flushed before
power loss (→ sync, wait, then reboot by command, never by pulling power);
the read-back may come from the cache rather than the eMMC (so also verify
once more from loader mode with method B before trusting it).
Rollback: the same commands with `out/ORIGINAL-kernel.img` — but only while
Android still boots. If the test kernel boots (or hangs), Android is gone
until the kernel partition is restored with method B. **So method A never
replaces method B; it only avoids one trip into loader mode.**

## Method B: rkflashtool in loader (rockusb) mode — UNTESTED, recommended

What you need: `rkflashtool` (open source, supports RK3188 = USB ID
`2207:310b`). Either Ubuntu's package (`sudo apt install rkflashtool`) or
build it from https://github.com/linux-rockchip/rkflashtool (`sudo apt install
libusb-1.0-0-dev; make`). USB access needs sudo or a udev rule for 2207:*. A
USB A-to-A (or micro-USB, depending on the box's OTG port) cable from the
laptop to the box's **OTG** port.

```bash
# box powered off, enter loader mode, then:
lsusb | grep 2207                       # expect 2207:310b
sudo rkflashtool p | head -20           # prints the parameter block; mtdparts must
                                        # match data/cmdline.txt (kernel = 0x4000@0x4000)
# 1) read back BEFORE writing (pre-flight)
sudo rkflashtool r 0x4000 0x4000 > build/rb-before.img
sha256sum build/rb-before.img           # must be b9ec1e5b...c293 (= out/ORIGINAL-kernel.img)
# 2) write the test kernel (offset 0x4000, 0x4000 sectors = 8 MiB)
sudo rkflashtool w 0x4000 0x4000 < out/kernel-uart2.img
# 3) read back and compare
sudo rkflashtool r 0x4000 0x4000 > build/rb-after.img
sha256sum build/rb-after.img out/kernel-uart2.img     # must be equal
# 4) start the serial capture, then reboot the box
sudo rkflashtool b
```

rkflashtool also accepts partition names (`rkflashtool w kernel < file`);
the explicit numbers above are used so nothing depends on name parsing.
Double-check every command: **`w` writes; `r` reads.** Use only the
rkflashtool commands `p`, `r`, `w` and `b` in this procedure; never `e`
(erase), `P` (parameter write), any IDB/loader command, or a full-firmware
tool. Check `rkflashtool -h` of your version: command letters differ
slightly between versions.

Rollback (kernel partition back to the original):

```bash
sudo rkflashtool w 0x4000 0x4000 < out/ORIGINAL-kernel.img
sudo rkflashtool r 0x4000 0x4000 > build/rb-restored.img
sha256sum build/rb-restored.img          # must be b9ec1e5b...c293
sudo rkflashtool b
```

What can go wrong: wrong offset/size typed (→ always copy from this page;
the read-back check catches it, and only the `kernel` partition range
0x4000–0x7fff may ever be written); the box falls out of loader mode
(→ re-enter, repeat; a half-written kernel partition only affects booting,
the loader stays intact); the tool does not detect the device (cable in the
wrong port, missing udev permission).

## Method C: rkdeveloptool — UNTESTED, not recommended for this box

`rkdeveloptool` targets newer Rockchip SoCs and the "usbplug" loader. With
the 2013 RK3188 loader it may or may not talk rockusb correctly. If used:
`rkdeveloptool ld`, `rkdeveloptool rl 0x4000 0x4000 rb.img`,
`rkdeveloptool wl 0x4000 out/kernel-uart2.img`, `rkdeveloptool rd`. Prefer
method B.

## Method D: Rockchip Windows tools (RKBatchTool / AndroidTool) — UNTESTED

AndroidTool (a.k.a. RKDevTool) in loader mode can write a single partition
image to "kernel" (tick only the kernel row, untick everything else,
**never** tick "Loader"/"Parameter" or "Erase"). No read-back comparison is
built in, so prefer method B.

## Plan B: boot partition (only after test A showed the old kernel booting)

Same as method B with the boot partition numbers, offset 0x8000, size 0x8000:

```bash
sudo rkflashtool r 0x8000 0x8000 > build/rb-boot-before.img
sha256sum build/rb-boot-before.img       # must be c43cb88a...b856 (= out/plan-b/ORIGINAL-boot.img)
sudo rkflashtool w 0x8000 0x8000 < out/plan-b/boot-planB-uart2.img
sudo rkflashtool r 0x8000 0x8000 > build/rb-boot-after.img
sha256sum build/rb-boot-after.img out/plan-b/boot-planB-uart2.img
sudo rkflashtool b
# rollback:
sudo rkflashtool w 0x8000 0x8000 < out/plan-b/ORIGINAL-boot.img
```

In plan B Android does not boot any more (its ramdisk is gone from `boot`),
but **Android recovery still does** (separate partition, own kernel and
ramdisk), which gives a second way back via recovery + adb.

## 5. If nothing works any more (worst case)

* The loader is never written, so loader mode should always remain
  reachable; the kernel/boot partitions are restored as above.
* If loader mode cannot be reached by button, the RK3188 **maskrom** mode
  can be forced by shorting the eMMC clock (or data0) to ground while
  powering on (board-specific; find the eMMC test points first). In maskrom
  a Rockchip loader binary must first be sent over USB (e.g. a
  `RK3188Loader(L)_V2.xx.bin` from a stock firmware for this board family,
  with `rkflashtool`'s companion `rkunpack`/`rkflashloader`, Rockchip's
  `upgrade_tool`, or AndroidTool). **We do not have this loader file**: the
  loader area was not backed up. Getting one that matches this DDR setup is
  a risk of its own. After that, the partitions can be restored from the
  `_bk/` backups (only the `_bk/` copies; the top-level `*.img` files in the
  backup folder are empty).
* Partitions and their backups: misc 0x2000@0x2000, kernel 0x4000@0x4000,
  boot 0x8000@0x8000, recovery 0x10000@0x10000, backup 0x20000@0x20000,
  kpanic 0x2000@0x480000, system 0x100000@0x482000 (cache/userdata/user are
  not backed up: user data would be lost in a full restore).
