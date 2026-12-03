# Experiment: test 18 = test 17 + PWREN before the reboot CMD0, short pen-drive wait, guard message (laptop only)

**Result: built, NOT flashed.** Three small changes on top of test 17. The eMMC protections are unchanged:
patches 0020 and 0023 are byte-identical to test 17, the config differs only in the name, and only
`emmcroot` is writable.

| | |
|---|---|
| Date | 2026-12-03 |
| Box | not touched (runs test 17, root `/dev/mmcblk1p10`) |
| Image | `out/test18/plan-b/boot-planB-uart2.img`, sha256 `d5991a6809dd71ec44fe622f67f64527623f9da8b21f371aaab87fce93d0ebfc`, Rockchip id `68809dee02a17442c4f2c7784440d36428dfa5c2` |
| Rollback | test 17 `ef738bd4627f255ac138f56c516b5aab5b060fd33c2152c9428418d0fa24e3f1` |
| Revert point | kernel `b0d0b5a` |

## 1. PWREN before the pre-idle CMD0 (patch 0024)

Why: `experiments/2026-12-04_0400_m2-cd0-and-nft-cleanup.md`. Before the reboot hook runs, dw_mmc's
`mmc_power_off()` has cleared PWREN. Since test 14 the CMD0 has been taken but never reported done
(M2 `CD 0`), so only the RST_n pulse (M4) reset the card.

Change in `rk3188_emmc_deinit()`, after M0g (clocks ungated) and M0 (registers logged), and **before** the
clock-open step M1 (the same order dw_mmc uses for power-up: PWREN, then the card clock):

```
M1p PWREN 00000000 -> 00000001 (dw_mmc had cleared it; set for the CMD0)
```

PWREN is set only if it was 0, and is followed by a 1 ms delay. The M0 line still prints PWREN before;
M1p prints before → after; M4/M5 print the pulse and the final value. The new switch
`clk_rk3188.restart_emmc_pwren` (0644, default 1) can be set to 0 before a reboot to get the test-17
behaviour without a flash (M1p then says `left as it is (restart_emmc_pwren=0)`). On this board PWREN has
no pin and the eMMC has no switched supply, so the bit only matters to the controller.

Expected on the box: M2 `CD 1` after ≈ 1 ms (as in tests 11–13). If it is still `CD 0`, PWREN was not the
cause. The reboot still works through RST_n, as in tests 14–17.

## 2. Pen-drive wait (initramfs `root-choice.sh`)

Test 17 always waited the full 30 s for the pen drive before using the eMMC, even when it was unplugged.
Test 18:

| case | what waits | time spent looking for the pen drive |
|---|---|---|
| pen drive plugged, **override** file on it | first look; ends as soon as `LABEL=rootfs` shows up | normally 0 s (on test 17 `sda` was there at ≈ 5.9 s uptime, the look starts at ≈ 9–11 s); at most 30 s |
| pen drive plugged, no override | first look (as above), then the eMMC | normally 0 s |
| pen drive **unplugged** | first look ends after **5 s** (`PEN_QUICK`) when no USB disk exists at all | **5 s** (was 30 s) |
| a USB disk is present but has no `LABEL=rootfs` yet (slow pen drive, or another stick) | first look continues up to **30 s** (`PEN_WAIT`, from the start of the look) | up to 30 s, then the **eMMC** (safe default) |
| override look fails (mount error) | treated as "no override" | → eMMC (unchanged) |
| eMMC fsck errors / mount fails / no `/sbin/init`, pen drive already found | no extra wait | → pen drive at once |
| eMMC fails and the pen drive was **not** found in the first look | **fallback wait up to 30 s** (`PEN_FALLBACK_WAIT`) | 5 s + up to 30 s |
| no eMMC root at all | eMMC wait 10 s (`EMMC_WAIT`, unchanged), then the 30 s fallback wait | 5 s + 10 s + up to 30 s |

"A USB disk is present" means any USB interface of class 08 (mass storage) under
`/sys/bus/usb/devices/*/bInterfaceClass`, or any `/sys/block/sd*`. On test 17 the class-08 interface
appeared ≈ 1 s after the internal hub (hub 3.64 s, `usb-storage 1-1.3:1.0` 4.75 s, `sda` 5.9 s). The
first look only starts after the USB host stage, which already waits for that hub. So the 5 s window starts
after the hub is up and leaves several seconds of margin. Once the drive is seen, the override is found
even if its filesystem shows up late (tested: disk at 3 s, `LABEL=rootfs` at 12 s → override honoured).

