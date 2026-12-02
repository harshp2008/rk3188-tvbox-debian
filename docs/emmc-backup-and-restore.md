# eMMC full backup (2026-12-03) and how to restore one range

**Nothing here has been run as a restore.** The backup was read only, with the kernel's eMMC
read-only guard on (`mmcblk.kiui_force_ro=Y`, test 15).

## The backup

| | |
|---|---|
| file | `backups/emmc-2026-12-03/emmc-full-15140864s.img` (git-ignored, laptop only) |
| size | 15,140,864 sectors × 512 B = 7,752,122,368 B |
| sha256 | `b1f20ad0ebe3289ca2d156d7c9aafdad69eabc463f33a3a9789319630dddebd8` (two independent reads matched); cuts in `backups/emmc-2026-12-03/SHA256SUMS` |
| per-range cuts | same folder, `*.img` per range below, each listed in `SHA256SUMS` |

## Sector map (absolute eMMC sectors, 512 B; mtdparts offsets + 0x2000)

| range | first sector | sectors | bytes | cut file |
|---|---|---|---|---|
| loader area (IDB at 0x40, `PARM` at 0x2000) | 0x0 | 0x4000 | 8 MiB | `loader-area-0x0.img` |
| misc | 0x4000 | 0x2000 | 4 MiB | (= `_bk/misc.img`) |
| kernel | 0x6000 | 0x4000 | 8 MiB | (test-1 image `b170663e…`; vendor copy `_bk/kernel.img`) |
| boot | 0xa000 | 0x8000 | 16 MiB | (= test-15 image at backup time) |
| recovery | 0x12000 | 0x10000 | 32 MiB | (= `_bk/recovery.img`) |
| backup | 0x22000 | 0x20000 | 64 MiB | (= `_bk/backup.img`) |
| cache | 0x42000 | 0x40000 | 128 MiB | `cache-0x42000.img` |
| userdata | 0x82000 | 0x400000 | 2 GiB | `userdata-0x82000.img` |
| kpanic | 0x482000 | 0x2000 | 4 MiB | (= `_bk/kpanic.img`) |
| system | 0x484000 | 0x100000 | 512 MiB | (= `_bk/system.img`) |
| user | 0x584000 | 0x8ec800 | 4.46 GiB | `user-0x584000.img` |

Cut any range out of the full image on the laptop (read-only on the image):

```bash
dd if=backups/emmc-2026-12-03/emmc-full-15140864s.img bs=512 skip=$((0x82000)) count=$((0x400000)) status=none | sha256sum
```

## Restoring one range (NOT done; needs a write-enabled kernel)

Test 14/15 kernels refuse every write to the eMMC (`kiui_force_ro` is fixed at boot). A
restore from Linux therefore needs a kernel built with `kiui_force_ro` default 0. Ranges inside
the loader's partition table can also be written with `rkflashtool w <mtd offset> <sectors>` in
loader mode, where **mtd offset = eMMC sector − 0x2000** (e.g. boot: `rkflashtool w 0x8000 0x8000`).
Never write the loader area (sectors 0–0x3fff) this way.

1. Hash the range in the backup and keep the value: the `dd … | sha256sum` above.
2. Read the same range from the card first and keep it (`build/pre-restore-<name>.img`).
3. Write exactly that range, e.g. from the box with a write-enabled kernel:
   `dd if=<range>.img of=/dev/mmcblk1 bs=512 seek=$((FIRST)) count=$((COUNT)) conv=fsync oflag=direct`
   (with `<range>.img` copied to the box), or with `rkflashtool w` for loader partitions.
4. Read the range back and compare with step 1: they must match exactly.
