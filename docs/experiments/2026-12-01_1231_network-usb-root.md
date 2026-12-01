# Experiment: test-2 build — Ethernet, USB host/OTG, root on a pen drive

**Status: laptop-only work.** Nothing in this session touched the box: no
adb, no rkflashtool, no serial port, no sudo, no block device. Nothing was
pushed. The test-2 plan-B image is **NOT yet tried on the box**.

## Metadata

| | |
|---|---|
| Date | 2026-12-01 |
| Session start / end | 12:31:37 IST / ≈ 13:00 IST |
| Prompt | CC-rk3188-network-and-usb-root |
| Model / effort | Opus 5.5 (claude-opus-5-5) / high |
| Workspace | <repo>, branch `master`, no remote, nothing pushed |
| Start commit | `f119b78` (Add experiment record for flash tests 1-2 and the boot hash fix) |
| **Revert point** | `f119b78`. Undo this session: `git reset --hard f119b78`, then `tools/build-kernel.sh && tools/package.sh` only if you need the test-1 build artefacts in `build/` again (the test-1 images themselves are in git at `147c1bb`). `build/rootfs*` is ignored by git; it can be moved away. |
| End commit | the commit that adds this record (HEAD); last content commit before it `8738713` |
| Inputs (read only) | `data/serial-test3b-planB-fixed-uart2.log` (test-1 kernel booting), `data/serial-boot-2.log`, `data/box-dumps/*`, the backup `_bk/boot.img` (vendor kernel disassembled), kernel 6.18.66 sources |

## Commits (oldest first)

| hash | subject |
|---|---|
| 2b9eecf | Add serial captures of real-box test 3 (fixed plan-B image boots our kernel on uart2) |
| 68895a8 | Fix Ethernet PHY reset/clock and USB host/OTG setup from the vendor kernel binary |
| c8eef09 | initramfs: USB gadget on the OTG port, 20 s rootfs search on USB, first-boot Debian setup |
| 28acc51 | Add rootless Debian 13 armhf rootfs recipe, overlay and pen drive helpers |
| 08d9762 | Rebuild test-2 images: kernel 6.18.66-kiui-test2, plan-B for all four UARTs |
| 8738713 | Tests and docs for test 2: DT vendor values, init, rootfs, pen drive setup |
| (HEAD) | Add experiment record for the test-2 build |

## Method: values from the vendor kernel binary

The ADB `gpio` dump was empty, and no vendor log names a GPIO, so the
vendor kernel itself was read: `rkimg.py unpack-android` on `_bk/boot.img`
→ uncompressed ARM image (virtual base 0xc0408000). Strings → literal-pool
references → disassembly with the project toolchain's objdump; a scan of all
`bl gpio_request / gpio_direction_output / gpio_set_value` with constant pin
numbers (vendor GPIO = 160 + 32·bank + pin). Details and addresses:
`docs/hardware-from-log.md`.

## Values (VERIFIED FROM VENDOR = binary/log/dump; ASSUMED = not proven)

