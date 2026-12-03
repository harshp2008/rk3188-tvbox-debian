# Experiment: test 17 on the box: Debian boots from the eMMC; override and reboots work

**Result: PASS.** The box boots its root from the eMMC partition `emmcroot` (`/dev/mmcblk1p10`). Plain
reboot and `reboot loader` work from the eMMC root. The pen-drive override file switches the next boot to
the pen drive, and removing it switches back. No mmc errors; the protected eMMC areas are unchanged.

| | |
|---|---|
| Date | 2026-12-03, ≈ 21:00–21:30 box time (the box clock jumped to 03:47 at one point; NTP) |
| Flash | read-back before `a1bc6498…0d99` (test 16, OK); wrote `out/test17/plan-b/boot-planB-uart2.img`; read-back after `ef738bd4627f255ac138f56c516b5aab5b060fd33c2152c9428418d0fa24e3f1` (OK). Loader mode took 117 s this time (systemd stop jobs before the reset) |
| Serial | `data/serial-test20-test17kernel-uart2.log` (test-19 recorder stopped first) |
| Box now | test 17, root `/dev/mmcblk1p10`, no override file, pen drive plugged in and not mounted |
| Revert point | kernel `b0d0b5a`; rollback test 16 `a1bc6498…0d99`, or the override file (no flash) |

## First boot (from `rkflashtool b`)

```
[init] looking for the pen drive (LABEL=rootfs on: /dev/sda /dev/sda1, up to 30 s)
[init] root: pen drive /dev/sda present, no /rk3188-boot-from-pen on it
[init] root: eMMC root /dev/mmcblk1p10 (partition emmcroot, label emmcroot) found: trying it first
[init] root order: emmc pen
[init] fsck: e2fsck -p /dev/mmcblk1p10 (not mounted yet) ...
[init] fsck: exit 0 (clean) in 0 s
[init] root: emmc /dev/mmcblk1p10: checked and mounted read-only on /newroot
[init] switching to /dev/mmcblk1p10:/sbin/init (../lib/systemd/systemd)
```

In Debian (ssh after ~47 s):

| check | value |
|---|---|
| `findmnt /` | `/dev/mmcblk1p10 ext4 rw,noatime,commit=60,stripe=1024` |
| `/run/rk3188/root-choice` | `root=emmc dev=/dev/mmcblk1p10` (log: the three decision lines above) |
| `systemctl is-system-running` / failed units | `running` / 0 |
| pen drive | not mounted; dmesg shows only the override look: `EXT4-fs (sda): mounted … ro without journal`, then unmounted (no journal replay, nothing written) |
| `systemd-fsck-root` | skipped (`ConditionResult=no`, the initramfs drop-in) |
| `systemd-remount-fs` | success; `EXT4-fs (mmcblk1p10): re-mounted … r/w` |
| space | 4.4 GiB, 631 MiB used, 3.6 GiB free |
| dmesg | partitions p1–p10 as in test 16; no mmc errors, no I/O errors, no `kiui_force_ro … refused` |
| `systemd-analyze` | 15.8 s kernel (incl. the 30 s-capped pen wait, here short) + 10.1 s userspace = 25.9 s |

## Reboots from the eMMC root

| test | result |
|---|---|
| plain `systemctl reboot` | back by itself in ~67 s, **1** ROM frame; `M0g` clocks on, M2 `CD 0` (as in tests 14–16); next boot again `root=emmc`, `fsck: exit 0 (clean)` |
| `systemctl reboot --reboot-argument=loader` | `g_BootRockusb=TRUE`, `UsbConnected`, 2207:310b after ~30 s; `rkflashtool b` → test 17 on `/dev/mmcblk1p10` |

Every eMMC fsck in this session was `exit 0 (clean)`: the shutdowns leave the eMMC root clean.

## Override test

1. From the eMMC system: `mount /dev/sda /mnt/pen; touch /mnt/pen/rk3188-boot-from-pen; umount /mnt/pen`.
2. `systemctl reboot` →
   `[init] root: override /rk3188-boot-from-pen found on the pen drive /dev/sda: booting the pen drive`,
   `root order: pen`, `fsck: exit 0`, switch to `/dev/sda`. In Debian: `/dev/sda rw,noatime,errors=remount-ro`,
   `root=pen dev=/dev/sda`, **`mmcblk1p10` not mounted** (0 lines in `/proc/mounts`).
3. `rm /rk3188-boot-from-pen` (on the pen root), `systemctl reboot` → `no /rk3188-boot-from-pen on it`,
   order `emmc pen`, `fsck: exit 0`, back on `/dev/mmcblk1p10` (`root=emmc`).

So the fallback switch works without a flash, in both directions.

## Protected areas after these boots

loader area `32148783…`, misc `bb9f8df6…`, backup `1496cd6e…`, system `1c3764e5…`: unchanged from the backup;
boot `ef738bd4…` = test 17 (flashed). dmesg: 0 refusals, 0 I/O errors.

## Not tested on the box

The automatic fallback branches (eMMC fsck errors left, mount failure, no `/sbin/init`, no eMMC). Testing them
would mean damaging `emmcroot` or removing the eMMC; they are covered by `tests/test_test17.py` (stub devices)
and the QEMU `fsckstop` scenario.

## Notes

* The two roots are now separate systems: changes made on the eMMC root (packages, config) are not on the
  pen drive and vice versa. The pen drive is the rescue system as of 2026-12-03.
* With the pen drive removed, every boot would wait 30 s for it before using the eMMC (it carries the
  override). Shortening that is a later decision.
* The cosmetic empty disk name in the `kiui_force_ro` boot line (test 16) is still there.
