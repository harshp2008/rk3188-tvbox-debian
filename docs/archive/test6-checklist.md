# Test 6 checklist (copy and paste, top to bottom)

Every command is labelled **[LAPTOP]** (type it in a terminal on your laptop)
or **[BOX]** (type it on the box's Debian prompt, see step 1). If a command
has no label, do not run it.

Words used here:

* **Box** = the RK3188 TV box. **Laptop** = this computer.
* **Serial** = a cable that carries the box's text console to your laptop.
  It is the only view you have while the box boots.
* **Flash** = write a new kernel image into the box's internal storage.
* **Loader mode** = a special state of the box (power on while holding the
  reset button) where the laptop can read and write its storage over USB.
* **Rollback** = putting the old (test 5) kernel back.
* **sha256** = a fingerprint of a file; if two fingerprints match, the files
  are identical.

Stop rules: whenever a step says **STOP**, do not run later steps. Paste
what you saw back to me (step 7).

Facts I could not find in the notes (check them, they are marked **[CHECK]**):
the exact way you logged into the box over the network in test 5. The notes
only show the serial console (automatic root login) and `ssh root@192.168.1.11`
in the test plans. Serial always works, so this list uses serial for every
[BOX] command and ssh only as an optional extra.

---

## 0. What you need on your desk

| item | what it is for |
|---|---|
| the box + its power supply | the thing under test |
| laptop | runs every [LAPTOP] command; shows the serial text |
| **serial adapter on header CN1** (the small pin header on the box board), plugged into a laptop USB port | the box's console text (115200 baud). Shows up as `/dev/ttyUSB0` (the notes' name; **[CHECK]** with `ls /dev/ttyUSB*`). Also lets you type [BOX] commands |
| **micro-USB cable from the laptop to the box's OTG port** | flashing (loader mode) |
| **pen drive in the box's USB-A port** | the Debian system the box runs. **Do not unplug or reformat it.** This checklist never writes to it except one scratch file in step 5d |
| **Ethernet cable from the box to your router** | Ethernet tests (step 5b) and DHCP |
| a pointed tool or finger for the **reset button** on the box | to enter loader mode |
| repository `~/rk3188-box` on the laptop | holds the images and tools |

Not needed: no SSH key, no extra adapter. Do not touch the pen drive's
contents from the laptop.

On the laptop, open a terminal and go to the repository once (every
[LAPTOP] command below assumes this):

```bash
cd ~/rk3188-box
```

Check the tools exist (should print a path and a file listing):

```bash
which rkflashtool; ls -l out/test6/plan-b/boot-planB-uart2.img out/test5/plan-b/boot-planB-uart2.img
```

---

## 1. How to connect, and where to type

You need **two laptop terminal windows**:

* **Window A (serial viewer + log).** Shows the box console and saves
  everything. Start it **before** powering the box; leave it open for the
  whole test. **[LAPTOP]**

  ```bash
  stty -F /dev/ttyUSB0 115200 raw -echo
  ```

  ```bash
  cat /dev/ttyUSB0 | tee data/serial-test8-test6kernel-uart2.log
  ```

  (If the first command says "No such file", run `ls /dev/ttyUSB*` and use
  the name it shows. Text before `DDR Version 1.04 20130517` is junk; ignore it.)

  This window only **shows** the box; you cannot type into the box through
  `cat`. To type, use window B.

