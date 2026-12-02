# Experiment: full read-only backup of the eMMC to the laptop

**Result: done, verified.** All 15,140,864 sectors (7,752,122,368 B) imaged over ssh; a second,
independent read hashed on the box gives the same sha256. Nothing was written to the eMMC
(test 15, `mmcblk.kiui_force_ro=Y`, `/sys/block/mmcblk1/ro` = 1 throughout).

| | |
|---|---|
| Date | 2026-12-03 |
| Box | test 15 (`cc11811d…85cb`), root on the pen drive; no flash |
| Laptop free space before | 229 GiB |
| Image | `backups/emmc-2026-12-03/emmc-full-15140864s.img` (git-ignored: `backups/` in `.gitignore`) |
| sha256 | **`b1f20ad0ebe3289ca2d156d7c9aafdad69eabc463f33a3a9789319630dddebd8`** |
| Revert point | kernel `b0d0b5a` |

## Reads

| read | how | time | sha256 |
|---|---|---|---|
| 1 | `dd if=/dev/mmcblk1 bs=1M iflag=direct` on the box → ssh → file on the laptop; hashed on the laptop | 922 s (≈ 8.0 MiB/s, ssh-bound) | `b1f20ad0…debd8` |
| 2 | same `dd` again on the box after `drop_caches`, piped to `sha256sum` on the box | 658 s (≈ 11.2 MiB/s) | `b1f20ad0…debd8` |

**Match.** `dd` exit 0, ssh exit 0. No mmc errors, timeouts or I/O errors in dmesg after either read.
No slow region was noticed; per-sector timing was not measured.

## Cross-check against the existing copies (ranges cut from the image)

| range (eMMC sectors) | compared with | result |
|---|---|---|
| misc 0x4000 +0x2000 | `_bk/misc.img` `bb9f8df6…` | MATCH |
| kernel 0x6000 +0x4000 | `_bk/kernel.img` `b9ec1e5b…` | **DIFF, expected:** the image has `b170663e…`, the test-1 `kernel-uart2.img` written there on 2026-12-01 (`experiments/2026-12-01_1207_boot-hash-fix.md`; the loader ignores `kernel`) |
| boot 0xa000 +0x8000 | test-15 image `cc11811d…85cb` | MATCH |
| recovery 0x12000 +0x10000 | `_bk/recovery.img` `d628315c…` | MATCH |
| backup 0x22000 +0x20000 | `_bk/backup.img` `1496cd6e…` | MATCH |
| kpanic 0x482000 +0x2000 | `_bk/kpanic.img` `bb9f8df6…` | MATCH |
| system 0x484000 +0x100000 | `_bk/system.img` `1c3764e5…` | MATCH |

## Cuts of the ranges that had no backup (same folder, `SHA256SUMS`)

| file | first sector | sectors | sha256 |
|---|---|---|---|
| `loader-area-0x0.img` | 0x0 | 0x4000 | `32148783…c25d` (same as the test-15 on-box dump) |
| `cache-0x42000.img` | 0x42000 | 0x40000 | `84025595…f983` |
| `userdata-0x82000.img` | 0x82000 | 0x400000 | `ccaef238…f8a6` |
| `user-0x584000.img` | 0x584000 | 0x8ec800 | `c07080d0…527c` |

Full sector map and how to put one range back (not run): `docs/emmc-backup-and-restore.md`.

## Notes

* The backup lives only on the laptop's disk (`backups/`); a second copy elsewhere would protect
  against a laptop failure.
* The `kernel` partition is not the vendor's any more; its vendor copy is `_bk/kernel.img`.
