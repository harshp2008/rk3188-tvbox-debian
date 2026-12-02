# Experiment: scope for moving the Debian root from the pen drive to the eMMC (laptop only)

**Result: a plan, not a change.** Nothing was flashed, partitioned or written,
and the box was not touched. Sources: the vendor kernel log and ADB dumps
(`data/serial-boot-2.log`, `data/box-dumps/`, `data/mtd.txt`,
`data/cmdline.txt`), the partition backups in
`<vendor-backup>/` (read only), the 6.18.66
sources in `src/linux-6.18.66`, our DT (`kernel/dts/rk3188-kiui-box.dtsi`),
patch 0017 and `initramfs/init`.

| | |
|---|---|
| Date | 2026-12-03, ≈ 01:05 IST |
| Box | not touched (still test 13, root on the pen drive `/dev/sda`) |
| Revert point | kernel `b0d0b5a` (prompt's named point); repo HEAD before this record `aa29c02` |

## 1. Capacity and what is already in use

The vendor kernel printed `SdmmcInit UserCapSize: 0xe70800` and
`SdmmcInit BootCapSize: 0x400` (`data/box-dumps/dmesg.txt`, lines 496-497).

* **User area: 0xe70800 sectors = 15,140,864 × 512 B = 7,752,122,368 B
  (7.22 GiB, "8 GB" part).** KNOWN (vendor log).
* Boot partitions (`mmcblkXboot0/1`): `BootCapSize 0x400`; unit not proven
  (probably 0x400 sectors = 512 KiB each). The ROM does not boot from them here
  (`gBootMedia = 2`, loader in the user area). Linux exposes them read-only by
  default (`force_ro`).

The loader's partition table (`mtdparts=rk29xxnand:…`, offsets relative to
`FwPartOffset = 0x2000`; see `docs/formats.md` §3). Absolute eMMC sectors:

| region | eMMC sectors (512 B) | size | content / use today | backup on laptop |
|---|---|---|---|---|
| ROM IDB + loader copies + `parameter` | 0x0 – 0x3fff | 8 MiB | boot ROM reads the loader (IDB) from here; `parameter` (the mtdparts above) at 0x2000 | **no** (only the RKAF copy of the loader inside `backup`) |
| misc | 0x4000 – 0x5fff | 4 MiB | all zero; a recovery command here makes the loader boot `recovery` | yes |
| kernel | 0x6000 – 0x9fff | 8 MiB | unused by the loader (it boots `boot`) | yes |
| **boot** | 0xa000 – 0x11fff | 16 MiB | **our kernel + initramfs (test 13)**, written by `rkflashtool w 0x8000 0x8000` | yes (vendor) |
| recovery | 0x12000 – 0x21fff | 32 MiB | Android recovery (vendor) | yes |
| backup | 0x22000 – 0x41fff | 64 MiB | RKAF image incl. the loader; likely the source of the loader's `Begin recover...` | yes |
| cache | 0x42000 – 0x81fff | 128 MiB | Android ext4 | **no** |
| userdata | 0x82000 – 0x481fff | 2 GiB | Android ext4 `/data` | **no** |
| kpanic | 0x482000 – 0x483fff | 4 MiB | zero | yes |
| system | 0x484000 – 0x583fff | 512 MiB | Android ext4 `/system` | yes |
| **user** | **0x584000 – 0xe707ff** | **4.46 GiB** (9,357,312 sectors; = `mtdblock9` 4,678,656 KiB, checks out) | Android vfat "sdcard" | **no** |

What the loader path needs: sectors 0 – 0x41fff (132 MiB). Everything after
that is Android data the box no longer boots.

**Free for a rootfs:**
* **Without touching any Android partition: none.** Every sector is assigned.
* **Recommended: the `user` region, 4.46 GiB contiguous to the end of the
  card.** Only the vfat "sdcard" lives there; Android `system`/`userdata` stay
  intact, so going back to Android (vendor `boot.img`) still works.
* Maximum later: everything from 0x42000 to the end, ≈ 7.09 GiB, if Android is
  given up for good.

The pen-drive image is 8 GiB (grown to ~29.8 GiB); its *used* space was not
measured in this pass (box not touched). A Debian 13 minimal system should be
well under 4 GiB; test 1 below measures it (`df -h /`).

