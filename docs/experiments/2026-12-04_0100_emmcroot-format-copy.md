# Experiment: first eMMC write: format `emmcroot` and copy the live root onto it

**Result: done and verified.** `mmcblk1p10` (`emmcroot`) now holds an ext4 copy of the pen drive's
Debian root. The whole tree matches except the intended fstab change and two volatile files. Every
other eMMC range is unchanged from the backup. Boot path, initramfs, kernel: unchanged. The pen drive
is still the live root and was only read.

| | |
|---|---|
| Date | 2026-12-03, ≈ 21:00–21:15 box time |
| Box | test 16 (`a1bc6498…0d99`), root `/dev/sda` (`LABEL=rootfs`) throughout |
| Revert point | kernel `b0d0b5a`; eMMC backup `backups/emmc-2026-12-03` (`b1f20ad0…debd8`, re-hashed OK right before) |
| Approvals | `mkfs` ran after the user approved it in the command guard (`dcg allow-once`, single use) |

## 1. Re-checks before writing

`/sys/class/block/mmcblk1p10`: `PARTNAME=emmcroot`, start 5783552, size 9357312, `ro` 0, not mounted;
it held the vendor vfat `ROCKCHIPS` (= `backups/emmc-2026-12-03/user-0x584000.img`). Root `/dev/sda`.
Backup re-hashed on the laptop: `b1f20ad0…debd8`. The format command repeated the partition checks
itself (`set -e`) before `mkfs`.

## 2. Format

```
mkfs.ext4 -F -L emmcroot -m 2 -e remount-ro \
  -E stride=128,stripe_width=1024,lazy_itable_init=0,lazy_journal_init=0,nodiscard /dev/mmcblk1p10
```

13 s. UUID `b7edd070-c5ad-4bb1-bfbf-ed014e70d70c`, 1,169,664 × 4 KiB blocks, 292,608 inodes, journal
16,384 blocks (64 MiB), features = e2fsprogs 1.47.2 defaults (`has_journal metadata_csum orphan_file
64bit flex_bg extent …`), default mount options `user_xattr acl`, errors → remount read-only.

| choice | why |
|---|---|
| journal kept, default size | crash safety; the churn is cut instead by `commit=60` in the copy's fstab (+ `noatime`, as before) |
| `stride=128,stripe_width=1024` | erase unit 512 KiB, preferred erase 4 MiB (sysfs `erase_size`, `preferred_erase_size`); the partition starts 4 MiB-aligned (2824 MiB) |
| `lazy_itable_init=0,lazy_journal_init=0` | inode tables and journal written once now, no `ext4lazyinit` zeroing over later boots (the guarded eMMC has no write-zeroes, so that thread would write plain zeros anyway) |
| `nodiscard` | the eMMC queue does not advertise discard (patch 0023) |
| `-m 2` | 2 % (≈ 91 MiB) reserved instead of 5 % |
| `-e remount-ro` | as the pen drive |
| `-F` | skip mke2fs's "contains a vfat file system, proceed?" question (old content backed up) |

## 3. Copy

`rsync` is **not installed** on the box, and installing it would have changed the pen drive. Used GNU
`cp -ax /. /mnt/emmcroot/` on the box instead (no data through the laptop):
`-a` = recursive + `--preserve=all` (mode, ownership with numeric ids, timestamps, hard links, xattrs,
ACLs); `-x` = one filesystem, so `/proc /sys /dev /run /tmp` (separate mounts) and the mount point
`/mnt/emmcroot` were created as empty directories and not descended. Mounted `rw,noatime`.
**72 s including `sync`** for 623 MiB (≈ 8.7 MiB/s, pen drive → eMMC). Space: 623 MiB used,
3.6 GiB free (of 4.4 GiB).

## 4. The copy's fstab

```
-LABEL=rootfs  /     ext4   defaults,noatime,errors=remount-ro  0  1
+LABEL=emmcroot  /     ext4   defaults,noatime,commit=60,errors=remount-ro  0  1
```

