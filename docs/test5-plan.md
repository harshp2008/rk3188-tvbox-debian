# Test 5 on the box: what to run, what to send back

Image: `out/test5/plan-b/boot-planB-uart2.img` (kernel `6.18.66-kiui-test5`,
sha256 `b9c67381c4510170e19e50a39c44da9190b1db123e8c9b3a9e05979cb35d3175`).
Flashing and rollback: `docs/flash-and-rollback.md`, top section. Built and
checked on the laptop only (QEMU for the init/fsck parts); **nothing in test 5
has run on the box yet.**

Keep the serial capture running the whole time (uart2, 115200) and save it as
`data/serial-test7-test5kernel-uart2.log`. Do the steps in order; each one says
what success looks like and what to copy back. Everything below is read-only
for the pen drive except step 4b (one scratch file in `/root`).

## 1. First boot: USB host port (bug 2)

Just power on and watch the console. Expected lines, in this order:

1. `dwc2 101c0000.usb: host FIFOs rx 512, np-tx 128, p-tx 256 of N words (reset values a/b/c; …)`
   — the new FIFO layout (patch 0004). **Copy this line back**: `N` and the
   reset values are the first hard numbers we have for this controller.
   If it says `exceed N words, using reset values` instead, the controller is
   smaller than the vendor layout and test 5 runs the test-4 layout.
2. No `WARNING: … drivers/reset/core.c:799` in `rockchip_usb_phy_probe`
   (patch 0005; test 4 had two of them).
3. Either `[init] usb: host port up at … s without help` (the PHY reset now
   works and fixed the boot problem), or a series of
   `t=…s before-rebind-N HPRT0=… GRF_SOC_STATUS0=… linestate=… last='…'`
   lines followed by `[init] usb: host port up after rebind N at T s`.
   The loop keeps going until uptime 180 s; ENTER stops it.
4. `[init] usb cap: sda max_sectors_kb 120 -> 32`, then
   `[init] fsck: e2fsck -p /dev/sda (not mounted yet) ...` and
   `[init] fsck: exit 0 (clean) in … s` (bug 4).

**Send back:** the whole boot log up to the Debian login, and

```bash
cat /run/rk3188/usb-host.log
```

