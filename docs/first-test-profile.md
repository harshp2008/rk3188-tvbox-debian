# The first-test profile: the recommended FIRST build for a new box

**Use this for your first boot of this project on any box, even an identical
KIUI-3188.** It cannot write the eMMC, so the first boot cannot damage
Android, the loader area or anything else on the card. The only thing that
changes on the box is the `boot` partition, written by `tools/safe/flash-boot.py`
after a verified backup.

```bash
PROFILE=firsttest tools/build-all.sh       # -> out/test21-firsttest/plan-b/boot-planB-uart{0..3}.img
```

Since test 21 the profile builds `test21-firsttest`: the test-20 first-test image that was booted on the
box (below) plus TUN and policy routing (five network config symbols, for Tailscale: `tailscale.md`).
`test21-firsttest` itself has not been booted; its reference hashes are recorded for the build check.

## What it is

The normal build (test 21 now; this section was written for test 20; same 27 patches, same device tree, same initramfs)
with a different forced kernel command line:

| | normal build (test 21) | first-test profile |
|---|---|---|
| eMMC write guard (`mmcblk.kiui_force_ro`) | on | on |
| the one writable eMMC partition (`mmcblk.kiui_rw_part`) | `emmcroot` | **none** (empty) |
| last eMMC partition in `blkdevparts=` | `-@2824M(emmcroot)` | `-@2824M(user)ro` |
| root filesystem | eMMC `emmcroot`, USB stick as fallback | **USB stick only** (there is no `emmcroot`, so `/init` never picks the eMMC) |
| kernel release | `6.18.66-kiui-test21` | `6.18.66-kiui-test21-firsttest` (booted on the box: `…-test20-firsttest`) |

With `kiui_rw_part` empty, patch `0023` refuses every write request to the
eMMC, raw ioctls and discard included, as the test 14/15 kernels did (the
behaviour verified on the box in `experiments/2026-12-03_2205_emmc-test15-on-box.md`
and the write-refusal test in `experiments/2026-12-04_0000_emmc-test16-on-box.md`).
The `ro` flag on the partitions and the read-only block device are a second
layer. The parameter is read-only at run time (0444), and
`CONFIG_CMDLINE_FORCE=y` means the loader's command line cannot change it.

What still touches the eMMC controller: reading, and the reboot path (patches
`0017`–`0027`), which sends CMD0 and pulses the card's reset to put the card
back in the state the loader expects. That is not a data write; it is the path
that made reboots work on this box.

## Root on a USB stick

`/init` looks for an ext4 filesystem labelled `rootfs` on `/dev/sda` or
`/dev/sda1` (the USB stick in the box's USB host port). Make the stick with
`tools/build-rootfs.sh` and `docs/pen-drive-setup.md`. The SD card slot is
**not** a root option: `/init` does not look there, and the SD slot's power pin
in the device tree is a guess that was never tested.

## Check on the box after the first boot

* serial: `mmcblk1: kiui_force_ro: read-only except partition '' ...`
  (an empty name = nothing writable), `[init] root: ... /dev/sda`;
* `cat /sys/module/mmcblk/parameters/kiui_force_ro` → `Y`, `cat /sys/module/mmcblk/parameters/kiui_rw_part`
  → empty, `cat /sys/block/mmcblk1/mmcblk1p*/ro` → all `1`. (`/sys/block/mmcblk1/ro` itself stays `0`
  since patch 0023: the guard refuses each write request instead of marking the whole disk read-only.)
* `ls /dev/mmcblk1p10` exists, but its partition name is `user`, not `emmcroot`.

Then take the whole-card backup from Linux if you want the loader area too:
`tools/safe/emmc-backup.py --via ssh root@192.168.7.2` (`docs/backup-and-restore.md`).

## Reference hashes

`boards/kaiboer-kiui-3188/reference-hashes.txt`, lines `test20-firsttest/...`:
`public` = built without `local.env` (no fixed MAC); `flashed` = with this box's
MAC (uart2 `38b77ab0…7798`). It differs from test 20 only in the command line and
the release name above.

## On the real box (2026-12-03)

Flashed with `tools/safe/flash-boot.py`, booted: root `/dev/sda` (USB stick),
`mmcblk1: kiui_force_ro: read-only except partition ''`, `kiui_rw_part` empty,
all ten partitions `ro` = 1, nothing from the eMMC mounted. A plain `reboot`
came back by itself (reboot eMMC reset `CD 1`), `reboot loader` reached loader
mode in ≈ 12 s. A whole-card backup taken while it ran and another one after
the session are identical in every range (`toolkit-real-runs.md`): it wrote
nothing to the eMMC. Then test 20 was flashed back with the same tool.

Caveats seen on the box:

* `/init` waits `EMMC_WAIT` (10 s) for an `emmcroot` that this profile does not
  have before it takes the USB stick: boot is ≈ 10 s slower than test 20.
* Without `BOARD_MAC` in `local.env` the USB gadget uses `02:00:00:00:00:01/02`,
  so the laptop sees a different network interface than with test 20; build the
  profile with the same `local.env` as your other images to keep ssh over USB
  working.
* Writes were not attempted (the laptop's command guard blocks `dd` to a
  device); the proof is the read-only flags and the unchanged backups.
