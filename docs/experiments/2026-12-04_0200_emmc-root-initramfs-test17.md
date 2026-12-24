# Experiment: test 17 (eMMC migration test 4): initramfs boots the eMMC root, pen drive as fallback (laptop only)

**Result: built, NOT flashed.** Only the initramfs changes: `/init` now sources
`/etc/rk3188/root-choice.sh` (`initramfs/root-choice.sh`), which tries the eMMC partition `emmcroot`
first and falls back to the pen drive. The file `/rk3188-boot-from-pen` on the pen drive forces the
pen drive without a flash. The kernel source and config are those of test 16 (same 23 patches, same
`blkdevparts`, same read-only guard); only `CONFIG_LOCALVERSION` changes.

| | |
|---|---|
| Date | 2026-12-03, ≈ 22:00 IST |
| Box | not touched (runs test 16, root on the pen drive; `emmcroot` holds the verified copy) |
| Image | `out/test17/plan-b/boot-planB-uart2.img`, sha256 `ef738bd4627f255ac138f56c516b5aab5b060fd33c2152c9428418d0fa24e3f1`, Rockchip id `28e83714112ea5e71f6232baff7a39cbf27e6735` |
| Rollback | test 16 `a1bc6498…0d99` (initramfs that only knows the pen drive) |
| Revert point | kernel `b0d0b5a`; eMMC backup `backups/emmc-2026-12-03` (`b1f20ad0…debd8`) |

## Root choice (in this order)

1. **Wait for the pen drive** as before (`LABEL=rootfs` on `/dev/sda` or `/dev/sda1`, up to 30 s,
   ENTER still stops in the shell).
2. If found, **look for the override** `/rk3188-boot-from-pen` with `mount -t ext4 -o ro,noload`
   (read-only *and* no journal replay, so the pen drive is not written), then unmount. Present → order
   = `pen` only (the eMMC is not touched). A failed look → treated as "no override", logged.
3. Else **wait for the eMMC root** (up to 10 s): `/dev/mmcblk1p10` must exist, its sysfs `uevent` must
   say `PARTNAME=emmcroot` (the kernel's `blkdevparts` name), **and** `blkid` must report
   `LABEL="emmcroot"`. Both names, so neither a wrong partition nor a stray filesystem is booted.
   Order = `emmc pen` (or `emmc` without a pen drive, `pen` without an eMMC root).
4. **Per candidate** (`try_root`): clear the previous fsck marker; (pen only: the 32 KiB USB request
   cap); `e2fsck -p` while not mounted (`check_rootfs`, unchanged: exit 4–7 = not used);
   `mount -t ext4 -o ro`; `finish_image` (no-op for a finished image); `/sbin/init` must exist.
   Any failure → unmount if mounted, log, **next candidate**. The first that passes is switched to as
   before (`switch_to_debian`, unchanged).
5. Nothing usable → the rescue shell, with the pen-drive diagnosis as before plus eMMC hints.

Every decision is logged as `[init] root: …` on the console and kept in `/run/rk3188/root-choice.log`;
the result in `/run/rk3188/root-choice` (`root=emmc dev=/dev/mmcblk1p10` or `root=pen dev=/dev/sda`),
both visible from Debian. Writes: only e2fsck's own repairs on the chosen root, and systemd's later
rw remount from that root's fstab (`emmcroot`: `noatime,commit=60`). The kernel still refuses every
other eMMC write (patch 0023).

Costs: with no pen drive, booting waits the full 30 s for it (it carries the override). With the pen
drive present, the override look is one read-only mount and unmount.

## Changes

| file | change |
|---|---|
| `initramfs/root-choice.sh` (new) | the logic above; all device access through `rc_is_blk/rc_blkid/rc_mount/rc_umount` so it can be run on the laptop with stubs |
| `initramfs/init` | header; sources the file; old pen-only search loop removed (`CANDIDATES` and `why_not` kept for the diagnosis); final branch = `choose_root_order` → `mount_chosen_root` → `switch_to_debian` |
| `tools/make-initramfs.sh` | packs `/etc/rk3188/root-choice.sh`, `sh -n` checks it |
| `initramfs/os-release`, `kernel/rk3188-kiui.config` | test 17 names |
| `tools/qemu-smoke.py` | expected lines for test 17's messages; the stale `restart_mode = 1` check (default 0 since test 12) corrected |

## Checks on the laptop

* **Logic, real script, stub devices** (`tests/test_test17.py`): 13 scenarios, run under busybox `ash`
  and `dash` with identical output: eMMC first; override → pen only, eMMC untouched; eMMC fsck errors →
  pen, eMMC never mounted; eMMC mount fails → pen; eMMC without `/sbin/init` → unmounted, then pen;
  no pen → eMMC only; nothing → none; wrong partition name or wrong label → eMMC skipped; a second
  `LABEL=rootfs` on the eMMC is never taken as the pen; override look fails → treated as absent;
  pen on `sda1`; both fail → none. The override look is always `ro,noload`.
* **QEMU `virt`, real busybox + kernel + e2fsck** (`tools/qemu-smoke.sh`, final build):
  * `noroot`: 30 s pen wait, 10 s eMMC wait, `root order: none`, rescue shell, kernel checks: PASS
  * `fsckstop` (copy with the root inode cleared): pen found, `e2fsck -p` exit 4,
    `pen /dev/sda: e2fsck left errors, not used`, `no usable root (tried: pen)`, nothing mounted: PASS
  * `debian` on a copy of the QEMU Debian disk **with `/rk3188-boot-from-pen`** (added with debugfs):
    `override … found`, order `pen`, cap, `fsck: exit 0`, mounted read-only, switch, systemd up,
    no failed units, fsck-root skipped by the drop-in, root remounted rw, nftables, clean poweroff:
    PASS. That proves the real `ro,noload` override look on the real kernel and the full switch.
  * QEMU has no eMMC: the eMMC branch itself runs first on the box.
* Build: no compiler warnings; config = test 16 except `CONFIG_LOCALVERSION`; DTBs byte-identical to
  test 16; 23 patches (no kernel source change); `python3 -m unittest discover -s tests`: 259 OK
  (5 skipped as before). Five older tests that encoded "the initramfs never names an mmcblk device"
  now check the new rule: the only eMMC device named is `mmcblk1p10`, still no
  `dd`/`mkfs`/`wipefs`/partitioning, no rw mount in `root-choice.sh`, one rw remount in `/init`.

## On the box after flashing (not done)

See `docs/archive/test7-plan.md`, "Test 17". Short version: boot → `findmnt /` = `/dev/mmcblk1p10`,
`/run/rk3188/root-choice` = `root=emmc …`; plain reboot and `reboot loader` still work from the eMMC
root; then the override test (create `/rk3188-boot-from-pen` on the pen drive → next boot is the pen
drive; remove it → back to the eMMC); then one fallback test.
