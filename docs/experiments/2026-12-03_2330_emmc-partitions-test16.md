# Experiment: test 16 (eMMC migration test 3): cmdline partitions, only `emmcroot` writable (laptop only)

**Result: built, NOT flashed; nothing written to the eMMC.** The eMMC gets the vendor loader's
partition table as `blkdevparts=` on the forced kernel command line (no table on the card). Every
partition is `ro` except `emmcroot` (= the loader's `user` region). Patch 0023 reworks the
read-only guard so that only bios issued on that partition can write.

| | |
|---|---|
| Date | 2026-12-03, ≈ 23:30 IST |
| Box | not touched (runs test 15) |
| Image | `out/test16/plan-b/boot-planB-uart2.img`, sha256 `a1bc6498483b6cacf4e51e11894ab99694a35199846d987557af1bba487b0d99`, Rockchip id `370ef1d142b57174d15b461113af6fa73b3abdda` |
| Rollback | test 15 `cc11811d…85cb` (then test 14 `41a1e236…613f`, test 13 `146880a5…9bf3`) |
| Revert point | kernel `b0d0b5a`; eMMC backup `backups/emmc-2026-12-03` (`b1f20ad0…debd8`) |

## Layout (generated from `data/cmdline.txt`, offsets + 0x2000 sectors; checked by `tests/test_test16.py`)

```
blkdevparts=mmcblk1:4M@8M(misc)ro,8M@12M(kernel)ro,16M@20M(boot)ro,32M@36M(recovery)ro,
  64M@68M(backup)ro,128M@132M(cache)ro,2048M@260M(userdata)ro,4M@2308M(kpanic)ro,
  512M@2312M(system)ro,-@2824M(emmcroot)
```

| dev | name | first sector | sectors | size | ro |
|---|---|---|---|---|---|
| mmcblk1p1 | misc | 0x4000 (16384) | 8192 | 4 MiB | 1 |
| mmcblk1p2 | kernel | 0x6000 (24576) | 16384 | 8 MiB | 1 |
| mmcblk1p3 | boot | 0xa000 (40960) | 32768 | 16 MiB | 1 |
| mmcblk1p4 | recovery | 0x12000 (73728) | 65536 | 32 MiB | 1 |
| mmcblk1p5 | backup | 0x22000 (139264) | 131072 | 64 MiB | 1 |
| mmcblk1p6 | cache | 0x42000 (270336) | 262144 | 128 MiB | 1 |
| mmcblk1p7 | userdata | 0x82000 (532480) | 4194304 | 2 GiB | 1 |
| mmcblk1p8 | kpanic | 0x482000 (4726784) | 8192 | 4 MiB | 1 |
| mmcblk1p9 | system | 0x484000 (4734976) | 1048576 | 512 MiB | 1 |
| mmcblk1p10 | **emmcroot** | 0x584000 (5783552) | 9357312 | 4.46 GiB | **0** |

Sectors 0–0x3fff (ROM ID block at 0x40, `PARM` at 0x2000) are **not a partition**: reachable only
through the whole disk, which the mmc layer refuses to write. The name `emmcroot` is the partition
name (`PARTNAME=emmcroot` in the partition's uevent); the filesystem label comes with the format step.
`CONFIG_MMC_BLOCK_MINORS` 8 → 16 (15 partitions per card; 10 used). `CONFIG_CMDLINE_PARTITION=y`
(its parser runs before the msdos/efi ones). The SD card keeps its own table (`mmcblk0`).

## The guard (patch 0023 on top of 0020; 0020's ioctl/RPMB/boot-WP refusals unchanged)

Source facts that shaped it (6.18.66): a partition marked `ro` by `blkdevparts` gets the block
layer's read-only flag (`write()` → EPERM, in-kernel rw open/mount → EACCES); the whole-disk
read-only flag cannot be set without making every partition read-only (`bdev_read_only()` also
checks the disk); the block layer only *warns* on a write bio to a read-only device; and
`blk_rq_merge_ok()` does not compare `bi_bdev`, so one request can hold bios from different
partitions.

| layer | what is refused |
|---|---|
| `blkdevparts` `ro` on p1–p9 | `write()` → **EPERM**; rw mount → EACCES |
| mmc queue (`kiui_write_allowed`) | any WRITE unless **every** bio in the request was issued on the partition named `mmcblk.kiui_rw_part` (`emmcroot`), the partition starts at/after `mmcblk.kiui_rw_min_sector` (0x584000), and the whole request lies inside it. So a write through `/dev/mmcblk1` to the same sectors is refused, and so is a write on p1–p9 after `blockdev --setrw`. Result **EIO** plus `kiui_force_ro: request op 1 at sector N refused` |
| mmc queue | DISCARD, SECURE_ERASE, WRITE_ZEROES always; and the queue no longer advertises them (`discard_max_bytes` 0), so ext4/mkfs use plain writes |
| boot0/boot1 | still read-only at disk level (`md->read_only`) |
| raw `MMC_IOC_CMD`, RPMB, `power_ro_lock` | refused (0020) |

Both new parameters and `kiui_force_ro` are 0444 (fixed at boot). A partition added at run time
with BLKPG has no name, so it can never be the writable one.

## M2 `CD 0` on reboot (tests 14/15): reading of logs and source

| | tests 11–13 (Linux never touched the eMMC) | test 15 (Linux owns it) |
|---|---|---|
| M0 PWREN / CLKENA / CTYPE | 1 / 1 / 0x10000 (loader's 8-bit) | **0 / 0** / 0 |
| M0 STATUS | `0x00008906`: response index (bits 16:11) = **17** (the loader's last READ_SINGLE_BLOCK) | `0x00002906`: response index = **5** (CMD5 SLEEP_AWAKE) |
| M2 | `CD 1` after 1 ms | `CD 0` after 100 ms, CIU idle, start bit taken |

What happens before our handler: `kernel_restart()` → `device_shutdown()` → `mmc_blk_shutdown()`
(quiesces the queues, so in-flight I/O finishes first) → `mmc_shutdown()` → `_mmc_suspend()`:
no cache to flush on this card, no power-off notification (eMMC 4.41), so **CMD5 sleep**; then
`mmc_power_off()`: dw_mmc stops the card clock (CLKENA 0) and **clears PWREN**. Then our
restart-prepare runs M0–M5. M1 turns the card clock back on but leaves PWREN 0 until M5. The
controller takes the CMD0 but never raises command-done. The likely cause is that it does not run a command
for a slot whose PWREN is 0, or the sleeping card holds the line. This is NOT proven: the dw_mmc
databook is not at hand.

**Does it matter once the root is on the eMMC?** Not for data, and not for booting, as far as the evidence goes:
* All filesystem I/O is finished before this point: systemd remounts `/` read-only, then the kernel
  quiesces the mmc queues and puts the card to sleep before our handler runs. CMD0 is sent to
  a card that already has nothing pending.
* The card is then really reset by M4's RST_n pulse: EXT_CSD `RST_n_FUNCTION` = 1 (test 15), so
  RST_n is honoured permanently. That is why the ROM boots on its first attempt anyway (1 frame on
  all 4 reboots of tests 14/15).
* The remaining risk is that the reset path rests on RST_n alone. A cheap hardening for a later build is
  `PWREN = 1` in M1 before the CMD0 (one line in 0017's sequence); it should bring back `CD 1`.
  Not changed here, because test 16 keeps 0017/0021 exactly as they are.

## Checks on the laptop

* no compiler warnings (`build/logs/test16-build.log`);
* config = test 15 except `CONFIG_LOCALVERSION`, `CONFIG_CMDLINE` (+ `blkdevparts=…`),
  `CONFIG_MMC_BLOCK_MINORS` (16) and `CONFIG_CMDLINE_PARTITION` (y);
* all 23 patches apply to a pristine 6.18.66 (`build/pristine-patch-check-t16/`), byte-identical;
* DTBs byte-identical to test 15; `vmlinux` has `mmcblk.kiui_rw_part`, `mmcblk.kiui_rw_min_sector`
  and the `blkdevparts` command line;
* `python3 -m unittest discover -s tests`: 240 OK (5 skipped as before); new `tests/test_test16.py`
  (13), including the layout derived independently from the vendor `mtdparts`.

Not checked: anything on the box. The on-box checks are in `docs/archive/test7-plan.md`, "Test 16".