Remaining edge case: if the pen drive is not even enumerated within those 5 s, the box boots the eMMC
and the override is not seen on that boot. That is the safe default; a second reboot or reseating the drive
fixes it. Before this, the host port had problems only at the root port (tests 3–5), which the existing
rebind loop handles before the look starts.

Order: `ROOT_ORDER` is now always `pen` or `emmc pen`. When the pen drive is tried but was not found yet,
`mount_chosen_root` runs `wait_pen_fallback`. `/init`'s rescue branch changed accordingly: after
`mount_chosen_root` fails, "NO root filesystem found" plus the USB diagnosis when neither device was ever
found; otherwise "no usable root (tried: …)" as before. New log lines:
`root: no pen drive: no USB disk at all after 5 s (unplugged)`,
`root: no pen drive: a USB disk is there, but no LABEL=rootfs after 30 s`,
`eMMC root not usable: waiting for the pen drive up to 30 s`,
`root: pen drive /dev/sda found after N s of the fallback wait`,
`root: no pen drive (LABEL=rootfs) after the 30 s fallback wait`.

## 3. Guard boot message (patch 0025)

0023 printed its line before `md->disk->disk_name` was filled in, so it came out as
`: kiui_force_ro: read-only except partition 'emmcroot' …`. 0025 moves the same `pr_info` (unchanged
text, 4 code lines) to just after the standard `mmcblk1: mmc1:0001 … 7.22 GiB` line, so the box should show
`mmcblk1: kiui_force_ro: read-only except partition 'emmcroot' at/after sector 0x584000; …`.
No guard logic is touched (`kiui_write_allowed`, `read_only`, the request filter are not in the patch).

## Checks on the laptop

* Build (`build/logs/test18-build.log`): 0 compiler warnings; exit 0.
* Config: `config-6.18.66-kiui-test18` = test 17 except `CONFIG_LOCALVERSION`. DTBs byte-identical to test 17.
* Patches: 25, numbered 0001–0025. All 13 touched files extracted from the pristine
  `linux-6.18.66.tar.xz` (`build/pristine-patch-check-t18/`), all 25 patches apply without rejects, and the
  result is byte-identical to the build tree.
* `vmlinux` has `clk_rk3188.restart_emmc_pwren` and both `M1p PWREN` formats.
* `python3 -m unittest discover -s tests`: **282 OK** (5 skipped as before). New `tests/test_test18.py`
  runs the real `root-choice.sh` under busybox `ash` and `dash` (identical output) with the **real default
  waits**. A stub `tick()` counts seconds and devices appear at chosen ticks, so each case checks the exact
  second of each decision:
  plugged + override (pen at 0 s, eMMC never mounted), plugged + override + slow drive (disk 3 s, label
  12 s → pen), slow drive seen only as `/sys/block/sdb` (label at 20 s → pen), plugged without override
  (eMMC at 0 s), USB disk without `LABEL=rootfs` (eMMC at 30 s), override look fails (eMMC), **unplugged**
  (eMMC at 5 s), eMMC broken (fsck / mount / no init) with the pen present (pen at 0 s, no extra wait),
  **eMMC broken and no pen** (none at 35 s), eMMC broken with the pen appearing at 9 s (fallback finds it at
  9 s, USB cap applied), no eMMC with the pen at 25 s (pen at 25 s), nothing at all (none at 45 s), and all
  mounts read-only. Plus checks of patches 0024/0025, 0020/0023 unchanged since `f44f56d`, config and images.
  Adapted older tests: `test_test17` (order is now `emmc pen` / `pen`; the patch count is checked as a prefix;
  the name check uses the test-17 config file) and `test_test11` (os-release now says `PWREN on, CMD0 …`).
* QEMU `virt` (`tools/qemu-smoke.sh`, same tree + initramfs; QEMU has no eMMC and no USB):
  * `noroot`: `no pen drive: no USB disk at all after 5 s`, `no eMMC root … after 10 s`, `root order: pen`,
    `eMMC root not usable: waiting for the pen drive up to 30 s`, `no pen drive … after the 30 s fallback wait`,
    `NO root filesystem found` + diagnosis, rescue shell, kernel checks: **PASS**
  * `fsckstop` (pen root with errors): pen found at once, `e2fsck left errors, not used`, no usable root: **PASS**
  * `debian` on the disk with `/rk3188-boot-from-pen`: `override … found`, order `pen`, 32 KiB cap, fsck 0,
    switch, systemd running, no failed units: **PASS**
  * The first run used `--tag kiui-test18` by mistake. The QEMU config pins the release to
    `-kiui-test8-qemu`, so only the release-name check failed; it was re-run with the default tag
    (`console-t18-*-2.log`, both PASS).
