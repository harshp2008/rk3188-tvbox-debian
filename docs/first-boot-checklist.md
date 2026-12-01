# First boot checklist — test 3 (live debug kit), then test 2 below

## Test 3 (2026-12-01, evening) — NOT yet tried on the box

Test 2 is on the box (`data/serial-test4-test2kernel-uart2.log`): our kernel
boots, EMAC + RTL8201F PHY probe (no link), USB host port dead
(`connect-debounce failed`), USB gadget works. **Test 3** =
`out/test3/plan-b/boot-planB-uart2.img`, sha256
`87775a5460f5e0623c4c11b5144a2b8e217d7ff37c950a263992379c5da13723`
(Rockchip id `13f76892134c40385d9115ab26dbb30f3d2a0d4b`), kernel
`6.18.66-kiui-test3`. Changes from test 2, nothing else:

| area | change | evidence |
|---|---|---|
| kernel | `/dev/mem` on (`CONFIG_DEVMEM`, STRICT: MMIO only); `CONFIG_DEBUG_FS` | test 2 had no /dev/mem, so `devmem` could not work |
| initramfs | `/bin/diag` (read-only snapshot), `/bin/mii` (PHY registers), debugfs mounted | `docs/live-poke-table.md` |
| DT | USB host controller gets `rockchip,rk3188-usb`, `rockchip,rk3066-usb` → dwc2 Rockchip parameters (no partial power-down) | mainline 6.18 sources; cures the silent hot-plug; boot-time debounce: unknown |

Before writing (box in loader mode):

```bash
rkflashtool r 0x8000 0x8000 > build/pre-test3-boot.img
```

```bash
rkflashtool r 0x20000 0x20000 > build/pre-test3-backup.img
```

```bash
rkflashtool r 0x2000 0x2000 > build/pre-test3-misc.img
```

```bash
sha256sum build/pre-test3-boot.img build/pre-test3-backup.img build/pre-test3-misc.img
```

| read-back | must be | if not |
|---|---|---|
| `boot` | `7b00faefefe6dbe7a9aeb88d8a397c53ab8c189215aad2994ed02e6723b074d8` (test 2, now on the box) | **stop**, send the hash |
| `backup` | `1496cd6ea12ece02ea76a967443aafd1f68b3d52a7437ed7bacb689b4b7cc733` | **stop**: it is the loader's restore source |
| `misc` | `bb9f8df61474d25e71fa00722318cd387396ca1736605e1248821cc0de3d3af8` (all zero) | stop |

Write, read back, compare:

```bash
rkflashtool w 0x8000 0x8000 < out/test3/plan-b/boot-planB-uart2.img
```

```bash
rkflashtool r 0x8000 0x8000 > build/rb-test3-after.img
```

```bash
sha256sum build/rb-test3-after.img out/test3/plan-b/boot-planB-uart2.img
```

Both must be `87775a54…3723`. Then `rkflashtool b`. Rollback = write test 2
(`out/plan-b/boot-planB-uart2.img`, 7b00faef…) the same way.

Success on the console (uart2): `Linux version 6.18.66-kiui-test3`;
`VERSION="test3 (2026-12-01)"`; `[init] live debug kit: 'diag' …`; **no**
`dwc2 101c0000.usb: Suspend wasn't generated`; the gadget as in test 2
(laptop sees usb0 + ttyACM). Then at the shell: `diag > /tmp/d.txt; cat /tmp/d.txt`
(or just `diag`) with the serial log running, and work through
`docs/live-poke-table.md` in its safe order. If `connect-debounce failed`
is gone, plug the pen drive: the hub `1a40:0101` and the stick should appear.

---

# Test 2 (kept for reference)

Status (2026-12-01, afternoon): **test 1 worked** — our kernel booted from
`boot` to the busybox shell on uart2 (`data/serial-test3b-planB-fixed-uart2.log`,
image `boot-planB-uart2.img` sha256 `d764f227…8041`). Not working in test 1:
Ethernet (`error -5: cannot register MDIO bus`) and the USB-A port (nothing
enumerates, `usb2-port1: connect-debounce failed`).

**Test 2** (this document) = the new `out/plan-b/boot-planB-uart2.img`
(sha256 `7b00faefefe6dbe7a9aeb88d8a397c53ab8c189215aad2994ed02e6723b074d8`, kernel `6.18.66-kiui-test2`). Built and
checked on the laptop only, **UNTESTED on the box**. What changed:

| area | change | evidence |
|---|---|---|
| Ethernet | PHY reset GPIO3_D2 (active low, 20 ms) released before the MDIO scan; RMII clock pin GPIO3_C5 as clock **input** (function 3) | vendor kernel binary (`docs/hardware-from-log.md`) |
| USB host | PHY driver patch: clear the PHY's software-control bit and pulse the PHY reset on power-on; `vbus-supply` linked | vendor driver does the same; cause ASSUMED |
| USB OTG | micro-USB port = USB **gadget**: network `usb0` 192.168.7.2 + serial console `ttyGS0`; OTG VBUS pin GPIO3_D5 held low | vendor binary |
| init | rootfs search on `sda1 sda2 sda mmcblk0p1`, 20 s, diagnostics on failure; first-boot Debian setup | — |
| kernel | systemd prerequisites (cgroups, inotify, autofs, …), configfs gadget, UAS, IPv6 | — |