Then reboot twice more (once with `reboot`, once by unplugging power for
10 s) and note for each boot the line `host port up … at T s` (or "without
help"). Three values of T tell us whether the early failures are tied to time
since power-on, to the PMIC, or to the rebind itself.

## 2. Root filesystem check (bug 4)

In Debian (serial console or ssh):

```bash
systemctl status systemd-fsck-root.service --no-pager
```

Expected: `Condition: start condition unmet … ConditionPathExists=!/run/rk3188/fsck-root-done`
(the initramfs already checked it). Also:

```bash
cat /run/rk3188/fsck.log
```

```bash
journalctl -b --no-pager | grep -i -c 'resource busy'
```

The last one must print `0` (test 4: `fsck.ext4: Device or resource busy`).

## 3. Ethernet (bug 3)

Note first: Debian renames `eth0` to `end0`. Your pen drive already has
`Name=eth0 end0` (you fixed it by hand); new images get it from the overlay.

On the box:

```bash
ethtool -S end0; ip -s link show end0; nstat -az TcpInCsumErrors TcpRetransSegs TcpInErrs IpInHdrErrors
```

From the laptop (replace the address if DHCP gave another one):

```bash
for s in 56 500 1000 1400 1472; do ping -c 20 -q -M do -s $s 192.168.1.11 | tail -n 2; done
```

This is the key measurement: if small pings pass and the large ones lose
packets, frames above some size are lost or corrupted on the wire (that would
explain "SYN works, data does not"). Then:

```bash
ssh -vvv root@192.168.1.11 true
```

If ssh stalls again, leave it stalled for 30 s, then on the box:

```bash
ss -tni; ethtool -S end0; dmesg | grep -i -E 'emac|end0|timeout' | tail -n 20; nstat -az TcpInCsumErrors TcpRetransSegs
```

`tx_timeout_restarts` > 0 or a `TX timeout #… restarting EMAC` line in dmesg
means the TX ring really hung and patch 0006 recovered it. (Counter notes:
`stall_restarts` counts every EMAC restart, the RX-stall ones and the
TX-timeout ones; `tx_repolls` grows during any normal transmit and only
matters if it grows while nothing is being sent; `tx_in_flight` should be 0
when the link is idle.) `TcpInCsumErrors`
growing means received frames arrive corrupted. A laptop-side capture
settles which direction loses data (run it yourself on the laptop, it needs
your sudo; the interface name is the laptop's LAN interface):

```bash
sudo tcpdump -ni <laptop-lan-if> -s 200 -w build/ssh-test5.pcap host 192.168.1.11
```

If ssh works, measure throughput (install once: `apt install iperf3`):

```bash
iperf3 -s
```

and on the laptop, both directions, 60 s each:

```bash
iperf3 -c 192.168.1.11 -t 60
```

```bash
iperf3 -c 192.168.1.11 -t 60 -R
```

**Send back:** all outputs above, plus `ethtool -S end0` again after iperf3.

## 4. USB large transfers (bug 1)

The 32 KiB cap is on by default. The test lifts it **for the running boot
only** (a reboot restores it).

### 4a. Read-only stress (safe: nothing is written)

```bash
cat /sys/block/sda/queue/max_sectors_kb /sys/block/sda/queue/max_hw_sectors_kb
```

```bash
echo 120 > /sys/block/sda/queue/max_sectors_kb
```

```bash
for i in 1 2 3; do dd if=/dev/sda of=/dev/null bs=1M count=4096 iflag=direct status=progress; done
```

```bash
dmesg | grep -E 'reset high-speed|I/O error|EXT4-fs error' | tail -n 20
```

Test 4 failed reads like these within seconds at 120 KiB per request
(`I/O error … op 0x0:(READ)` after `reset high-speed USB device`). **No resets
in 3 × 4 GiB = the FIFO fix works for reads.** If resets appear: stop, put
the cap back (`echo 32 > /sys/block/sda/queue/max_sectors_kb`) and do 4c.

### 4b. Write stress (only if 4a was clean)

One scratch file of 2 GiB on the pen drive; the cap stays lifted:

```bash
dd if=/dev/urandom of=/root/t5-pattern bs=1M count=64 && for i in $(seq 32); do cat /root/t5-pattern; done > /root/t5-big && sync && sha256sum /root/t5-big
```

```bash
echo 3 > /proc/sys/vm/drop_caches; sha256sum /root/t5-big; dmesg | grep -E 'reset high-speed|I/O error|EXT4-fs error' | tail
```

Both checksums must match and dmesg must be empty. Then delete the scratch
files (`rm /root/t5-big /root/t5-pattern`). If ext4 aborts (`Remounting
filesystem read-only`), reboot: the initramfs now repairs the filesystem
before mounting it (step 2 shows what it did).

### 4c. If it still fails: evidence for the next round

With the cap at 120, turn on dwc2's debug messages, provoke one failure with
a short read, turn them off again:

```bash
echo 'file hcd_intr.c +p; file hcd.c +p' > /sys/kernel/debug/dynamic_debug/control
```

```bash
dd if=/dev/sda of=/dev/null bs=1M count=512 iflag=direct
```

```bash
echo 'file hcd_intr.c -p; file hcd.c -p' > /sys/kernel/debug/dynamic_debug/control; echo 32 > /sys/block/sda/queue/max_sectors_kb
```

```bash
dmesg > /root/t5-dwc2-debug.txt; cat /sys/kernel/debug/101c0000.usb/params /sys/kernel/debug/101c0000.usb/hw_params > /root/t5-dwc2-params.txt
```

Send both files back. (The debug lines go to the kernel log only, not to the
serial console: the console level is 4 under Debian.)

## What each result means

| result | meaning |
|---|---|
| FIFO line shows 512/128/256 and 4a/4b are clean with the cap lifted | bug 1 fixed by patch 0004; the cap can go (next build) |
| FIFO line shows 512/128/256 and 4a still resets | FIFO layout was not the cause; 4c data decides the next step |
| `host port up … without help` | bug 2 fixed by the restored PHY reset (patch 0005) |
| port only up after rebinds, at about the same T each boot | time-based cause (power/hub), not the rebind count; usb-host.log shows the line state before each try |
| `systemd-fsck-root` condition unmet, fsck.log present | bug 4 fixed |
| large pings lose packets, small pass | frame-size problem on the wire (RMII timing/PHY), not a driver stall |
| `tx_timeout_restarts` > 0 and ssh recovers | a real TX hang, now recovered by patch 0006; root cause still open |

## Rollback

Write the test-4 image back (`out/test4/plan-b/boot-planB-uart2.img`,
`0903a95a…4957`) or Android (`out/plan-b/ORIGINAL-boot.img`) as in
`docs/flash-and-rollback.md`. Test 5 changes nothing on the pen drive except
what e2fsck -p repairs and the 4b scratch files.
