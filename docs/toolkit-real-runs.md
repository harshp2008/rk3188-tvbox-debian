# The safe-test toolkit on the real box (2026-12-03)

What `tools/safe/` did on this project's box (one KIUI-3188), with real output.
Record of the session: `experiments/2026-12-04_1200_toolkit-on-box.md`.

| tool | on the real box | result |
|---|---|---|
| `doctor.py` | loader mode, with the session's serial capture | **PASS** after one fix: board reported as matching |
| `emmc-backup.py --via loader` | whole card from sector 0x2000, read twice | **PASS** (2 runs) |
| `emmc-backup.py --via ssh` | first-test profile running, whole card from sector 0 | **PASS** |
| `compare-backups.py` | three backups against each other and the 2026-12-03 backup | **PASS** (results below) |
| `flash-boot.py` | refusal without a backup; test 20 over itself; first-test profile; test 20 back | **PASS** after one fix |
| first-test profile | flashed, booted from the USB stick, reboot, `reboot loader` | **PASS** |

## Bug found on real hardware: rkflashtool moves 16 KiB blocks

`rkflashtool r 0 8` returned **32** sectors (16 KiB), `r 0 0x21` returned 64: rkflashtool 5.2
rounds every read up to whole 32-sector blocks. The fake rkflashtool the tools were tested with
did not. Fixed in `rksafe.py`: reads are rounded up and trimmed; writes are refused unless
offset and count are whole, aligned blocks (what a partial block write does was not tested and
must not happen); the flasher always writes the whole boot partition (image + zeros), as the
manual procedure always did. `rkflashtool v` prints the chip version on stderr: now read there.
The fake now behaves like the real tool, and tests cover both.

## doctor (box in loader mode)

```
[usb] OK: Bus 003 Device 122: ID 2207:310b Fuzhou Rockchip Electronics Company RK3188 in Mask ROM mode
  $ rkflashtool v
[chip] chip version: 310B-2012.11.30-V100
  $ rkflashtool r 0x0 0x20
[parm] read from the box (rkflashtool offset 0), CRC OK
Partition layout on the box (rkflashtool offset = eMMC sector - 0x2000):
  misc       offset 0x2000 (eMMC sector 0x4000), size 0x2000 (4 MiB)
  …
  user       offset 0x582000 (eMMC sector 0x584000), size rest of card
Compared with boards/kaiboer-kiui-3188/parameter.txt:
  misc … user  MATCH (10 of 10);  MACHINE_MODEL KIUI-3188, MACHINE 3066, KERNEL_IMG, ATAG: MATCH
  -> boot partition at the flasher's range 0x8000+0x8000: yes
Loader banner fields: DDR init, DDR type, DDR size, DDR bus, eMMC found, Part offset,
  Loader version, Secure boot: MATCH; eMMC capacity: info (this loader does not print it)
RESULT: matches this project's box. Nothing was written.
```

`lsusb` names 2207:310b "Mask ROM mode" in loader mode too; the reads tell the two apart.

## Backups

| backup | box running | covers | time | sha256 (both reads) |
|---|---|---|---|---|
| loader way, before | test 20 (loader mode) | sector 0x2000 on | 2 × 12 min (≈ 10 MiB/s) | `0eccd4e0…c840` |
| ssh way | first-test profile | whole card | 17 min over USB network + 11 min on the box | `a377d8c6…03d3` |
| loader way, after | first-test (loader mode) | sector 0x2000 on | 2 × 12 min | `572c60a2…a751` |

Range by range against the 2026-12-03 backup `b1f20ad0…debd8` (ssh-way backup, whole card):

```
range           eMMC sector  sectors      result
loader area     0x0          0x2000       MATCH
parameter area  0x2000       0x2000       MATCH
misc            0x4000       0x2000       MATCH
kernel          0x6000       0x4000       MATCH
boot            0xa000       0x8000       DIFFERS   (test 15 then, first-test profile now)
recovery        0x12000      0x10000      MATCH
backup          0x22000      0x20000      MATCH
cache           0x42000      0x40000      MATCH
userdata        0x82000      0x400000     MATCH
kpanic          0x482000     0x2000       MATCH
system          0x484000     0x100000     MATCH
user            0x584000     0x8ec800     DIFFERS   (now emmcroot, the Debian root)
```

The loader-way backup taken **before** (test 20) differs from the ssh one in `boot` (test 20 →
first-test) and `user`: test 20 had booted from `emmcroot` in between (step 3), and a running
Debian writes its root. The proof that the first-test profile writes nothing is the next pair:
the ssh backup taken while it ran, and the loader-way backup taken after it had also done a
plain `reboot` and a `reboot loader`, are **identical in all 11 ranges they share**, `boot`
(`38b77ab0…`) and `user` (`5cd9d885…`) included. After flashing test 20 back and booting it,
Linux read the loader area `32148783…`, misc `bb9f8df6…`, boot `6bba3d04…`, backup
`1496cd6e…`, system `1c3764e5…`: the same values as in every test since test 15.

## flash-boot

Without a verified backup (an empty folder, and the 2026-12-03 backup that has no
`backup-info.json`): `REFUSED: …: no backup-info.json (make one with tools/safe/emmc-backup.py)`,
exit 2, before touching USB.

Test 20 over itself (`--write-anyway`; without it the tool stops at "already holds exactly this image"):

```
[backup] OK: two matching reads, sha256 0eccd4e0…c840, covers boot
[image] OK: out/test20/plan-b/boot-planB-uart2.img, 16777216 bytes, sha256 6bba3d04…6cc6; written as the whole partition
  $ rkflashtool r 0x0 0x20
[box] OK: loader answers; boot = rkflashtool 0x8000+0x8000 (eMMC sector 0xa000)
  $ rkflashtool r 0x8000 0x8000
[box] current boot partition saved: backups/…/boot-before-….img (sha256 6bba3d04…6cc6)
ROLLBACK (keep this; works while the box can reach loader mode):
  to what is there now:      rkflashtool w 0x8000 0x8000 < backups/…/boot-before-….img
  to the boot from the backup: dd if=backups/…/emmc-from-0x2000-…img bs=512 skip=32768 count=32768 status=none | rkflashtool w 0x8000 0x8000
  then: rkflashtool b
Type WRITE to write 32768 sectors at 0x8000:
  $ rkflashtool w 0x8000 0x8000 < (16777216 bytes)
  $ rkflashtool r 0x8000 0x8000
[write] OK: read-back sha256 6bba3d04…6cc6 matches
```

Then `rkflashtool b`: test 20 booted from the eMMC root as before.

## Not validated on real hardware

* `doctor.py` against a box that does NOT match (only the fake device);
* `flash-boot.py`'s read-back-mismatch path (never happened);
* restoring anything (`docs/backup-and-restore.md`);
* the first-test profile's write refusal by an actual write attempt: the laptop's command guard
  blocks any `dd` to a device; the evidence is the read-only flags, the guard parameters and the
  unchanged backups;
* the SD card slot; RAM boot over USB (`usb-ram-boot.md`).