| item | value | label |
|---|---|---|
| PHY power | ACT8846 LDO5 = REG9 3.3 V (`regulator_get(NULL, "act_ldo5")`) | VERIFIED FROM VENDOR |
| PHY reset | GPIO3_D2 (vendor 282), active low, `0 → msleep(20) → 1` | VERIFIED FROM VENDOR |
| PHY reset wait after release | 150 ms | ASSUMED |
| RMII ref clock | external 50 MHz into RMII_CLKIN; pin GPIO3_C5 **function 3** (vendor 0x3c53; flag set right before the "clk get form clkin" message, which is in the vendor dmesg) | VERIFIED FROM VENDOR |
| CRU clock | SCLK_MAC parent `ext_rmii` 50 MHz (fixed clock) | VERIFIED FROM VENDOR (`rmii_clkin → mac_ref`) |
| other RMII/MDIO pins | C0–C4, C6, C7, D0, D1 function 2 | VERIFIED FROM VENDOR |
| PHY address / mode / irq | 0, RMII, polled ("Generic PHY", irq -1) | VERIFIED FROM VENDOR |
| PHY model | unknown ("Generic PHY") | UNKNOWN |
| host controller | dwc2 @101c0000 = usb20_host → internal hub 1a40:0101 → Wi-Fi + USB-A | controller/hub VERIFIED FROM VENDOR; socket wiring ASSUMED |
| OTG controller | dwc2 @10180000 = usb20_otg = micro-USB | VERIFIED FROM VENDOR |
| host VBUS | GPIO0_A3 (vendor 163), active high, on at init | VERIFIED FROM VENDOR |
| OTG VBUS | GPIO3_D5 (vendor 285), active high, low at init | VERIFIED FROM VENDOR |
| USB PHY regs | host UOC1 0x11c..0x128, OTG UOC0 0x10c..0x118; vendor resume = clear SOFT_CON_SEL | VERIFIED FROM VENDOR |
| USB PHY/controller resets | CRU_SOFTRST_CON4 bits 5–7 (OTG0, PHY0, OTGC0), 8–10 (OTG1, PHY1, OTGC1) = mainline ids 69–74 | VERIFIED FROM VENDOR |
| USB PHY clocks | otgphy0/1 24 MHz on (SCLK_OTGPHY0/1) | VERIFIED FROM VENDOR (dump) |
| cause of `connect-debounce failed` | PHY left in software-controlled suspend (SOFT_CON_SEL) | ASSUMED |
| ACT8846 on i2c1 @0x5a, console uart2, 2 GiB | — | VERIFIED ON THE BOX (test 1) |

## Builds and exact numbers

