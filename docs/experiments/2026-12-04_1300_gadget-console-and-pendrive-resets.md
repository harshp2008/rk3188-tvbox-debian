# Experiment: gadget console (ttyGS0) shutdown stall fixed; pen drive USB resets explained

**Result: A PASS. B explained; no build needed for A, a build is proposed for B (not built).**

A. The ttyGS0 stall was two kernel waits on the USB gadget's undrained TX queue (laptop not
reading `/dev/ttyACM0`), not just "bash ignores SIGTERM". Fixed in userspace with a helper unit,
two systemd drop-ins and a small perl script: at shutdown the helper soft-disconnects the USB
device controller first (u_serial then never waits), then ends the session. Shutdown
("System is rebooting" → journald stopped) **4.4–6.8 s** (was ≈ 21 s with a live ttyGS0 session,
110 s in the original stall); `systemctl reboot` → reset **7–12 s**; 1 ROM frame and M2 `CD 1`
on all 7 fixed reboots; `reboot loader` → 2207:310b in 9.9 / 12.9 s.

B. The pen drive is healthy and its resets are rare, recovered and harmless with the 32 KiB cap:
under ≈ 12 GiB of read-only stress (≈ 380,000 32-KiB requests) it had **2 USB resets, 0 failed
reads, identical CRCs on re-read**; the eMMC under the same load had 0 events. Most resets happen
in the first milliseconds after the drive is enumerated (SCSI probe), in ≈ 1 of 3 recent boots.
Best explanation: the SanDisk 3.2Gen1's USB 2.0 path behind the on-board FE1.1s hub and the dwc2
host occasionally fails a bulk transfer, usb-storage resets the device, the command is retried;
only fail-fast (readahead) reads surface as "I/O error". Not load-driven, not data damage.
Cheapest next step: a different drive (a plain USB 2.0 stick) in the same socket, no build.

| | |
|---|---|
| Date | 2026-12-03, ≈ 17:40–19:30 IST |
| Box | test 20 (`6bba3d04…6cc6`), root `/dev/mmcblk1p10` (emmcroot), pen drive plugged in, no override file; same at the end |
| Serial | `data/serial-test25-ttygs0-pendrive-uart2.log` (+ `.ts.log`: the same lines with laptop wall-clock times); the previous recorder (test 24) was stopped first |
| Written on the box | emmcroot only: 4 files (below). Nothing else on the eMMC, nothing on the pen drive (kernel read-only flag set on `/dev/sda` during the read tests) |
| Flashed | nothing |
| Revert point | tag `pre-publish-merge`; for the box: remove the 4 files and `systemctl daemon-reload` |

## A. Gadget console shutdown stall

### Where the getty comes from

Debian's `serial-getty@.service` (systemd 257), started for ttyGS0 by `rk3188-firstboot`
(`systemctl enable serial-getty@ttyGS0`), plus the repo's
`rootfs/overlay/etc/systemd/system/serial-getty@.service.d/10-rk3188-autologin.conf` (agetty
`--autologin root`). The unit already has `SendSIGHUP=yes`. The login shell does not run in the
getty's cgroup but in a logind session scope (`session-cN.scope`, class `user-early`).

### What actually happens (live on the box, test 20)

