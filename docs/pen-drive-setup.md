# Pen drive setup: Debian root filesystem for the RK3188 box

Written 2026-12-01. **Built and checked on the laptop only; nothing here has
run on the box yet.** Everything below that needs `sudo` is marked; nothing
else does.

## What the image is

`build/rootfs/rootfs.img` (git-ignored; recipe `tools/build-rootfs.sh`):

* one bare **ext4 filesystem, label `rootfs`, 8 GiB**, no partition table
  (it goes onto the whole stick, so on the box it is `/dev/sda`; since
  test 4 the initramfs looks only at `/dev/sda`, then `/dev/sda1`, for
  30 s, and never at the SD card);
* Debian 13 "trixie" armhf, **first stage only** (`debootstrap --foreign`
  under `fakeroot`): the base system is unpacked, the other 176 packages
  (systemd, openssh-server, samba, iproute2, …) wait as `.deb` files;
* on the **first boot** the box itself finishes the installation natively
  (`debootstrap --second-stage`, then `/usr/local/sbin/rk3188-firstboot`).
  That takes **20–60 minutes** at the RK3188's boot clock. Do not power off.
  Test 4: the init runs the second stage when `/sbin/init` is missing, logs
  to `/root/second-stage.log` on the stick, and after a failure leaves
  `/root/second-stage.FAILED` and does not retry until that file is removed.
  Kernels before test 4 cannot run it at all (Debian's armhf glibc needs
  `CONFIG_COMPAT_32BIT_TIME`; test 3 aborted in `dpkg-deb`).
* hostname `rk3188-box`; `usb0` 192.168.7.2/24 and `eth0` DHCP via
  systemd-networkd; sshd key-only (root password login disabled, root
  password locked); **no password anywhere**; serial consoles (`ttyS2` and the
  USB `ttyGS0`) log in as root automatically (physical access only); samba
  installed, **no share**, smbd/nmbd disabled.

Size and checksum: see `build/rootfs/ROOTFS-INFO.txt` (written by
`tools/build-rootfs.sh check`) and the experiment record.

## 0. Optional: put your ssh public key into the image first

This laptop had **no `~/.ssh/*.pub`** on 2026-12-01, so the image has no
authorized key: ssh to the box is impossible until you add one (the serial
or USB-ACM console still works). Either create a key and add it to the image
before writing the stick (no root needed):

```bash
ssh-keygen -t ed25519
```

```bash
tools/rootfs-add-key.sh ~/.ssh/id_ed25519.pub
```

```bash
tools/build-rootfs.sh check
```

or add it later on the box (USB-ACM or serial console, logged in as root):
`mkdir -p /root/.ssh && echo 'ssh-ed25519 AAAA… you@laptop' >> /root/.ssh/authorized_keys && chmod 700 /root/.ssh && chmod 600 /root/.ssh/authorized_keys`.

## 1. Find the stick on the laptop

Plug the 32 GB SanDisk into the **laptop**, then:

```bash
lsblk -o NAME,SIZE,TYPE,TRAN,RM,MODEL,VENDOR,PTTYPE,FSTYPE,LABEL,MOUNTPOINTS
```

Find the line with `TRAN usb`, `MODEL` SanDisk…, `SIZE` ~28.6–29.9G. Its
name is `sdX` (for example `sdb`). **The laptop's own disk is `nvme0n1`;
never use that.** If the desktop mounted a partition of the stick, unmount
it (no sudo):

```bash
udisksctl unmount -b /dev/sdX1
```

## 2. Guard (read-only, no root)

```bash
tools/pendrive-guard.sh /dev/sdX
```

It refuses (and writes nothing) unless `/dev/sdX` is a whole disk, on USB,
28–34 GB, not holding `/`, `/home` or `/boot` of this laptop, with nothing
mounted on it, and larger than the image. When it passes it prints the
exact `dd` line below with your device filled in. If it says the stick has a
GPT, it also prints a `sudo wipefs -a /dev/sdX` line to run first (otherwise
a stale backup GPT stays at the end of the stick).

## 3. Write (the only sudo step)

```bash
sudo dd if=build/rootfs/rootfs.img of=/dev/sdX bs=4M conv=fsync status=progress && sync
```

This writes 8 GiB (about 5–15 minutes on USB 2/3). Everything else on the
stick is destroyed. Optional read-back check (also sudo, reads only):

```bash
sudo cmp -n 8589934592 build/rootfs/rootfs.img /dev/sdX && echo IDENTICAL
```

Then remove it safely:

```bash
udisksctl power-off -b /dev/sdX
```

## 4. On the box

1. Plug the stick into the box's **USB-A** port, keep the micro-USB cable to
   the laptop (gadget network + console) and the serial adapter on CN1.
2. Boot the test-2 plan-B image (`docs/first-boot-checklist.md`).
3. First boot: the console shows `[init] FIRST BOOT of this Debian image`,
   then debootstrap's `I: Unpacking …` / `I: Configuring …` lines, then
   `[firstboot] …` lines ending in `[firstboot] done`, then systemd starts.
   Later boots go straight to systemd (about a minute).
4. Log in: on the serial console you are root automatically. Over the cable:

```bash
ssh root@192.168.7.2
```

(laptop side first: give the new `enx…`/`usb0` interface 192.168.7.1/24, see
the checklist).

## 5. Grow the filesystem to the whole stick (on the box, as root)

The image is 8 GiB; the stick ~29.8 GiB. ext4 grows online, while mounted:

```bash
resize2fs /dev/sda
```

```bash
df -h /
```

`df` should then show about 29G. (If the initramfs found the root on `sda1`
because you used a partitioned stick instead, grow the partition first;
with this image there is no partition.)

## Undo

The stick only holds this image. To give it back to normal use, format it
on the laptop (for example with the desktop's disk utility). Nothing on the
box's internal eMMC is touched by any of this: our device tree keeps the
eMMC controller disabled.