## 2. Getting Linux to talk to the eMMC

* **Node:** `emmc: mmc@1021c000` in `rk3xxx.dtsi` (`compatible =
  "rockchip,rk2928-dw-mshc"`, irq GIC SPI 25, clocks `HCLK_EMMC` + `SCLK_EMMC`,
  `dmas = <&dmac2 4>`, `resets = <&cru SRST_EMMC>`, `status = "disabled"`).
  Our `rk3188-kiui-box.dtsi` never overrides it (comment at line 518).
* **Driver:** dw_mmc, same controller family the SD slot (`mmc0`, working) and
  patch 0017 already use. Config already has `CONFIG_MMC_DW`,
  `CONFIG_MMC_DW_PLTFM`, `CONFIG_MMC_DW_ROCKCHIP`, `CONFIG_MMC_BLOCK`,
  `CONFIG_PL330_DMA`. **No config change needed** to probe it.
* **Node values** (model: upstream `rk3188-bqedison2qc.dts` + what the loader
  left): `bus-width = <8>` (the loader left CTYPE = 0x10000, 8-bit, so 8 data
  lines are wired), `non-removable`, `cap-mmc-highspeed`,
  `max-frequency = <37500000>` (vendor ran it at `EmmcBus_khz = 37125`),
  `pinctrl-0 = <&emmc_clk &emmc_cmd &emmc_rst>` (the same function the loader
  set; data pins are shared with NANDC and left as firmware set them),
  `vmmc-supply = <&vcc_io>`-style fixed 3.3 V (ACT8846 DCDC4; I/O voltage
  ASSUMED 3.3 V, no evidence of 1.8 V). **No `cap-mmc-hw-reset`** (see §4).
  Alias `mmc1 = &emmc` so the name is fixed (see §3).

### Collisions with the loader

* **Before handoff: none.** The loader has finished with the eMMC when it jumps
  to the kernel; nothing of it stays resident. dw_mmc probe asserts
  `SRST_EMMC`, re-inits the card from CMD0 and re-reads CID/CSD/EXT_CSD.
  That is the same as the vendor kernel did on every boot.
* **Probe writes nothing persistent.** The mmc core's CMD6 SWITCH writes on a
  4.x card touch only volatile EXT_CSD bytes (HS_TIMING, BUS_WIDTH, ERASE_GROUP_DEF,
  CACHE_CTRL, POWER_OFF_NOTIFICATION, HPI_MGMT, partition *access* bits).
  It never writes BOOT_WP, USER_WP, RST_n_FUNCTION, BKOPS_EN or partitioning
  bytes. A partition scan is reads only.
* **At reboot: one real collision, with our own patch 0017, not with the
  loader.** Today `clk_ignore_unused` keeps the eMMC clocks running because no
  driver owns them. Once dw_mmc owns the controller, (a) runtime PM gates
  `ciu` *and* `biu` (`HCLK_EMMC`) 50 ms after the last request
  (`dw_mci_runtime_suspend`, non-removable branch), and (b) at shutdown
  `mmc_shutdown` flushes the cache, sends power-off-notify or CMD5 sleep and
  powers the slot off (PWREN cleared, clock off). Patch 0017 then reads and
  writes 0x1021c000 from the restart handler. With `HCLK_EMMC` gated those
  accesses can hang the bus and the reboot fix is gone. **The fix goes in the same
  build:** at the top of `rk3188_emmc_deinit()`, ungate both clocks directly in
  the CRU (atomic-safe, no clk API): `CRU+0xd8 = BIT(14+16)` (SCLK_EMMC,
  CLKGATE_CON2 bit 14) and `CRU+0xe4 = BIT(12+16)` (HCLK_EMMC, CLKGATE_CON5
  bit 12), then log M0 as today. The existing M1 path already re-enables the
  card clock and PWREN. CMD0 is accepted from sleep (CMD5) state, so the M2
  pre-idle still works.

## 3. Device node and migration plan

* **Name:** with `aliases { mmc0 = &mmc0; mmc1 = &emmc; }` the host is `mmc1`
  and the disk **`/dev/mmcblk1`** (+ `mmcblk1boot0`, `mmcblk1boot1`, maybe
  `mmcblk1rpmb`). In 6.18 the mmcblk index follows the host alias. Without
  the alias it would also come out as mmcblk1 today, but only by probe order.
  The SD slot stays `mmcblk0`. Test 1 confirms the name.
