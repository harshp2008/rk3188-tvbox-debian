# Experiment: test 18, boot with the pen drive unplugged (no flash)

**Result: PASS (steps 1–4).** Without the pen drive the initramfs gives up on it after 5 s and boots the eMMC
root. Step 5 (plug the pen drive back in, override check) is still open: it needs the user.

| | |
|---|---|
| Date | 2026-12-03, ≈ 10:10–10:20 IST |
| Box | test 18 (`d5991a68…ebfc`), root `/dev/mmcblk1p10` |
| Serial | `data/serial-test21-test18kernel-uart2.log` |

| step | result |
|---|---|
| 1. pen drive gone | no `/dev/sd*`; `lsusb`: only the root hub, the internal hub 1a40:0101 and the Wi-Fi 0bda:0179; dmesg `usb 1-1.3: USB disconnect` at 971 s |
| 2. plain `systemctl reboot` | serial: `[init] root: no pen drive: no USB disk at all after 5 s (unplugged)`, eMMC root, `root order: emmc pen`; 1 ROM frame; Debian `running` |
| boot time | `systemd-analyze` **20.5 s kernel + 10.6 s userspace = 31.1 s**, against **15.8 + 10.3 = 26.1 s** with the pen drive plugged in (test 18 first boot): +4.7 s, the 5 s look. Test 17 would have spent 30 s here. ssh answered **52 s** after the `systemctl reboot` command (includes shutdown, ROM, loader) |
| 3. `reboot loader` | 2207:310b after ≈ 35 s, `rkflashtool b` → back on test 18, eMMC root |
| 4. protected areas | loader area `32148783…`, misc `bb9f8df6…`, backup `1496cd6e…`, system `1c3764e5…` = backup; boot `d5991a68…` = test 18; dmesg 0 refusals / mmc errors / I/O errors |
| 5. pen drive back + override | **open** (needs the drive plugged in) |

All six reboots in this log came back on 1 ROM frame.
