# Backing up your OWN box's eMMC, and restoring it

> **A backup belongs to the box it came from.** Restoring one box's image to a
> different box can brick that box, even another unit of the same model: the
> first sectors hold that board's DDR init and loader (IDB), the parameter
> block holds that firmware's partition layout, and the card carries that unit's
> MAC and Android data. Only ever restore a box from its own backup. This
> project publishes no images and no backups for exactly this reason.

## Take the backup (read only)

Two ways; both read the card twice and refuse a mismatch:

```bash
# A) stock box, loader mode on USB (2207:310b)
tools/safe/emmc-backup.py --via loader
# B) box running this project's first-test profile (eMMC guard on), over ssh
tools/safe/emmc-backup.py --via ssh root@192.168.7.2
```

| | `--via loader` | `--via ssh` |
|---|---|---|
| needs | loader mode, `rkflashtool` | the first-test kernel booted from a USB stick, ssh |
| covers | rkflashtool offset 0 to the end = eMMC sector `0x2000` onward: parameter block + every partition | the **whole** card from sector 0, including the IDB / loader area |
| refuses if | no 2207:310b device, parameter block CRC bad, the two reads differ | the guard is not fully on (`kiui_force_ro` Y and `kiui_rw_part` empty, or the whole disk read-only), the two reads differ |
| speed (this box) | ≈ 10 MiB/s: 12 min per read, 25 min for both | ≈ 7 MiB/s over the USB network, ≈ 11 MiB/s on the box: ≈ 17 + 11 min |

Output: `backups/emmc-<date>-<via>/` (git-ignored) with the image,
`backup-info.json` (both hashes, `verified`), `SHA256SUMS` and, for the loader
way, `parameter.txt`. A failed backup is renamed `*.MISMATCH` and has
`"verified": false`; `tools/safe/flash-boot.py` refuses it.

Keep a second copy off the computer.

The way `--via ssh` reads is how this project took its own full backup on
2026-12-03 (two reads, same sha256): `experiments/2026-12-03_2230_emmc-full-backup.md`.
Both ways ran on the box on 2026-12-03 (`toolkit-real-runs.md`). To compare two
backups of the same box range by range: `tools/safe/compare-backups.py OLD NEW`
(a backup folder, or `IMAGE@FIRST_EMMC_SECTOR` for a plain image).

## Restore

**None of these restores has been run on the box.** Steps, in order of risk:

1. **The boot partition** (what `flash-boot.py` changes). `flash-boot.py`
   prints both commands before it writes:
   ```bash
   rkflashtool w 0x8000 0x8000 < backups/<…>/boot-before-<time>.img      # what was there just before
   dd if=backups/<…>/<image> bs=512 skip=<N> count=$((0x8000)) status=none | rkflashtool w 0x8000 0x8000
   rkflashtool b
   ```
   (`<N>` = 0x8000 for a loader-way backup, 0xa000 for an ssh-way one.)
2. **Any other partition**, same pattern with its offset and size from
   `rkflashtool r 0 0x20` / `tools/safe/doctor.py`: rkflashtool offset = eMMC
   sector − 0x2000. **Never write sectors below 0x2000 with rkflashtool.**
3. **The whole card** from Linux on the box needs a kernel without the
   eMMC guard (`kiui_force_ro=0`), which this project does not build. Write
   range by range and read each one back ("Restoring one range" below).

If the box does not reach loader mode any more, see README.md, "Recovery".

## This project's own backup (2026-12-03): sector map and one-range restore

**Nothing here has been run as a restore.** The backup was read only, with the
kernel's eMMC read-only guard on (`mmcblk.kiui_force_ro=Y`, test 15). The hashes
and offsets are this project's box; yours will differ.

| | |
|---|---|
| file | `backups/emmc-2026-12-03/emmc-full-15140864s.img` (git-ignored, laptop only) |
| size | 15,140,864 sectors × 512 B = 7,752,122,368 B |
| sha256 | `b1f20ad0ebe3289ca2d156d7c9aafdad69eabc463f33a3a9789319630dddebd8` (two independent reads matched); cuts in `backups/emmc-2026-12-03/SHA256SUMS` |
| per-range cuts | same folder, `*.img` per range below, each listed in `SHA256SUMS` |

### Sector map (absolute eMMC sectors, 512 B; mtdparts offsets + 0x2000)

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

### Restoring one range (NOT done; needs a write-enabled kernel)

This project's kernels refuse writes to the eMMC (all of it up to test 15; all but
`emmcroot` from test 16; `kiui_force_ro` is fixed at boot). A restore from Linux to any
other range therefore needs a kernel built with `kiui_force_ro` default 0. Ranges inside
the loader's partition table can also be written with `rkflashtool w <mtd offset> <sectors>` in
loader mode, where **mtd offset = eMMC sector − 0x2000** (e.g. boot: `rkflashtool w 0x8000 0x8000`).
Never write the loader area (sectors 0–0x3fff) this way.

1. Hash the range in the backup and keep the value: the `dd … | sha256sum` above.
2. Read the same range from the card first and keep it (`build/pre-restore-<name>.img`).
3. Write exactly that range, e.g. from the box with a write-enabled kernel:
   `dd if=<range>.img of=/dev/mmcblk1 bs=512 seek=$((FIRST)) count=$((COUNT)) conv=fsync oflag=direct`
   (with `<range>.img` copied to the box), or with `rkflashtool w` for loader partitions.
4. Read the range back and compare with step 1: they must match exactly.