Flashing procedure and rollback: `docs/flash-and-rollback.md` (rkflashtool,
`boot` = 0x8000 sectors at 0x8000). Pen drive: `docs/pen-drive-setup.md`.

## Before writing anything (box in loader mode)

```bash
rkflashtool r 0x8000 0x8000 > build/pre-test2-boot.img
```

```bash
rkflashtool r 0x20000 0x20000 > build/pre-test2-backup.img
```

```bash
rkflashtool r 0x2000 0x2000 > build/pre-test2-misc.img
```

```bash
sha256sum build/pre-test2-boot.img build/pre-test2-backup.img build/pre-test2-misc.img
```

| read-back | must be | if not |
|---|---|---|
| `boot` | `d764f22783e5…8041` (test-1 image, still there) **or** `c43cb88a832e…b856` (original, if you restored it) | **stop**, do not write; send the hash |
| `backup` | `1496cd6ea12e…` (the loader's restore source) | **stop** — without it a bad image cannot auto-recover |
| `misc` | `bb9f8df61474…` (all zero) | stop (a non-zero misc can send the loader into recovery) |

Then write and read back:

```bash
rkflashtool w 0x8000 0x8000 < out/plan-b/boot-planB-uart2.img
```

```bash
rkflashtool r 0x8000 0x8000 > build/rb-test2-after.img
```

```bash
sha256sum build/rb-test2-after.img out/plan-b/boot-planB-uart2.img
```

Both lines must show `7b00faefefe6dbe7a9aeb88d8a397c53ab8c189215aad2994ed02e6723b074d8`. Then `rkflashtool b`.

## What to connect

* Serial adapter on CN1 (uart2, 115200 8N1), capture started **before** power-on:

```bash
stty -F /dev/ttyUSB0 115200 raw -echo
```

```bash
cat /dev/ttyUSB0 | tee ~/tv-box-backup/serial-test2-uart2-$(date +%Y%m%d-%H%M).log
```

* Ethernet cable to the router (DHCP).
* The 32 GB stick in the USB-A port: **first without the Debian image**
  is fine (then stage 7 shows the "no rootfs" diagnostics), or with the
  image from `docs/pen-drive-setup.md`.
* The micro-USB cable from the laptop in the OTG port (as now). The box
  never drives 5 V into it (OTG VBUS GPIO held low).

Ignore the junk before `DDR Version 1.04 20130517` (0xEE bytes, `nected`
lines, `RK310B` frames).

## What you should see, stage by stage

| stage | success looks like | failure looks like |
|---|---|---|
| 1. Loader | `Boot ver: 2013-11-21#1.28`, `start_linux=====…`, **no `SHA ERROR!`**, `Starting kernel...@0x60408000` | `SHA ERROR!` → loader restores `boot`, Android boots (send log) |
| 2. Kernel | `Linux version 6.18.66-kiui-test2`, `Machine model: KIUI-3188 RK3188 box - TEST - console uart2`, `printk: legacy console [ttyS2] enabled` | `…-kiui-test1` = old image still in `boot` |
| 3. Ethernet (kernel) | `rockchip_emac 10204000.ethernet: ARC EMAC detected`, `MAC address is now 02:00:00:00:00:de`, **no** `cannot register MDIO bus` | `error -5: cannot register MDIO bus` again → PHY still silent (see table below) |
| 4. USB host | `usb 2-1: new high-speed USB device number 2 using dwc2`, `usb 2-1: New USB device found, idVendor=1a40, idProduct=0101` (internal hub), `hub 2-1:1.0: 4 ports detected`, then `usb 2-1.N: … idVendor=0781` (SanDisk) and `0bda:0179` (Wi-Fi) | `usb2-port1: connect-debounce failed` again → host PHY still wrong |
| 5. USB storage | `usb-storage 2-1.N:1.0: USB Mass Storage device detected`, `scsi host0: usb-storage …`, `scsi 0:0:0:0: Direct-Access SanDisk …`, `sd 0:0:0:0: [sda] … (30.x GB/28.x GiB)`, **`sd 0:0:0:0: [sda] Attached SCSI removable disk`** | hub seen but no `sd 0:0:0:0` → stick or usb-storage problem |
| 6. Our init | `RK3188 test kernel: up`, os-release `test2`, regulator list (with `vcc_otg 5000000` **disabled**), then `[init] gadget: UDC 10180000.usb bound; usb0 = 192.168.7.2/24 …` | `[init] gadget: no USB device controller …` → OTG not in peripheral mode |
| 6b. Ethernet (init) | `[init] eth0 found (EMAC + PHY OK)`, `[init] eth0 link up after Ns`, `DHCP OK`, an address; kernel: `eth0: Link is Up - 100Mbps/Full` | `[init] no eth0` (PHY/MDIO), or `no link` (cable / PHY clock) |
| 7. Root fs | `[init] found rootfs on /dev/sda (… LABEL="rootfs" …)`, `[init] mounted /dev/sda read-only on /newroot` | `[init] NO filesystem labelled 'rootfs' found after 20s. Why:` + per-device reason + `lsusb` + USB dmesg lines → send them |
| 8. First boot only | `[init] FIRST BOOT of this Debian image`, `step 1/2: debootstrap --second-stage`, many `I: Unpacking …` / `I: Configuring …` (20–60 min), `I: Base system installed successfully.`, `step 2/2 …`, `[firstboot] …` lines incl. ssh host key fingerprints, `[firstboot] done`, `[init] first boot finished OK` | `FIRST BOOT FAILED (exit code N)` → you get a shell, the stick is mounted rw on `/newroot`; send `/newroot/var/log/rk3188-first-boot.log` (next boot retries) |
| 9. systemd | `[init] switching to /dev/sda:/sbin/init`, `systemd 257… running in system mode`, `Welcome to Debian GNU/Linux 13 (trixie)!`, `[  OK  ]` lines, `Reached target multi-user.target` | stuck at a `[ *** ] A start job is running …` → wait 90 s, send the log |
| 10. Login | `Debian GNU/Linux 13 rk3188-box ttyS2` and `rk3188-box login: root (automatic login)` | — |
| 11. ssh on usb0 | from the laptop (below): `ssh root@192.168.7.2` → root shell (needs your public key in the image) | `Permission denied (publickey)` = no key in the image (add one on the console) |

Without the stick, stage 7 ends in the busybox shell (`#`), with a second
shell on the USB serial port.

## Laptop side of the USB cable

The box appears as `1d6b:0104` "RK3188 KIUI box (ECM network + ACM console)":
a network interface (`cdc_ether`, named `usb0` or `enx…`) and `/dev/ttyACM0`.

```bash
ip -br link | grep -E 'usb|enx'
```

```bash
nmcli con add type ethernet ifname <that-interface> con-name rk3188-usb ipv4.method manual ipv4.addresses 192.168.7.1/24 ipv6.method disabled
```

```bash
nmcli con up rk3188-usb && ping -c 3 192.168.7.2
```

```bash
picocom -b 115200 /dev/ttyACM0
```

## Failure patterns and the most likely cause

| what you see | most likely cause | what to send / do |
|---|---|---|
| `cannot register MDIO bus` again | PHY reset needs a longer post-delay, or the PHY is at another MDIO address | `dmesg \| grep -i -e emac -e mdio -e phy`; in the shell `cat /sys/kernel/debug/gpio` is not available (no debugfs) — send the log |
| `eth0` exists, link never up | RMII clock in/out still wrong, or cable | `ip -s link show eth0`, `cat /sys/class/net/eth0/carrier` |
| `connect-debounce failed` again | the host PHY problem is not the soft-control bit; next suspect: the hub's own reset/power | the full log; `cat /sys/kernel/debug/usb/devices` is not available — send `dmesg \| grep -i usb` |
| hub OK, stick not seen | stick in a dead socket, or needs more current | try the other USB-A socket; send `lsusb` |
| `[init] gadget: …` errors | OTG controller not in peripheral mode / configfs | send the lines |
| no `usb0` on the laptop | cable is power-only, or the gadget did not bind | `dmesg -w` on the laptop while replugging |
| first boot fails | a package's maintainer script failed on the box | `/newroot/var/log/rk3188-first-boot.log` |
| box resets in a loop | crash early or watchdog | restore `boot` (below), send the log |

## Rollback

`rkflashtool w 0x8000 0x8000 < out/plan-b/ORIGINAL-boot.img`, read back,
must be `c43cb88a…b856` → Android. Or put the test-1 image back: it is in
git (`git show 147c1bb:out/plan-b/boot-planB-uart2.img > build/test1-boot.img`)
and also in `build/rbB2-after.img` (the box's own read-back), sha256
`d764f227…8041`. If our image fails the
loader's hash check, the loader restores `boot` from `backup` by itself
(seen in the old test 2).

## Still unknown after the laptop work

1. Whether the PHY answers with the reset released and the clock pin as input (stage 3).
2. Whether the soft-control fix makes the host port enumerate (stage 4).
3. The PHY model (its ID appears once MDIO works).
4. How long the first-boot package configuration takes on this CPU (stage 8).
5. Whether the kernel's jitter entropy unblocks `getrandom()` quickly (ssh key generation at first boot; test 1 reached `crng init done` only at 444 s while idle).
