# Experiment: first mainline test kernel for the KIUI-3188 (RK3188) box

**Status: built and checked on the laptop only. Nothing here has been tried on the real box.**

## Metadata

| | |
|---|---|
| Date / start time | 2026-12-01 10:44 IST |
| End time | (filled in at the end) |
| Prompt | CC-rk3188-kernel |
| Model / effort | Opus 5.5 (claude-opus-5-5) / high |
| Workspace | <repo> (own git repo, branch `master`) |
| Start commit | none: the repository was empty (`git init` only, no commits) |
| Revert point | before the first commit of this experiment = the empty repository. To undo everything: `git update-ref -d refs/heads/master` (or delete the folder). There is no earlier commit hash. |
| End commit | (filled in at the end) |
| Host | Ubuntu 24.04, gcc 13.3 host, 22 cores (used -j3, nice 10), 16 GB free on /home at start |

## Running log: done / to do / bugs

### Done
- [x] 3.1 container formats analysed, `tools/rkimg.py` written, round trip byte-identical for kernel.img, boot.img, recovery.img (`tests/test_rkimg.py`)

### To do
- [ ] 3.2 hardware facts (log + ADB dumps) → docs/hardware-from-log.md
- [ ] 3.3 toolchain + kernel source
- [ ] 3.4 device tree + kernel config
- [ ] 3.5 initramfs
- [ ] 3.6 build + package
- [ ] 3.7 flash/rollback docs, first-boot checklist
- [ ] 3.8 optional rootfs recipe
- [ ] 4 final checks

### Bugs / surprises found (in the order found)
1. **Backup folder: the top-level `kiui3188-20261201/*.img` files are all 0 bytes.** Only the `_bk/` copies contain data. All `_bk/` files have exactly their partition size. Harsh should know the top-level copies are useless (do not restore from them).
2. **The "NAND" is an eMMC.** The vendor log says `No.1 FLASH INFO:ff ff ff ff ff` / `gBootMedia = 2` / `SDM_Init OK` / `SdmmcInit UserCapSize: 0xe70800`, and `/proc/interrupts` shows 26,126 `emmc` interrupts and 0 `nandc`. The `rk29xxnand` driver is Rockchip's FTL wrapper sitting on an eMMC; partitions start at eMMC sector 0x2000 (`FwPartOffset=2000`). This contradicts the prompt's "raw NAND / no mainline driver" (mainline *can* drive it). Our DTS keeps the eMMC disabled anyway, for safety.
3. **boot.img and recovery.img each contain the same kernel as kernel.img** (Android boot image v0 with kernel_size 0x79c024, byte-identical payload). It is therefore UNKNOWN whether the loader boots the kernel from the `kernel` partition at all. See docs/formats.md §2.
4. Android boot image `id` field does not match the AOSP SHA1 rule (not reproduced with several variants). Harmless for the round trip; noted.
5. My first CRC unit test used a wrong "published check value": Rockchip's polynomial is 0x04C10DB7, not the standard 0x04C11DB7, so no published value exists. Fixed the test to pin our value; correctness is proven by matching the vendor kernel's stored CRC.

## Decisions made without asking
(numbered, with reason)

1. Used the `_bk/` copies as "the backups" because the top-level copies are empty (bug 1).
2. Copied kernel/boot/recovery/misc/kpanic images into `data/images/` (git-ignored) and committed only `data/images/SHA256SUMS`. `system.img` and `backup.img` were not copied.

## Limitations

## Sizes, checksums, versions

### Backup folder checksums (taken before any work; compared again at the end)
See `build/backup-sha256-before.txt` (copied below at the end).

## ADB commands run (all read-only)
See `data/box-dumps/ADB-COMMANDS.txt`.