plus one comment line. The copy's original is kept as `/etc/fstab.pendrive-orig`. The pen drive's own
fstab is untouched. Labels afterwards: `LABEL=rootfs` → only `/dev/sda`; `LABEL=emmcroot` → only
`/dev/mmcblk1p10`.

## 5. Verification

* `e2fsck -f -n /dev/mmcblk1p10` (unmounted): all 5 passes clean, `14401/292608 files, 198564/1169664 blocks`, exit 0.
* Mounted read-only; `tools/box-tree-compare.py / /mnt/emmcroot` (run from `/run`, a tmpfs) compared
  every entry: type, mode, uid, gid, size, mtime (ns), link count, symlink target, device numbers, all
  xattrs (incl. POSIX ACLs) and the **sha256 of every regular file** (11,458 files, 646,821,895 bytes),
  plus hard-link groups. 113 s. Output: `data/2026-12-03-emmcroot-copy/emmcroot-compare.txt`.
  * entries 14,391 vs 14,392; 13 entries carry xattrs (`system.posix_acl_access`,
    `system.posix_acl_default`, `user.crtime_usec`, `user.random-seed-creditable`), all identical;
    hard-link groups identical (2).
  * only on the eMMC: `etc/fstab.pendrive-orig` (intended);
  * differing (7), all expected: `etc/fstab` (the change), `etc` (mtime, from the edit),
    `mnt/emmcroot`, `run`, `sys` (mount-point mtimes: on the live side the walk sees the mounted
    filesystem's root), `var/lib/systemd/timesync/clock` and the live `system.journal` (written
    during the copy). Nothing else.
  * The walk used `/` directly (it stays on one device) instead of a read-only bind mount of `/`,
    which the command guard blocks.

## 6. Protected eMMC areas after the copy (`build/` re-read on the box, `iflag=direct`)

| range | sha256 now | backup (`backups/emmc-2026-12-03`) | |
|---|---|---|---|
| loader area 0–0x3fff | `32148783…c25d` | `loader-area-0x0.img` `32148783…c25d` | same |
| sector 0 | `076a27c7…6560` (512 zero bytes) | zero | same |
| p1 misc | `bb9f8df6…` | `bb9f8df6…` | same |
| p2 kernel | `b170663e…` | `b170663e…` (test-1 image) | same |
| p3 boot | `a1bc6498…0d99` | `cc11811d…` at backup time | = test 16, flashed after the backup (expected) |
| p4 recovery | `d628315c…` | `d628315c…` | same |
| p5 backup | `1496cd6e…` | `1496cd6e…` | same |
| p6 cache | `84025595…f983` | `cache-0x42000.img` | same |
| p7 userdata | `ccaef238…f8a6` | `userdata-0x82000.img` | same |
| p8 kpanic | `bb9f8df6…` | `bb9f8df6…` | same |
| p9 system | `1c3764e5…582a` | `1c3764e5…582a` | same |

## 7. Kernel log

From the `kiui-copy: start` marker on: only ext4 mount/unmount lines for `mmcblk1p10`; **no mmc
errors, no I/O errors, no `kiui_force_ro` refusals**. `emmcroot` is left unmounted.

## Next step (not built)

Initramfs (`initramfs/init`), root selection:
1. if the pen drive (`/dev/sda`, `/dev/sda1`) has a file `/rk3188-boot-from-pen` → boot the pen drive
   (`LABEL=rootfs`) as today: the override without a flash;
2. else `PARTNAME=emmcroot` / `LABEL=emmcroot` on `/dev/mmcblk1p10`: `e2fsck -p` (not mounted), must
   have `/sbin/init`, then `switch_root`;
3. else (eMMC missing, fsck failure, no init) → the pen drive as today, with a log line saying why.

The kernel (test 16) stays; only the initramfs changes, so that build is "test 17".
Full rollback = flash test 16 (`a1bc6498…0d99`).