1. **The queue.** ttyGS0 is u_serial (USB ACM gadget). When the laptop does not have
   `/dev/ttyACM0` open, the host never polls the IN endpoint, so whatever the box writes stays in
   the gadget's 8 KiB kfifo. `TIOCOUTQ` on ttyGS0 read 19–3,649 bytes during the tests. After every
   boot the laptop's ModemManager probes the new ACM port once, which drains it; any later output
   (a prompt, a command's output after the laptop closed the port) stays queued.
2. **SIGHUP hangs bash.** bash ignores SIGTERM (normal). On SIGHUP, readline restores the terminal
   with `tcsetattr(TCSADRAIN)`, which waits for that queue: bash sat in `set_termios`
   (`/proc/PID/wchan`) indefinitely; as soon as the laptop opened ttyACM0 and read, it exited.
   Reproduced on demand. At shutdown that is systemd's 90 s stop timeout, then SIGKILL: boot −15 of
   the journal (the 149 s reboot) shows `serial-getty@ttyGS0.service: State 'stop-sigterm' timed out`
   84.8 s after the stop began, then `session-c1.scope … Killing process 404 (bash)`.
3. **The 15 s close.** u_serial's `gs_close()` waits up to `GS_CLOSE_TIMEOUT` (15 s) for the queue
   on the **last** close, and u_serial has no `flush_buffer` op, so `TCOFLUSH` does nothing
   (tested: 64 → 64 bytes). bash is the session leader of ttyGS0, so its exit vhangups the tty,
   which runs the driver close for every open file, i.e. that last close happens inside the exiting
   bash, where the wait cannot be interrupted. Same for a new getty's pre-exec tty reset and for
   `login`'s own vhangup (both seen in `gs_close` for 15 s each after a getty restart).
   The journal shows this 15 s hole in **every** shutdown with a live ttyGS0 session since the
   eMMC root (boots −30…−16: 20.5–22 s, biggest gap 14.7–15.9 s), while the shutdowns where the
   session had been killed by hand first took 4.4–6.7 s (boots −14…−6).
4. When the gadget is disconnected (`gserial_disconnect()`: `port_usb = NULL`) neither wait
   happens: tested live over Ethernet, `disconnect` → queue 0, bash gone on SIGHUP, getty stop
   0.38 s; `connect` → re-enumerated, usb0 and the console back.

### Fix (userspace, no kernel change)

| file (repo: `rootfs/overlay/…`; box: same path) | what |
|---|---|
| `etc/systemd/system/rk3188-ttyGS0-hangup.service` | oneshot, `RemainAfterExit`, `PartOf=`+`After=serial-getty@ttyGS0.service` (so it is stopped first), **no tty** (`StandardInput=null`), `ExecStop=/usr/local/sbin/rk3188-tty-hangup ttyGS0`, `TimeoutStopSec=10s` |
| `etc/systemd/system/serial-getty@ttyGS0.service.d/20-rk3188-stop-session.conf` | `Wants=` the helper; `TimeoutStopSec=10s` as a backstop (was 90 s) |
| `etc/systemd/system/session-.scope.d/20-rk3188-ttyGS0-order.conf` | `Before=rk3188-ttyGS0-hangup.service` on every login scope: at shutdown the scopes are stopped only after the helper (otherwise the scope's own SIGHUP reaches bash first and the 15 s close happens anyway; seen in 2 runs) |
| `usr/local/sbin/rk3188-tty-hangup` (perl; perl-base is Essential) | at shutdown (`systemctl is-system-running` = `stopping`): soft-disconnect every configfs gadget's UDC (`/sys/class/udc/<udc>/soft_connect`); then SIGHUP everything with ttyGS0 as controlling tty, SIGKILL what is left after 0.5 s, wait for `login`. Outside shutdown (getty restart; USB stays up): holds its own `O_NOCTTY` fd so bash/login are not the last closer, and closes it with a 0.3 s alarm armed, which interrupts u_serial's wait (interruptible in a live process); the open itself is guarded by a 0.5 s alarm (the tty lock can be held by a concurrent close) |

Dead ends on the way (kept here so nobody repeats them): an `ExecStop=` in the getty drop-in
runs with the getty's `StandardInput=tty` on the same stuck tty (it hung 10 s and would have
signalled itself with `pkill -t`); `TCOFLUSH` (no `flush_buffer` in u_serial); holding an fd
alone (the session leader's vhangup closes it too).

Where it lives: `rootfs/overlay/` (a rootfs rebuild copies it; `tools/build-rootfs.sh` now also
sets owner/mode of the script), `tools/box-install-ttygs0-stop.sh` installs the same 4 files on a
running box over ssh and checks the hashes (used for emmcroot here), `tests/test_initramfs_rootfs.py`
`test_ttygs0_stop`. **Not on the pen drive's rescue root** (no writes to it by instruction):
booted from the pen drive, a ttyGS0 session can still stall a reboot; kill it by hand there
(`systemctl stop serial-getty@ttyGS0; pkill -KILL -t ttyGS0`) until the pen drive is rebuilt.

### Verification (no session killed by hand)

`rb.sh`-style runs from the laptop: `ssh root@192.168.7.2 systemctl reboot` (or `--reboot-argument=loader`
+ `rkflashtool b`), times from the laptop clock and the timestamped serial log; "shutdown" =
journal of the previous boot, `System is rebooting` → `journald: Received SIGTERM from PID 1`.

| run | ttyGS0 state before | helper | shutdown | cmd → M2 | ROM frames | M2 | ssh back |
|---|---|---|---|---|---|---|---|
| baseline, helper disabled (script not executable) | bash in `set_termios` (stuck) | exec failed | 15.3 s, incl. `stop-sigterm timed out` (10 s backstop; 90 s before) | 19.5 s | 1 | `CD 1` | 56.7 s |
| v1 (no disconnect, no scope order) 1 | settled | "no session" (scope won the race) | 22.5 s | 25.4 s | 1 | `CD 1` | 62.7 s |
| v1 2 | settled | same | 22.1 s | 25.2 s | 1 | `CD 1` | 63.0 s |
| v2 (+ scope order) settled | settled (`do_select`) | ended on SIGHUP, 0.3 s | 20.1 s (15.6 s close) | 24.6 s | 1 | `CD 1` | 60.7 s |
| v2 pending | 2,673 B queued, `set_termios` | SIGKILL, 0.8 s | 21.2 s (15.8 s close) | 25.7 s | 1 | `CD 1` | 59.7 s |
| (v2 again, 2 runs, deploy had failed) | settled / `set_termios` | same | 20.7 / 22.0 s | 22.9 / 26.3 s | 1 / 1 | `CD 1` | 56.6 / 62.7 s |
| **final 1** plain | settled | disconnect + 0.6 s | **5.4 s** | **8.8 s** | 1 | `CD 1` | 42.6 s |
| **final 2** plain | `set_termios` (pending output) | disconnect + 0.45 s | **6.8 s** | **11.6 s** | 1 | `CD 1` | 45.6 s |
| **final 3** plain | laptop holding ttyACM0 open and reading (active use) | disconnect + 0.45 s | **6.8 s** | **10.0 s** | 1 | `CD 1` | 44.6 s |
| **final 4** `reboot loader` | settled | disconnect + 0.5 s | **6.7 s** | **10.4 s** | 2 (loader + `b`) | `CD 1` | 2207:310b at **12.9 s**; ssh 51.7 s |
| **final 5** `reboot loader` | settled | disconnect + 0.4 s | **4.5 s** | **7.2 s** | 2 (loader + `b`) | `CD 1` | 2207:310b at **9.9 s**; ssh 47.7 s |

All runs came back on test 20 with root `/dev/mmcblk1p10`. "≈ 27 s" in the request is roughly the
old "cmd → reset" with the 15 s close inside; the normal shutdown, now that the close is gone, is
4.5–7 s, i.e. the same as the hand-cleaned reboots of the test-20 session. The ssh-back time is now
43–52 s (was 46–63 s). A getty restart (not shutdown) with a stuck session: helper 1.6–2.2 s, unit
restart ≈ 5 s (was 17 s and 37 s with the first ExecStop attempt). Side effect, harmless: at
shutdown the USB network drops ≈ 1 s earlier than before (the ssh session that typed `reboot`
gets its disconnect there instead of a little later).

Still slow, not part of the shutdown: after a getty (re)start with output queued, the new
`(agetty)` and then `login` each spend 15 s in `gs_close` before the shell is up (seen with a
wait-channel sampler). Only a kernel change removes that (see "next steps").

## B. Pen drive USB resets

### 1. Evidence (all logs; nothing written to the drive)

Serial logs (`data/serial-test*.log`, lossy for INFO lines) and the box's persistent journal (82
boots, test 7 → now, wall clock), per boot with the drive attached. All events are on `usb 1-1.3`
(1-1.2 once in test 4, when the drive sat in the other socket).

| period | kernels | boots with sda | boots with a reset | resets | sda read errors | notes |
|---|---|---|---|---|---|---|
| 2026-12-01 | test 4 | 2 | 1 | **73** | **35** + 1 WRITE | 120 KiB requests (`phys_seg` up to 30); ext4 journal aborted. Fixed by the 32 KiB cap (test 5) |
| 12-01 → 12-02 18:22 | test 5–10 (journal from test 7: boots −81…−67) | 15 (+ ≈ 10 in serial only) | 1 (boot −79, test 8) | 1 | 0 | cap in place |
| 12-02 18:22–19:13 | test 11 (−66…−54) | 13 | 4 (boots −65, −64, −63, −54) | 9 | 5 | rapid reboot series |
| 12-02 19:13 → 12-03 05:45 | test 12–19 (−53…−20) | 30 | 2 (−48, −41) | 2 | 0 | |
| 12-03 05:45 → 12:10 | test 20 (−19…−12) | 8 | 1 (−14) | 3 | 2 | the two retried sector-0 reads of the test-20 record (20.5 s at boot, 93.8 s during an 8 MiB read) |
| 12-03 12:23 → 13:16 (this session, journal boot ids in UTC) | test 20 (−11…0) | 12 | 4 (−10, −4, −3, −1) | 7 | 0 | all within 0–40 ms of the drive's attach (probe); + 2 during the stress (boot 0) |
| first-test profile (12-03, root on the pen drive) | test20-firsttest | 1 | (not printed on serial) | ? | 6 | readahead reads during userspace start, 33–42 s and one at 1756 s; system ran normally |

So: since the cap, **22 resets in 78 boots with the drive** (journal, boots −81…0, before the stress
run), 12 boots of 78 affected, recently one in three, with no trend of getting worse inside a boot. Every logged read error has the fail-fast flags
(`flags 0x80700` / `0x84700`: readahead), which SCSI does not retry; the page cache re-reads them.
`hostbyte=0x07` (DID_ERROR) = the command was aborted by the reset. No write error since test 4.

Warm vs cold: VBUS for the hub and the drive is GPIO0_A3 (`vcc_host`, always-on bank), so a warm
reboot never power-cycles them (`2026-12-02_2215_reboot-usb-vbus-check.md`). That made warm
reboots a suspect (events reappear in test 11, the first kernel whose warm reboot worked), but the
serial split does not support it: warm 4 of 41 boots with a reset, cold/other 5 of 38.

### 2. Port, hub, power, workarounds (live, test 20)

* `lsusb -t`: dwc2 host `101c0000.usb` (root port) → `1-1` 1a40:0101 "USB 2.0 Hub" (Terminus
  FE1.1s class, single TT, 4 ports, **self-powered** `bmAttributes 0xe0`, ganged power switching,
  kernel quirk 0x4000 = HUB_SLOW_RESET) → `1-1.1` Realtek 0bda:0179 Wi-Fi (no driver bound,
  declares 500 mA) and `1-1.3` **SanDisk 3.2Gen1 0781:55a9**, bcdUSB 2.10, high-speed, bulk-only,
  **bMaxPower 224 mA**, LPM capability advertised but not used (no `usb2_hardware_lpm` behind the hub).
* Power: hub and drive both on `vcc_host` (5 V, GPIO0_A3). `over_current_count` 0 on all four hub
  ports; no over-current or VBUS messages in any boot. The current itself cannot be measured here.
* Workarounds active: **`/sys/block/sda/queue/max_sectors_kb` = 32** (hw max 120; set by the
  initramfs, `usb cap:`), dwc2 host FIFOs = reset layout (`rx 292, np-tx 256, p-tx 256 of 824`,
  patch 0007), the drive's runtime PM `power/control = on` (no autosuspend). `nr_requests` 1.

### 3./4. Read-only stress: pen drive vs eMMC

`tools/box-read-stress.py` (O_RDONLY + O_DIRECT, 1 MiB or 4 KiB reads, dmesg and SCSI counters per phase;
`/dev/sda` set kernel read-only with `blockdev --setro` for the run, restored to 0 after; on the
eMMC only `emmcroot` = `/dev/mmcblk1p10` was read). Raw output: `data/2026-12-03-pendrive-stress/`.

| phase | pen drive `/dev/sda` | eMMC `emmcroot` |
|---|---|---|
| sequential 4 GiB, 1 MiB O_DIRECT (= 32 × 32 KiB requests each on sda) | 18.6 MiB/s, lat 45 ms med / 488 ms max, **2 resets** (+4.6 and +4.9 min), 0 failed, SCSI `ioerr_cnt` +2 | 16.3 MiB/s, 361 ms max, 0 events |
| random 4 KiB × 20,000 | 3.2 MiB/s, 1.1 ms med, 3 ms max, 0 events | 5.3 MiB/s, 0.6 ms, 0 events |
| random 1 MiB × 2,000 (2 GiB) | 20.5 MiB/s, 61 ms max, 0 events | 18.9 MiB/s, 0 events |
| first GiB again, CRC per MiB | 18.7 MiB/s, 0 events, **1024 / 1024 identical** | 15.5 MiB/s, 0 events, 1021 / 1024 (live root fs: journal/log blocks change between passes) |
| buffered 1 GiB at 2 GiB (page cache, like `dd bs=1M`) | 19.5 MiB/s, 0 events | 21.9 MiB/s, 0 events |
| second run: sequential 4 GiB | 18.7 MiB/s, **0 resets**, 60 ms max | – |
| **total** | **≈ 12.2 GiB, ≈ 381,000 requests, 2 resets (≈ 1 per 6 GiB), 0 failed reads** | ≈ 8.1 GiB, 0 events |

The two resets cost one 488 ms read each; nothing failed (the commands were retried).

### 5. Conclusion

* **Not the data or the media:** no failed read under stress, CRCs identical, eMMC as fast.
* **Not load:** sustained 20 MiB/s random 1 MiB reads gave 0 resets; resets come at idle-ish probe
  time as often as under load. Bigger requests are the one load factor that matters (test 4), and
  the 32 KiB cap removes it.
* **Not over-current** (counters 0); a marginal 5 V is not excluded (cannot measure) but the
  probe-time pattern (drive draws little then) argues against it.
* **Most likely: this drive's USB 2.0 behaviour with the dwc2 host behind the FE1.1s hub**: a
  USB 3.2 drive running in its fallback mode occasionally fails a bulk transfer right after
  attach or under a long stream, dwc2 reports a transaction error, usb-storage resets and retries.
  Same symptom in both sockets (1-1.2 in test 4, 1-1.3 now), so not one port.
* For the rescue role: acceptable. A reset costs ≈ 0.5 s; only readahead reads report errors.
  The open risk is a write in flight during a reset (not seen since the cap; ext4's journal would
  catch it, `e2fsck` runs before mount).

### Proposed next step (cheapest first; nothing built)

1. **Different drive, same socket, no build:** a plain USB 2.0 stick (or another brand) as `sda`,
   10 boots + one 4 GiB read: if the probe resets vanish, it is this drive. Costs a stick and the
   rescue copy on it.
2. Powered USB 2.0 hub between the socket and the drive (separates 5 V from the box's rail).
3. Only if both still reset: **test 21** = test 20 + dwc2 debug for the failing channel (log the
   HCINT halt reason on the transaction error before the reset, rate-limited) to tell a babble /
   transaction error / data toggle problem apart; it changes no behaviour. Not built; would ask
   first.
4. Not recommended: raising the 32 KiB cap (test 4 shows what 120 KiB does; 32 KiB already gives
   18–20 MiB/s, more than the eMMC here), and usb-storage quirks without knowing the failing
   command.
