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
   range by range and read each one back. More detail:
   `docs/emmc-backup-and-restore.md` (this project's own backup and sector map).

If the box does not reach loader mode any more, see README.md, "Recovery".
