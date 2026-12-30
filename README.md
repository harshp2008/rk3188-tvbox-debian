# rk3188-tvbox-debian

Debian 13 on an old RK3188 Android TV box (KIUI-3188, sold as Kaiboer) with a current
kernel.org kernel (6.18.66 LTS + 27 local patches). This repo is a
**build-your-own-image toolkit and a lab notebook**, not a firmware download:
it contains no images, no eMMC backups and no vendor binaries. You build
everything from pinned, hash-checked sources and write it to your own box with
tools that refuse to run without a verified backup.

**Tested on ONE unit.** Every "works" below means "worked on that one box".

**Where it stands (as of 25 December 2026):** the box runs test 21
(`6.18.66-kiui-test21`, Debian 13, root on the eMMC) and is the always-on hub of
[mcp-gateway](https://github.com/harshp2008/mcp-gateway), in daily use. One
hardware issue is open: occasional USB resets of the pen drive
([below](#open-issues)).

---

## 1. Risk and recovery: read this first

Writing the wrong thing to a TV box's eMMC can leave it unbootable. This
project only ever writes the **`boot` partition** (16 MiB at eMMC sector
0xa000), and only through `tools/safe/flash-boot.py`, which first insists on a
verified backup and prints the rollback command. During development the box
was also driven into **Mask ROM** twice by experimental reboot code, and came
back each time with a power-cycle. Things you must have before you write
anything:

* a **UART serial console** on the board (3.3 V USB-serial adapter, 115200 8N1;
  on this box the header CN1 = uart2). Without it a failed boot is a black box;
* a micro-USB cable from the laptop to the box's **OTG** port, and
  `rkflashtool` on the laptop (Debian/Ubuntu package `rkflashtool`);
* a verified backup of **your own** box (`tools/safe/emmc-backup.py`).
  **Never restore another box's image**: it can brick a different box (other
  DDR/loader data, other layout). See `docs/backup-and-restore.md`.

### Step 0: can you reach loader mode? (do this before anything else)

1. Power unplugged. Micro-USB cable laptop → OTG port.
2. Hold the **reset button**, plug in power, keep holding ≈ 3–5 s, release.
3. `lsusb | grep 2207` must show **`2207:310b`**. Then run
   `tools/safe/doctor.py --serial-log <your capture>`. It only reads: it checks
   the loader answers, reads and checks the partition table, and compares it
   and the loader's serial banner with this project's box.

If `2207:310b` never appears, **stop here**: you have no way back if a boot
goes wrong.

### Recovery ladder

| situation | what you see | what to do | tested here? |
|---|---|---|---|
| new kernel does not boot or misbehaves | serial log stops / errors | loader mode (step 0), run the rollback command `flash-boot.py` printed (`rkflashtool w 0x8000 0x8000 < …boot-before-….img`), then `rkflashtool b` | yes, many times |
| Linux runs, want loader mode | — | `systemctl reboot --reboot-argument=loader` (test 11 and later) | yes |
| reboot hangs in the boot ROM | endless `RK310B` frames on serial, `2207:310b` on USB, but `rkflashtool r` / `doctor.py` gets no answer from a loader | **Mask ROM**: unplug power, wait, plug in again. The loader on the eMMC is untouched, so it starts normally | yes (2026-12-02, 2026-12-03) |
| loader area itself damaged | Mask ROM at every power-on | load a loader over USB in Mask ROM (`rkflashtool l < ddr-init`, `rkflashtool L < usb-loader`, from your box's own firmware), then restore from your backup. This project has never had to do it | **no** |

What can go wrong at the bottom of that ladder is why the first build is the
**first-test profile**: it refuses every eMMC write in the kernel and takes its
root filesystem from a USB stick (`docs/first-test-profile.md`).

Can a kernel be tried from RAM over USB without writing anything? **Not
verified**: the loader accepts the RAM-write/execute commands, but how it
jumps is unknown (`docs/usb-ram-boot.md`).

---

## 2. The box

From the stock firmware's `build.prop`, its parameter block, the vendor
kernel's `dmesg`/`cpuinfo` and our own kernel (details:
`boards/kaiboer-kiui-3188/README.md`, `docs/hardware-from-log.md`):

| | |
|---|---|
| model | `KIUI-3188`: sold as Kaiboer (per the owner); the firmware itself only says `KIUI-3188` (stock build `rk31sdk-eng 4.2.2 JDQ39`, Feb 2014, manufacturer field `rockchip`) |
| SoC | Rockchip RK3188: 4 × Cortex-A9 up to 1.416 GHz, Mali-400 MP4 |
| RAM | 2 GiB DDR3 |
| storage | 7.22 GiB eMMC |
| Ethernet | RK3188 EMAC + Realtek RTL8201F 10/100 PHY (RMII) |
| Wi-Fi | Realtek RTL8188EU on an internal USB hub |
| video | HDMI (IT66121) and AV (RK1000) |
| stock OS | Android 4.2.2 |

### Why "kiui" everywhere

`kiui` is the board's own name from its stock firmware: `ro.product.model=KIUI-3188`
in Android's `build.prop` and `MACHINE_MODEL:KIUI-3188` in the loader's parameter
block. The project uses it on purpose for everything that is specific to this
board: file names (`rk3188-kiui-box.dts`), device-tree properties (`kiui,rmii-tx-offset`),
kernel parameters (`mmcblk.kiui_force_ro`), log prefixes (`kiui-rst:`) and the
kernel release (`6.18.66-kiui-test21`). It is kept as is: renaming would change
every image hash, including the one of the image that ran on the box. A port to
another board would use that board's own name the same way (`docs/porting.md`).

## 3. What this project does

* Builds a **kernel.org 6.18.66** kernel for the box (27 patches in
  `kernel/patches/`, device tree in `kernel/dts/`) with a small **busybox
  initramfs** inside it.
* Packs it as the Android `boot.img` the vendor loader expects (with the
  Rockchip id the loader checks).
* Boots **Debian 13 "trixie"** (armhf, systemd) with its root on an eMMC
  partition (`emmcroot`, the old Android `user` area); a USB stick with a Debian
  root is the fallback and can be forced.
* Keeps the vendor loader and the rest of Android's partitions as they were.

### What works (on the one unit)

| | | details |
|---|---|---|
| kernel 6.18.66, 4 CPUs, 2 GiB | yes | |
| USB host (USB stick root) and USB OTG gadget (network + console over the cable) | yes | `docs/INDEX.md` → USB |
| Ethernet 100 Mbit/s | yes; the large-frame loss and TX underflows are fixed | AXI QoS + RMII TX timing fixes |
| `reboot` | yes, comes back by itself | eMMC de-init before reset, as the vendor loader does |
| `reboot loader` (flash mode from Linux) | yes | |
| root on the eMMC, USB-stick fallback and override | yes | since test 17 |
| eMMC write guard (only `emmcroot` writable; nothing in the first-test profile) | yes | patches 0020/0023 |
| Tailscale (remote ssh without opening a port) | yes, since test 21 | `docs/tailscale.md` |
| always-on use: the box runs the hub of [mcp-gateway](https://github.com/harshp2008/mcp-gateway), fronting the owner's laptops | yes, since test 21 (3 Dec 2026), running day to day | `docs/mcp-hub.md` |

### Tests 17 to 21

All on the box on 3 December 2026 (the dates inside the records; some of their
file names say `2026-12-04`).

| test | change | result on the box | record in `docs/experiments/` |
|---|---|---|---|
| 17 | initramfs roots from the eMMC (`emmcroot`), pen drive as fallback | **passed**: flashed, Debian boots from the eMMC, override file and reboots work | `2026-12-04_0300_emmc-root-test17-on-box.md` |
| 18 | SD/eMMC controller's PWREN set before the reboot CMD0; 5 s pen-drive wait | passed, except that PWREN did not change the missing CMD0 "done" | `…_0600_test18-on-box.md`, `…_0700_test18-unplugged-boot.md` |
| 19 | diagnostics only | found the cause: dw_mmc's interrupt handler ate the CMD0 "done". One trial variant left the box in Mask ROM; a power-cycle recovered it | `…_0800_test19-cd0-diagnosis.md`, `…_0900_test19-variants-and-test20.md` |
| 20 | controller interrupts off before the CMD0 | passed: "done" reported on every reboot | `…_1000_test20-on-box.md` |
| 21 | TUN and policy routing, for Tailscale | passed; Tailscale runs at boot | `…_1400_tailscale-test21.md` |

After test 21 the box was set up as the MCP hub, with nothing flashed
(`…_1500_mcp-hub-on-box.md`, `docs/mcp-hub.md`).

### Open issues

* **Pen drive USB resets.** The stick (a USB 3.2 drive running at USB 2.0
  behind the on-board hub) is sometimes reset by the host, mostly right after
  it is detected: 12 of 78 boots with the drive since the 32 KiB request cap.
  In a 12 GiB read-only stress run it reset twice with no failed read and
  identical checksums; the eMMC had no events. It only carries the rescue
  system now. Next step: try a different drive in the same socket
  (`docs/experiments/2026-12-04_1300_gadget-console-and-pendrive-resets.md`).
* The pen drive's rescue system does not have the fix for the slow shutdown
  caused by a login on the USB console.
* The automatic fallbacks from a damaged or missing eMMC root are tested on
  the laptop only.
* Restoring from an eMMC backup has never been run on the box.

### Not done

HDMI output (planned next), Wi-Fi, sound, GPU/video acceleration, IR remote.
The SD card slot is in the device tree but untested. Power-off halts but does
not cut power.

## 4. The boot chain in plain words

1. **Boot ROM** (inside the RK3188) reads the ID block at the start of the eMMC,
   runs its DDR init, then starts the **vendor loader** (V1.28, first 4 MiB of
   the eMMC). Never touched by this project.
2. The **loader** reads the **parameter block** at eMMC sector 0x2000 (the
   partition table), then loads the **`boot` partition**: an Android boot image
   whose id field must be the Rockchip SHA1, or it refuses it (and restores
   `boot` from the `backup` partition). Holding reset at power-on, or
   `reboot loader`, makes it wait for `rkflashtool` on USB instead.
3. The loader jumps to our **kernel** (zImage with the device tree appended).
4. The kernel runs the built-in **initramfs** `/init`: brings up the USB gadget
   (laptop sees a network interface and a serial console), checks the root
   filesystem with `e2fsck`, picks the root (eMMC `emmcroot`, else the USB stick)
   and switches to **Debian**.
5. On **reboot**, the kernel puts the eMMC back into the state the boot ROM
   expects (CMD0 pre-idle, 1-bit bus, reset pulse) before resetting the chip;
   without that the box hangs in the boot ROM.

## 5. Using it (safe path)

```bash
git clone https://github.com/harshp2008/rk3188-tvbox-debian && cd rk3188-tvbox-debian
cp local.env.example local.env          # put YOUR box's MAC in it (optional)
PROFILE=firsttest tools/build-all.sh    # fetch (pinned), build, compare with reference hashes
tools/safe/doctor.py --serial-log stock-boot.log     # box in loader mode
tools/safe/emmc-backup.py --via loader              # read twice, must match
tools/safe/flash-boot.py --backup backups/emmc-… out/test21-firsttest/plan-b/boot-planB-uart2.img
rkflashtool b
```

Needs: Linux x86-64, ~10 GB free, `git`, `curl`, `gpg`, `xz`, `bzip2`, `make`,
`gcc`, `bc`, `perl`, `bison`/`flex` (or Debian/Ubuntu `apt-get` to fetch them
locally), `dpkg-deb`, `python3`, `rkflashtool`, `e2fsprogs`. No sudo, nothing installed system-wide. The Debian
root filesystem for the USB stick: `tools/build-rootfs.sh` and
`docs/pen-drive-setup.md`. Tests: `tests/run-all.sh` (laptop only).

### Which tools have run on real hardware

On this project's one box, 2026-12-03 (output and details: `docs/toolkit-real-runs.md`):

| | real box | notes |
|---|---|---|
| `tools/safe/doctor.py` | **validated** | reported the box as matching; a block-size bug found on the box was fixed |
| `tools/safe/emmc-backup.py --via loader` | **validated** | two runs, both reads matched each time; ≈ 25 min |
| `tools/safe/emmc-backup.py --via ssh` | **validated** | under the first-test profile; whole card incl. loader area |
| `tools/safe/compare-backups.py` | **validated** | |
| `tools/safe/flash-boot.py` | **validated** | refuses without a backup; flashed test 20, the first-test profile and test 20 again; read-backs matched |
| first-test profile | **validated** | booted from the USB stick, eMMC unchanged, reboot and `reboot loader` work |
| `tools/build-all.sh` | **validated** | fresh clone reproduces every reference hash |
| restore from a backup | not run | `docs/backup-and-restore.md` |
| `doctor.py` on a box that differs, flasher read-back mismatch | fake device only | `tests/test_safe_tools.py` |
| RAM boot over USB | not verified | `docs/usb-ram-boot.md` |

Porting to another RK3188 box: `docs/porting.md`, and with an AI agent:
`docs/ADAPT-WITH-CLAUDE-CODE.md`.

## 6. Where things are

| | |
|---|---|
| `docs/INDEX.md` | **docs index**: the Ethernet, reboot and eMMC fixes without reading every experiment |
| `docs/ARCHITECTURE.md` | the layout: folders, the build chain, what may not move |
| `docs/experiments/` | the lab notebook: every test, in order, with hashes and results |
| `docs/archive/` | finished test plans and checklists |
| `boards/kaiboer-kiui-3188/` | everything specific to this board |
| `kernel/` | patches, device tree, config fragment, resolved configs per test |
| `initramfs/` | `/init` and helpers (busybox) |
| `rootfs/` | Debian overlay files |
| `tools/` | fetch/build/pack scripts, `rkimg.py`, `tools/safe/` (doctor, backup, flasher), `tools/publish/` |
| `tools/box/` | measurement and install scripts used against a running box |
| `tests/` | laptop-only tests (`tests/run-all.sh`) |
| `data/` | serial logs and read-only dumps from the box, personal identifiers removed |

## 7. Licences

Kernel patches (`kernel/patches/`) and device tree sources (`kernel/dts/`):
**GPL-2.0-only**, like the kernel they change. Everything else written for this
project (scripts, tools, tests, docs): **MIT**. See `LICENSE`.