* **Window B (typing into the box).** **[LAPTOP]**, it opens the serial
  console as a keyboard. Close window A's `cat` first if both fight for the
  port (two programs on one port steal each other's text); easiest is to use
  **one** window with picocom, which both shows, types and logs:

  ```bash
  picocom -b 115200 --logfile data/serial-test8-test6kernel-uart2.log /dev/ttyUSB0
  ```

  Use **picocom instead of Window A's `cat`** once Debian is up. To start
  picocom you must first stop the `cat` (Ctrl+C), which loses nothing: the
  log file keeps going when picocom reopens with `--logfile` (it appends).
  Leave picocom: press Ctrl+A then Ctrl+X.

  Simplest safe plan: use `cat | tee` for steps 3-4 (flash and first boot, you
  only watch), then press Ctrl+C and start picocom for steps 5-6 (you type).

Where [BOX] commands go: into the picocom window, at the prompt
`-bash-5.2#`. The box logs you in as root automatically on the serial console.
No password.

Optional, only if you prefer ssh **[CHECK]**: **[LAPTOP]** `ssh root@192.168.1.11`
(address from DHCP; on the box `ip -br a` shows it). In test 5 ssh over
Ethernet stalled; that is one of the things test 6 is hunting, so do not rely
on it. Serial is the reliable way.

---

## 2. Step 0 of the plan: kuser line (box still runs test 5)

The box must still be running **test 5** and showing `rk3188-box login:` /
a root prompt in window B. If it is off, power it on and wait about a minute.

**[BOX]**

```bash
dmesg | grep -i kuser | tee /root/t6-step0.txt
```

Good: one line like `<some-name>: CONFIG_KUSER_HELPERS disabled at 0xffff0ffc`.
That `<some-name>` is the program that needs the missing feature. No line
at all is also fine (write that down).

**[BOX]**

```bash
journalctl -b -u unattended-upgrades --no-pager | tail -n 30 | tee -a /root/t6-step0.txt
```

Where it is saved: on the box in `/root/t6-step0.txt` **and** in the serial log
on the laptop (everything on screen is in `data/serial-test8-test6kernel-uart2.log`).
Rebooting in step 4 keeps `/root` (it is on the pen drive), so you can read it
back in step 7.

Now shut the box down cleanly so you can flash:

**[BOX]**

```bash
poweroff
```

Wait until the serial text stops (about 10 seconds), then unplug the box's
power.

---

## 3. Flash test 6

### 3.0 Check the image on the laptop (nothing touches the box yet)

**[LAPTOP]**

```bash
python3 tools/rkimg.py verify-android out/test6/plan-b/boot-planB-uart2.img
```

Success: a line starting `OK` and containing
`rockchip id ede939608826f8628eeab57560fd2c57100f12e0`. Anything else:
**STOP.**

**[LAPTOP]**

```bash
sha256sum out/test6/plan-b/boot-planB-uart2.img
```

Must start with `544ac057` and end with `2a47`
(full: `544ac057d6253db4d17262be4d66934318b2beb7fc063fed337153ac05592a47`).
Different: **STOP.**

### 3.1 Enter loader mode

1. Power is unplugged. Plug the **micro-USB cable** (laptop -> OTG port).
2. **Hold the reset button**, plug in power, keep holding for about 3 seconds,
   then release.
3. **[LAPTOP]**

   ```bash
   lsusb | grep 2207
   ```

   Success: a line containing `2207:310b`. Nothing: unplug power, try again
   (button held *while* powering on). Still nothing after 3 tries: **STOP**.

(Only the commands `rkflashtool r`, `w` and `b` are ever used. Never use `e`,
`P`, or anything about loader/IDB. `w` writes, `r` only reads.)

### 3.2 Save what is there now (read-only)

**[LAPTOP]**

```bash
rkflashtool r 0x8000 0x8000 > build/pre-test6-boot.img
```

Success: it prints some progress lines and ends with no error; the file is
16 MiB: `ls -l build/pre-test6-boot.img` should show `16777216`.

**[LAPTOP]**

```bash
sha256sum build/pre-test6-boot.img
```

Must start `b9c67381` and end `3175` (that is test 5). Different: **STOP**,
do not write; send me the number.

### 3.3 Write test 6

**[LAPTOP]**

```bash
rkflashtool w 0x8000 0x8000 < out/test6/plan-b/boot-planB-uart2.img
```

Success: progress lines, no error, returns to the prompt (takes under a
minute). An error or the box disappearing from `lsusb`: do 3.1 again and
repeat 3.3.

### 3.4 Read it back and compare

**[LAPTOP]**

```bash
rkflashtool r 0x8000 0x8000 > build/rb-test6-after.img
```

**[LAPTOP]**

```bash
sha256sum build/rb-test6-after.img out/test6/plan-b/boot-planB-uart2.img
```

Both lines must start `544ac057` and end `2a47`. If they differ: write
again (3.3) and re-check; if still different, go to step 6 (rollback).

### 3.5 Start the log, then boot

Window A (`cat | tee`) must be running now (step 1). Then **[LAPTOP]**:

```bash
rkflashtool b
```

Success: the command returns; the box restarts and text starts scrolling
in window A.

---

## 4. First boot

Wait up to **2 minutes** (about 1 minute normally) until you see
`rk3188-box login: root (automatic login)` and a `#` prompt. You may need to
press ENTER once.

Things that should appear in window A, in this order (search the log with
`grep` if you miss them, command at the end of this step):

1. `Boot ver: 2013-11-21#1.28` and `Starting kernel...` and **no**
   `SHA ERROR!`.
2. `Linux version 6.18.66-kiui-test6`.
3. `dwc2 101c0000.usb: host FIFOs rx 292, np-tx 256, p-tx 256 of 824 words`
   and a second line `host FIFO layout from driver; GHWCFG3 ...`.
4. **No** line `rockchip-usb-phy ... failed to create PHY`.
5. `rockchip_emac 10204000.ethernet: GRF_IO_CON3 xxxxxxxx -> yyyyyyyy`.
6. `[init] debug kit for Debian: /run/rk3188/bin`.
7. `[init] usb cap: sda max_sectors_kb 120 -> 32`, `[init] fsck: ... exit 0`.
8. `Debian GNU/Linux 13 rk3188-box ttyS2` and the `#` prompt.

Bad, and what to do:

* `SHA ERROR!` -> the box restores Android by itself. **STOP**, send the log.
* Nothing at all after the loader banner for 2 minutes, or `Kernel panic`:
  **STOP**, go to step 6 (rollback), send the log.
* `RK310B` banner repeating over and over: power-cycle (unplug 10 s, replug).
  If it comes back once, continue; if it loops again, step 6.
* Boots into a `#` prompt that is not Debian (`[init] ... stay in the
  initramfs`, or fsck errors): **STOP**, send the log. Do not run the tests.
* No USB disk (`sda` missing): **STOP**, send the log.

Now switch to typing. In window A press **Ctrl+C**, then **[LAPTOP]**:

```bash
picocom -b 115200 --logfile data/serial-test8-test6kernel-uart2.log /dev/ttyUSB0
```

Press ENTER for a prompt. Then, once, **[BOX]**:

```bash
export PATH=/run/rk3188/bin:$PATH BOX_IF=end0
```

(This makes the tools `diag`, `mii`, `kuser-check` usable. It is needed again
after every reboot.) **[BOX]** quick look:

```bash
uname -r; dmesg | grep -E 'host FIFO|GRF_IO_CON3'
```

Must show `6.18.66-kiui-test6` and the FIFO / GRF lines. Send me those
lines (step 7 collects them).

---

## 5. The tests, in order

Do them in this order. Each sub-step says good, bad and when to **STOP**.
Everything not marked "only if earlier steps were clean" can be run now.

### 5a. kuser helpers (quick, read-only)

**[BOX]**

```bash
kuser-check; dmesg | grep -i kuser; systemctl --failed --no-legend
```

Good: `kuser helpers: version 0x00000003 ... - OK` (3 or higher), no
`KUSER_HELPERS disabled` line, no failed units.
Bad: a `disabled` line or a failed unit: not a stop, just note it.

**[BOX]**

```bash
systemctl status unattended-upgrades --no-pager; journalctl -b -u unattended-upgrades --no-pager | tail -n 30
```

Good: `active`/`exited`/no error. Bad: `failed`: note it, continue.

### 5b. USB read-only test (reading only; nothing is written)

This reads the pen drive hard with bigger requests than the safe default.
Test 4 failed within seconds doing this. **[BOX]**

```bash
cat /sys/block/sda/queue/max_sectors_kb /sys/block/sda/queue/max_hw_sectors_kb; cat /sys/block/sda/stat
```

Expect `32` then a larger number. **[BOX]**

```bash
echo 120 > /sys/block/sda/queue/max_sectors_kb
```

**[BOX]** (3 x 4 GiB; takes a few minutes; progress prints)

```bash
for i in 1 2 3; do dd if=/dev/sda of=/dev/null bs=1M count=4096 iflag=direct status=progress; done; cat /sys/block/sda/stat
```

**[BOX]**

```bash
dmesg | grep -E 'reset high-speed|I/O error|EXT4-fs error' | tail -n 20
```

Good: all three `dd` runs finish with `4294967296 bytes ... copied`, and the
last command prints **nothing**.
Bad: `reset high-speed USB device`, `I/O error`, or `dd` fails.
**STOP the USB tests**: immediately **[BOX]**

```bash
echo 32 > /sys/block/sda/queue/max_sectors_kb
```

then skip 5d (write test) and continue with 5c. Mark "USB read FAILED" for
step 7.

### 5c. Ethernet ping sweep

Needs the Ethernet cable plugged in. You need the box's address.
**[BOX]**

```bash
ip -br a
```

Look for `end0 ... UP ... 192.168.x.y/24`. Write the address down (the plan
used `192.168.1.11`). No address: **STOP Ethernet tests** (skip to 5d/5e) and
note it.

First take a snapshot on the box. **[BOX]**

```bash
diag eth > /root/t6-eth-1.txt 2>&1; mii -i end0 page7 >> /root/t6-eth-1.txt 2>&1; diag boot >> /root/t6-eth-1.txt 2>&1; ethtool -S end0 | grep -E '_ok_|_err_|tx_bd|cross|unaligned' > /root/t6-eth-before.txt
```

(Runs a few seconds; no output is normal.)

Now a **new laptop terminal, window C**, **[LAPTOP]** (put the box address in
`BOX`, replace the example):

```bash
cd ~/rk3188-box; BOX=192.168.1.11; ping -c 3 $BOX
```

Good: 3 replies. Bad: no replies: check cable/address; if still none,
**STOP the Ethernet tests**.

**[LAPTOP]** the sweep (about 1 minute; saves to a file):

```bash
for s in 56 200 400 600 800 900 950 1000 1050 1100 1200 1300 1400 1472; do printf '%5s ' $s; ping -c 10 -i 0.2 -W 1 -q -M do -s $s $BOX | grep -o '[0-9]* received'; done | tee build/t6-sweep.txt
```

Reading it: each line is `<size> <N> received`. **Good: every line says
`10 received`.** Bad: lines below 10, especially for big sizes (test 5 lost
large frames). Bad is **not** a stop: it is exactly the data I need. Do not
retry to "fix" it.

Then on the box, afterwards. **[BOX]**

```bash
ethtool -S end0 | grep -E '_ok_|_err_|tx_bd|cross|unaligned' > /root/t6-eth-after.txt; diff /root/t6-eth-before.txt /root/t6-eth-after.txt | head -n 40
```

(The diff shows which counters grew; just paste it back.)

If the sweep shows a clear cut (small sizes pass, bigger ones fail), find the
exact size. **[LAPTOP]** (edit `lo` = last good size, `hi` = first bad):

```bash
lo=900; hi=1100; while [ $((hi - lo)) -gt 1 ]; do m=$(((lo + hi) / 2)); if ping -c 5 -i 0.2 -W 1 -q -M do -s $m $BOX | grep -q ' 5 received'; then lo=$m; else hi=$m; fi; done; echo "largest good payload $lo, first bad $hi" | tee build/t6-bisect.txt
```

(Only run this if your sweep had a clear good/bad split between two sizes.)

The two switches (A/B tests, **[BOX]**, change run-time settings only, undone by
a reboot). Run the sweep again on the laptop after each:

**[BOX]**

```bash
ethtool --set-priv-flags end0 vendor-io-con3 off; dmesg | tail -n 1
```

**[LAPTOP]** the same sweep, saving to a different file:

```bash
for s in 56 600 1000 1100 1200 1400 1472; do printf '%5s ' $s; ping -c 10 -i 0.2 -W 1 -q -M do -s $s $BOX | grep -o '[0-9]* received'; done | tee build/t6-sweep-iocon3-off.txt
```

**[BOX]**

```bash
ethtool --set-priv-flags end0 vendor-io-con3 on tx-bounce on; dmesg | tail -n 1
```

**[LAPTOP]**

```bash
for s in 56 600 1000 1100 1200 1400 1472; do printf '%5s ' $s; ping -c 10 -i 0.2 -W 1 -q -M do -s $s $BOX | grep -o '[0-9]* received'; done | tee build/t6-sweep-bounce-on.txt
```

**[BOX]** put everything back:

```bash
ethtool --set-priv-flags end0 vendor-io-con3 on tx-bounce off
```

Good/bad: there is no pass/fail here; I compare the three sweep files. Just
record what each says.

### 5d. USB write test (2 GiB): **only if earlier steps were clean**

Run only if **5b was clean** (no resets/errors). It writes one 2 GiB scratch
file onto the pen drive and removes it afterwards. The 120 KiB request size
from 5b must still be set (it is, unless you rebooted). **[BOX]**

```bash
cat /sys/block/sda/queue/max_sectors_kb
```

Must say `120`; if it says 32, run `echo 120 > /sys/block/sda/queue/max_sectors_kb`
first. Then **[BOX]** (several minutes):

```bash
dd if=/dev/urandom of=/root/t6-pattern bs=1M count=64 && for i in $(seq 32); do cat /root/t6-pattern; done > /root/t6-big && sync && sha256sum /root/t6-big | tee /root/t6-sum1.txt
```

**[BOX]**

```bash
echo 3 > /proc/sys/vm/drop_caches; sha256sum /root/t6-big | tee /root/t6-sum2.txt; dmesg | grep -E 'reset high-speed|I/O error|EXT4-fs error' | tail
```

Good: the two sums (`/root/t6-sum1.txt` and `/root/t6-sum2.txt`) are the
same and the `dmesg` line prints nothing.
Bad: sums differ, any dmesg line, or `Remounting filesystem read-only`.
**STOP all further tests**, and **do not reboot variants**; send everything
(step 7). If the filesystem went read-only, a normal reboot is safe: the
boot repairs it.

Clean up either way. **[BOX]**

```bash
rm /root/t6-big /root/t6-pattern; echo 32 > /sys/block/sda/queue/max_sectors_kb
```

### 5e. Reboot tests: **only if earlier steps were clean**

"Clean" = 5b and 5d (if you ran it) had no errors. These are last because a
failed reboot needs a power cycle (unplug 10 s, replug).

Before each reboot, in the picocom window **[BOX]**:

```bash
diag boot
```

(shows the registers; it prints to the serial log, which is saved).

**Variant 1: normal `reboot`.** **[BOX]**

```bash
reboot
```

Good: a line `rk3188 restart: mode 1, GRF_SOC_CON0 ..., PMU_SYS_REG0 ...`,
then **one** `RK310B ... DDR Version` banner, then the loader and kernel and
the login prompt again. Bad: `RK310B` repeating without ever booting. If bad:
unplug power 10 s, plug in, wait for the login prompt. That proves the
power-cycle path works. **Copy the `rk3188 restart` line every time.**

After every reboot, type again **[BOX]**: `export PATH=/run/rk3188/bin:$PATH BOX_IF=end0`

If variant 1 came back, you may try the others (one per boot, in this order).
If it looped, you still may try variant 2 after the power cycle:

**Variant 2.** **[BOX]**

```bash
echo 3 > /sys/module/clk_rk3188/parameters/restart_mode; reboot
```

**Variant 3.** **[BOX]** (after the box came back)

```bash
echo 2 > /sys/module/clk_rk3188/parameters/restart_mode; reboot
```

**Variant 4: `reboot -f`** (your original failing case). **[BOX]**

```bash
reboot -f
```

Good/bad: the same as variant 1. After each bad one, power cycle and note
which variants came back. **STOP rule:** two power cycles needed in a row
and you are tired of it: stop, write down which variants worked, go to step 7.
The box is not damaged by a reboot loop.

Skip the "reboot into loader mode" experiment (plan 5b), the plan marks it
unproven, and a wrong result means unplugging cables again. Only if you
want it, say so and I will give a separate list.

---

## 6. Roll back to test 5 (if anything goes wrong)

The reset button always works, even if test 6 hangs.

1. Power unplugged. Micro-USB cable laptop -> OTG port. Hold reset, plug in
   power, release after 3 s. **[LAPTOP]**

   ```bash
   lsusb | grep 2207
   ```

   Must show `2207:310b`.

2. **[LAPTOP]** write the test-5 image:

   ```bash
   rkflashtool w 0x8000 0x8000 < out/test5/plan-b/boot-planB-uart2.img
   ```

3. **[LAPTOP]** read back and check:

   ```bash
   rkflashtool r 0x8000 0x8000 > build/rb-test5-restored.img
   ```

   ```bash
   sha256sum build/rb-test5-restored.img
   ```

   Must start `b9c67381` and end `3175`.

4. **[LAPTOP]** boot it:

   ```bash
   rkflashtool b
   ```

If even this does not work, go back to Android instead (same steps, other
file):

```bash
rkflashtool w 0x8000 0x8000 < out/plan-b/ORIGINAL-boot.img
```

```bash
rkflashtool r 0x8000 0x8000 > build/rb-boot-restored.img; sha256sum build/rb-boot-restored.img
```

Must start `c43cb88a` and end `b856`; then `rkflashtool b`.

The pen drive needs no rollback: only the 5d scratch file (removed in 5d)
and a possible automatic filesystem repair at boot.

---

## 7. What to send back

The serial log `data/serial-test8-test6kernel-uart2.log` already contains
every command and its output from steps 2-5 (picocom logs it). Collect the
rest into one file.

**[BOX]** (type into the picocom window after the tests; skip lines that
fail because the file does not exist):

```bash
cd /root; for f in t6-step0.txt t6-eth-1.txt t6-eth-before.txt t6-eth-after.txt t6-sum1.txt t6-sum2.txt; do echo "=== $f"; cat $f 2>&1; done; echo "=== kernel"; uname -r; dmesg | grep -E 'host FIFO|GRF_IO_CON3|rk3188 restart|kuser|reset high-speed|I/O error'
```

(Everything prints to the screen and into the serial log. If it scrolls too
fast it is still saved in the log.)

**[LAPTOP]** (new terminal; closes picocom first with Ctrl+A Ctrl+X). This
puts every laptop-side result and a note into one file:

```bash
cd ~/rk3188-box; { echo "### test 6 results $(date)"; echo "### image check"; sha256sum build/rb-test6-after.img build/pre-test6-boot.img; echo "### sweep"; cat build/t6-sweep.txt; echo "### bisect"; cat build/t6-bisect.txt; echo "### iocon3 off"; cat build/t6-sweep-iocon3-off.txt; echo "### bounce on"; cat build/t6-sweep-bounce-on.txt; } > build/t6-results.txt 2>&1; wc -l build/t6-results.txt
```

(Missing files just print an error line inside the results file; that is
fine.)

Then send me these two files (paste, or tell me they are ready):

1. `data/serial-test8-test6kernel-uart2.log` (the whole serial log)
2. `build/t6-results.txt`

And write one sentence for each: which steps you did, which you skipped, what
you saw that looked wrong (for example "ping 1100 lost everything", "reboot
looped, power cycle fixed it").