* **Partition table: none on the card.** Sector 0 content is unknown (never
  dumped). The ROM/loader own sectors 0 – 0x3fff, and a GPT would also put
  its backup header over the last 33 sectors. Proposed instead:
  `CONFIG_CMDLINE_PARTITION=y` and a `blkdevparts=` entry in our forced
  `CONFIG_CMDLINE` that describes the loader's layout with absolute offsets,
  e.g. `blkdevparts=mmcblk1:8M@0(rkloader),…,4678656K@2891776K(rootfs)`
  (exact list generated from the table above). The layout then lives in the
  kernel image, nothing is written to the card to create it, and a wrong
  entry is fixed by flashing the previous kernel.

### Steps (each one its own test, after test 1)

1. **Test 1 (below):** see and read the eMMC, read-only, root still on the pen drive.
2. **Back up what has no backup** over the network to the laptop, read-only:
   `user` (4.46 GiB), `userdata` (2 GiB), `cache` (128 MiB), and sectors
   0 – 0x3fff (IDB + parameter). Hash on both ends.
3. **Partitions via `blkdevparts`**, still read-only (kernel param, see test 1
   patch). Check that `/dev/mmcblk1p<rootfs>` = 9,357,312 sectors.
4. **Write the rootfs** (first write to the eMMC, one region only, from the
   running pen-drive system): `mkfs.ext4 -L emmcroot` on the `rootfs`
   partition, `rsync -aHAXx / /mnt/emmc/` (or a `dd` of a fresh image),
   then on the copy: `/etc/fstab` `LABEL=emmcroot / ext4
   noatime,commit=60,errors=remount-ro 0 1`, and a marker file
   `/etc/rk3188-root=emmc`. Different label (`emmcroot`, not `rootfs`) so two
   roots never share a label.
5. **initramfs: eMMC first, pen drive fallback.** `initramfs/init` today looks only at
   `/dev/sda`, `/dev/sda1` for `LABEL=rootfs`. New order: (a) if the pen
   drive has a file `/rk3188-boot-from-pen` → use the pen drive (a
   rollback switch that needs no flash); (b) else `LABEL=emmcroot` on
   `/dev/mmcblk1p*` that passes `e2fsck -p` and has `/sbin/init`; (c) else the
   pen drive as today. Nothing to change in `root=`: our command line is
   forced, the initramfs picks the root.
6. **Boot from the eMMC with the pen drive still plugged in.** Rollback without
   a flash: create `/rk3188-boot-from-pen` on the pen drive (from the laptop,
   or from the running eMMC system), then reboot. Full rollback:
   rockusb (`systemctl reboot --reboot-argument=loader`, or the reset
   button) + flash test 13 (`146880a5…9bf3`), whose initramfs only knows
   the pen drive.
7. Only after several clean boots and reboots from the eMMC: make the pen drive
   optional.

## 4. Risks specific to this box