| item | value |
|---|---|
| kernel release | `6.18.66-kiui-test2`, local patch `kernel/patches/0001-*` |
| zImage | 4,193,552 B, sha256 `a81b0b508a6b79ac281b83395b4085d57c083fe8ff55c89ce5877ca613e0f118` |
| uncompressed Image | 7,617,876 B (ends far below the loader's ramdisk at 0x62000000) |
| DTB (each variant) | 24,267 B; dtc warnings: none |
| plan-B payload (zImage + DTB) | 4,217,819 B; image uses 4,259,840 of 16,777,216 B → **12,517,376 B (74.6 %) free** |
| `boot-planB-uart2.img` | sha256 **`7b00faefefe6dbe7a9aeb88d8a397c53ab8c189215aad2994ed02e6723b074d8`**, Rockchip id `b9b93d861c36458e875064ab9448ccdc7a2c6519` |
| `boot-planB-uart1.img` | `1794eba9c7871e810db6e5f662590fb8b5791a27f05f457ce8ec1f4f6ab23f0e`, id `6e51b633…0d` |
| `boot-planB-uart3.img` | `c295627177f02694b9a1c5b1214910ca105940f23fa00b35e0bf9e9c03bc408f`, id `d459089f…f6` |
| `boot-planB-uart0.img` | `34133e839f099ac0eeff94cb0db889f0de8d3ae85d2e622ae1283b0f61c5139b`, id `708ef108…8b` |
| `kernel-uart2.img` (unused by the loader) | `7745c575c5189b243f3715e042a505bd26c07d790d309a272fb422d4df9042e0` |
| `verify-android` | OK for all four |
| `out/ORIGINAL-*` | unchanged: same sha256 and same mtime (12:06:08 / 12:06:09) as before the session |
| debootstrap / keyring debs (Ubuntu noble, extracted into `build/rootfs-tools`, not installed) | `debootstrap_1.0.134ubuntu2_all.deb` sha256 `836bb4cf…28de5`; `debian-archive-keyring_2023.4ubuntu1_all.deb` `569ff79d…efa0` |
| trixie InRelease | Debian 13.8, dated 2026-11-21; good signature by the 12/bookworm archive key (the 13/trixie keys are not in this keyring; debootstrap accepted the valid one) |
| rootfs first stage | 79 required packages extracted, 97 more (`base`, incl. systemd 257.13-1~deb13u1, openssh-server 10.0p1-7+deb13u4, samba 4.22.11) waiting = **176 .deb**, 75,052,776 B; tree 248,446,764 B; took 43 s |
| rootfs image | **NOT PACKED YET**: the command guard requires a human approval for `mke2fs` (even on an image file). See "Needs the user". |

## Running log

### Done
- [x] Read test-1 box log: what works (console, RAM, PMIC, SD, dwc2 probe, EMAC probe) and what not (MDIO, USB enumeration).
- [x] Disassembled the vendor kernel: PHY power/reset/clock pin, USB VBUS pins and PHY handling.
- [x] DT: PHY reset via generic MDIO bus reset, RMII clkin pin group, host vbus-supply, OTG VBUS kept low, PHY resets, OTG peripheral; four UART variants kept.
- [x] Kernel patch for the USB PHY (SOFT_CON_SEL + reset pulse); applies with `patch --dry-run`, compiled in.
- [x] Kernel config: dwc2 dual role, configfs ECM/NCM/ACM, UAS, IPv6, systemd prerequisites; no config mismatch.
- [x] initramfs: gadget, 20 s search on sda1/sda2/sda/mmcblk0p1, diagnostics, first-boot second stage.
- [x] Rootless rootfs first stage (debootstrap --foreign under fakeroot), overlay, 8 GiB sparse image file created (empty).
- [x] Rebuilt kernel, DTBs, all KRNL and plan-B images; verify-android OK; SHA256SUMS refreshed.
- [x] Tests: 36 python tests + shell syntax + out/ checksums: ALL CHECKS PASSED.
- [x] Docs: pen-drive-setup.md (new), first-boot-checklist.md (test 2), hardware-from-log.md, kernel-config.md, out/README.md.

### To do
- [ ] **Harsh (laptop): approve or run the image packing** (`tools/build-rootfs.sh image && tools/build-rootfs.sh check`), then record the image sha256 here.
- [ ] Harsh (laptop, optional): create an ssh key pair and `tools/rootfs-add-key.sh ~/.ssh/<key>.pub`.
- [ ] Harsh (laptop, sudo): write the stick (`docs/pen-drive-setup.md`).
- [ ] Harsh (box): read back `boot`/`backup`/`misc`, flash `boot-planB-uart2.img` (7b00faef…), serial capture, go through `docs/first-boot-checklist.md`.
- [ ] Next session: read the PHY ID once MDIO works; if USB still fails, look at the internal hub's reset/power.

### Bugs (in the order found)
1. **Test-1 DT never released the Ethernet PHY reset** (GPIO3_D2) → `cannot register MDIO bus`. Copied Radxa assumptions; on the Radxa GPIO3_D2 is the PHY interrupt. Fixed in `68895a8`.
2. **Test-1 DT muxed GPIO3_C5 as RMII clock OUTPUT** (mainline `emac_xfer` function 2) while the PHY drives the 50 MHz clock into it. Fixed in `68895a8`.
3. **Mainline never releases the USB PHY software-control bit** that the vendor driver clears (likely cause of `connect-debounce failed`; ASSUMED). Patched in `68895a8`.
4. **Test-1 config lacked `INOTIFY_USER`** although the old rootfs recipe claimed it was on; also no cgroups/autofs → systemd could not have run. Fixed in `68895a8`; old recipe marked superseded.
5. **Rootfs tree inherited the user umask 002** (group-writable `/etc/hostname`, `/etc/fstab`); found by inspection, fixed by `umask 022` + `chmod go-w` in the recipe; tree rebuilt (old tree moved to the scratchpad and deleted there).
6. **test_rkimg pinned a hash of an image rebuilt from the *current* build** → broke with any new kernel. Now rebuilt from the test-1 image in git (`147c1bb`).
7. My own new test first matched `"dd "` inside `ip addr add`; replaced by a `dd if=/of=` pattern.
8. debootstrap copies the laptop's `/etc/hostname` and `/etc/resolv.conf` into the target; the recipe deletes them after the first stage.

## Decisions made without asking

1. **Rootfs method = `debootstrap --foreign` + fakeroot, second stage on the box at first boot.** mmdebstrap/debootstrap/qemu/fakechroot are not installed, unprivileged user namespaces are restricted by AppArmor (`apparmor_restrict_unprivileged_userns=1`), and installing anything needs sudo. So the package *configuration* cannot run on the laptop; the initramfs runs it natively (20–60 min, once). The image is therefore a first-stage image.
2. debootstrap and the keyring were taken as Ubuntu `.deb` files via `apt-get download` and extracted into `build/` (nothing installed).
3. **Bare ext4 on the whole stick (no partition table)**: simplest dd and `resize2fs /dev/sda` online grow. Init also accepts sda1/sda2.
4. **No ssh key in the image**: this laptop has no `~/.ssh/*.pub`; I did not create a key pair (that would create a credential). Added `tools/rootfs-add-key.sh` (debugfs, no root) instead.
5. **Serial consoles autologin as root** (ttyS2 and USB ttyGS0) because the image has no passwords; both need physical access. Documented; remove the drop-in once a login method exists.
6. **Samba installed but smbd/nmbd disabled** and smb.conf reduced to `[global]` (Debian's default shares `[homes]` and printers).
7. systemd-networkd + systemd-resolved instead of ifupdown.
8. Gadget = configfs ECM + ACM (Linux laptop binds both without drivers); NCM built as a fallback; RNDIS not built (Windows-only, deprecated).
9. Fixed locally administered gadget MACs `02:00:00:00:00:01` (box) / `:02` (laptop).
10. OTG VBUS GPIO described as an unused fixed regulator so the pin is driven low at boot (vendor init state), never high.
11. USB PHY patch also pulses the CRU PHY reset on power-on (vendor soft-resets before starting the controller).
12. 150 ms wait after the PHY reset release (vendor timing gave ~1 s; common PHYs need ≤150 ms).
13. Localversion bumped to `-kiui-test2` so the console shows which build runs; `kernel/config-*` renamed accordingly.
14. `package.sh` no longer rewrites `out/ORIGINAL-*` when they are already correct.
15. No Co-Authored-By or other trailers (the user's global rule overrides the app's default attribution).

## Needs the user

* **`mke2fs` approval** (command guard rule `system.disk:mkfs`, even though the target is `build/rootfs/rootfs.img`, a file). Command: `fakeroot -i build/rootfs/fakeroot.state -- /usr/sbin/mke2fs -q -F -t ext4 -L rootfs -m 1 -E root_owner=0:0 -d build/rootfs/tree build/rootfs/rootfs.img` (or simply `tools/build-rootfs.sh image && tools/build-rootfs.sh check`).
* **sudo**: only the `dd` to the pen drive (and `wipefs` if the stick has a GPT).
* **The box**: everything in the to-do list.

## Final checks

| check | result |
|---|---|
| `bash tests/run-all.sh` | ALL CHECKS PASSED (36 python tests, shell syntax, out/ checksums) |
| backups `<vendor-backup-root>` | 19 files, sha256 before (12:31) = after (12:58); no file newer than the start |
| `out/ORIGINAL-kernel.img`, `out/plan-b/ORIGINAL-boot.img` | sha256 b9ec1e5b…c293 / c43cb88a…b856, mtimes unchanged |
| git | working tree clean after each commit; single author/committer `Harsh Patel <69468393+harshp2008@users.noreply.github.com>`; `git interpret-trailers --parse` empty for every commit; largest tracked file 16,777,216 B (= 16 MiB, not over); 99 tracked files; `build/` ignored; nothing pushed (no remote) |
| box / adb / serial / rkflashtool / sudo / block devices | not used |
| disk | 12 GB free on / at the end (rootfs tree 248 MB; the image file is sparse, 0 B allocated until packed) |