| risk | detail | mitigation |
|---|---|---|
| **Clobbering the loader area** | sectors 0 – 0x3fff hold the IDB the ROM boots and the `parameter` block. Overwrite them and the box only boots via MaskROM (no tested path) | never write below 0x584000 in this plan; no partition table at sector 0; `blkdevparts` marks the loader regions and the rootfs is the only partition ever opened rw |
| **`boot` and `backup`** | `boot` = our kernel; `backup` = RKAF the loader's `Begin recover...` path likely restores from | never write either from Linux; kernel updates stay with rkflashtool |
| **`misc`** | a recovery command in `misc` makes the loader boot Android recovery, which can wipe `userdata`/`cache` (and RK recovery can format `user`) | never write `misc`; check it is still all zero in test 1 |
| **Patch 0017 with clocks gated** | see §2: reboot could hang | ungate HCLK/SCLK_EMMC in the CRU first; reboot test is part of test 1 |
| **Size surprises** | Linux must see exactly 15,140,864 sectors and the loader's offsets must be linear (the vendor's `rk29xxnand` wrapper could in principle remap) | test 1: `/sys/block/mmcblk1/size`, and read-back of `boot` at sector 0xa000 must hash to the test-13 image `146880a5…9bf3`; `system` at 0x484000 should match `_bk/system.img` `1c3764e5…582a` |
| **Wear** | a 2013–14 eMMC after years of Android; EXT_CSD life-time fields exist only from eMMC 5.0 | read EXT_CSD (read-only) in test 1: revision, `PRE_EOL_INFO`, `DEVICE_LIFE_TIME_EST_*`, `SEC_FEATURE_SUPPORT` (TRIM); then `noatime`, `commit=60`, journald volatile or size-capped, no swap on the eMMC, weekly `fstrim` only if TRIM is supported |
| **Write protection** | EXT_CSD `USER_WP` / `BOOT_WP`, or temporary WP groups the vendor might have set | read in test 1 (EXT_CSD bytes 171, 173); CSD `TMP_WRITE_PROTECT`/`PERM_WRITE_PROTECT` from `/sys/bus/mmc/devices/mmc1:0001/csd` |
| **RST_n / hardware reset** | `RST_n_FUNCTION` (EXT_CSD 162) is one-time programmable | never add `cap-mmc-hw-reset`; mainline never writes byte 162 |
| **Two roots with one label** | fstab and initramfs use `LABEL=rootfs` | the eMMC copy is `emmcroot` and its fstab names it |
| **Android rollback** | Android `system`/`userdata` stay valid only while the rootfs lives in `user` | the recommended layout keeps them; giving them up is a separate, later decision |

## 5. Proposed test 1 of the migration: see and read the eMMC, nothing else

Changes (kernel only, root stays on the pen drive):

* **DT:** `&emmc` enabled with the values in §2, alias `mmc1 = &emmc`.
* **Patch 0020** `mmc: block: kiui_force_ro` module parameter, default **1**:
  in `mmc_blk_alloc_req()` the disk is created read-only
  (`set_disk_ro(md->disk, 1)`), before userspace can open it. The block layer
  then refuses every write bio to `mmcblk1*` (`blockdev --setrw` cannot undo
  a disk-level ro). The eMMC-writing builds later default it to 0.
* **Patch 0017 update:** CRU ungate of HCLK_EMMC/SCLK_EMMC before M0, and the
  M0 line also prints the two gate registers.
* `initramfs/init` unchanged: it only looks at `/dev/sda*`, so it cannot pick
  the eMMC. Debian has no automounter; udev only runs `blkid` (reads).

On the box (all read-only):

1. `dmesg | grep -E 'mmc1|dwmmc'`: card found, 8-bit, high speed, ≤ 37.5 MHz,
   name/CID.
2. `cat /sys/block/mmcblk1/size` = **15140864**; `cat /sys/block/mmcblk1/ro` = 1;
   `cat /sys/block/mmcblk1boot0/size`.
3. Offset proof: `dd if=/dev/mmcblk1 bs=512 skip=$((0xa000)) count=$((0x8000)) | sha256sum`
   = `146880a5252e5bf424db66415985c50051a64b8d85d227b1682914ec91889bf3`;
   same for `system` (skip 0x484000, count 0x100000) against `1c3764e5…582a`
   (may differ if Android ever remounted `/system` rw; `boot` is the real proof).
4. `misc` all zero: `dd … skip=$((0x4000)) count=$((0x2000)) | sha256sum` =
   `bb9f8df6…` (same as `_bk/misc.img`).
5. EXT_CSD and CSD: `cat /sys/kernel/debug/mmc1/mmc1:0001/ext_csd` (debugfs,
   read-only) and `/sys/bus/mmc/devices/mmc1:0001/{csd,cid,name,rev,life_time,pre_eol_info}`.
6. Sector 0 and the IDB area, for the record: `dd … count=$((0x4000))` to a
   file on the pen drive, `xxd | head` of sector 0 (is there an MBR?).
7. `df -h /` on the pen drive (how much the copy needs).
8. A write must fail: `dd if=/dev/zero of=/dev/mmcblk1 bs=512 seek=$((0xe707ff)) count=1 oflag=direct`
   (last sector of `user`, harmless even if the guard failed) → `Operation not permitted`.
   **Optional; skip it if any doubt.**
9. **Reboot, twice:** `systemctl reboot` must come back by itself with M0
   showing the gates opened and M2 `CD 1`; then `systemctl reboot
   --reboot-argument=loader` must still reach 2207:310b. A plain reboot that
   hangs = power cycle, and roll back to test 13 (`146880a5…9bf3`) via rockusb.

Pass = 2, 3 and 9 good. That proves Linux sees the whole card at the loader's
offsets without touching it. Any write to the eMMC waits for step 2 of §3
(backups) and its own build with `kiui_force_ro=0`.

## Build: migration test 1 = kernel test 14 (2026-12-03, ≈ 01:10 IST, NOT flashed)

Asked for after the scope above. Kernel `6.18.66-kiui-test14` = test 13 plus:

| change | where | what |
|---|---|---|
| DT `&emmc` | `kernel/dts/rk3188-kiui-box.dtsi` | `bus-width 8`, `max-frequency 37500000`, `cap-mmc-highspeed`, `non-removable`, `no-sd`, `no-sdio`, pins `emmc_clk/cmd/rst`, **no** `vmmc`/`vqmmc` (dw_mmc then assumes 3.2–3.4 V and never touches a regulator; `vcc_io` feeds far more than the eMMC), **no** `cap-mmc-hw-reset`; alias `mmc1 = &emmc` |
| patch 0020 | `drivers/mmc/core/block.c` | `mmcblk.kiui_force_ro` (bool, default Y, mode 0444) for (e)MMC cards only, SD untouched: `md->read_only` set, so the disk is created ro, a write open gets `-EROFS` and `force_ro` cannot clear it; the queue refuses WRITE/DISCARD/SECURE_ERASE/WRITE_ZEROES before any partition switch (the block layer itself only *warns* on writes to a ro disk); driver ops IOCTL, IOCTL_RPMB and BOOT_WP refused (no raw command, no boot power-on WP). EXT_CSD reads (debugfs), status and cache flush still work |
| patch 0021 | `drivers/clk/rockchip/clk-rk3188.c` | `rk3188_emmc_clocks_on()` at the top of `rk3188_emmc_deinit()`: `CRU+0xd8 = BIT(30)` (SCLK_EMMC, CLKGATE_CON2 bit 14) and `CRU+0xe4 = BIT(28)` (HCLK_EMMC, CLKGATE_CON5 bit 12), logged as `M0g` with the before/after values |

Why 0021 is needed, checked in the source: `kernel_restart()` runs
`kernel_restart_prepare()` (→ `device_shutdown()`: `mmc_shutdown` flushes,
sends power-off-notify or CMD5 sleep, powers the slot off) **before**
`do_kernel_restart_prepare()`, where our handler (registered as
`SYS_OFF_MODE_RESTART_PREPARE`) runs. By then dw_mmc may be runtime-suspended
with ciu and biu gated. The old M1 path already re-enables the card clock;
M4/M5 set PWREN back to 1; CMD0 is accepted in sleep state.

Patch 0021 is a new patch on top rather than an edit of 0017, because the build
applies the series in order to `src/` with `--forward`. The user asked for "the
0017 clock fix"; this is it.

Checks on the laptop:
* the build has no compiler warnings; config = test 13 except `CONFIG_LOCALVERSION`;
* all 21 patches apply cleanly to a pristine 6.18.66 (extracted to
  `build/pristine-patch-check/`) and give byte-identical files to the built tree;
* the decompiled DTB has `mmc@1021c000` `okay` with the values above, pins
  GPIO0_D0/D2/D3 function 2, `dmac2` enabled, `mmc1 = "/mmc@1021c000"`;
* `vmlinux` contains `mmcblk.kiui_force_ro` and the `M0g` string;
* `python3 -m unittest discover -s tests`: 216 tests, OK (5 skipped as before);
  new `tests/test_test14.py` (12 tests).

Not checked: anything on the box; the QEMU smoke test (the `virt` machine has no
dw_mmc, so it says nothing about this change).

Images: `out/test14/plan-b/boot-planB-uart2.img`, sha256
`41a1e2365511ce444f3a2638b9bf77ebe3206932f45401531a32ae3ae0d5613f`, Rockchip id
`5bb631061be0b78eb65881539b859d268fb2258e`; other consoles in `out/SHA256SUMS`.
Rollback: test 13 `146880a5…9bf3`.

Note for later: `CONFIG_MMC_BLOCK_MINORS=8` allows only 7 partitions per card;
the `blkdevparts` layout of §3 needs about 11, so raise it to 16 or more in that build.
