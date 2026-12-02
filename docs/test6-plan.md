# Test 6 on the box: what to run, what to send back

Image: `out/test6/plan-b/boot-planB-uart2.img` (kernel `6.18.66-kiui-test6`;
sha256 and Rockchip id in `docs/flash-and-rollback.md`, top section).
Built and checked on the laptop only (QEMU for kuser helpers, the debug-kit
hand-off and Debian); **nothing in test 6 has run on the box yet.**

Keep the serial capture running the whole time (uart2, 115200) and save it as
`data/serial-test8-test6kernel-uart2.log`. Do the sections in order: the
reboot section (5) is last because a failed reboot needs a power cycle.

Read-only unless a step says otherwise. The steps that change something are
marked **[changes]**, and each says how to undo it. Nothing here writes the
pen drive except the one scratch file in 4b.

Shortcuts used below (on the box, in Debian, as root):

```bash
export PATH=/run/rk3188/bin:$PATH BOX_IF=end0
```

(`/run/rk3188/bin` is new in test 6: the initramfs copies `busybox`,
`devmem`, `mii`, `diag` and `kuser-check` there before it starts Debian. It is
RAM only and gone after a reboot.)

## 0. Before flashing (box still runs test 5)

Two lines that only the test-5 boot can give:

```bash
dmesg | grep -i kuser
```

```bash
journalctl -b -u unattended-upgrades --no-pager | tail -n 30
```

The first prints `<process>: CONFIG_KUSER_HELPERS disabled at 0xffff0ffc`:
**copy the process name back**, it says which program needs the kuser
helpers. Then flash test 6 (`docs/flash-and-rollback.md`).

## 1. First boot: what the log should show

1. `dwc2 101c0000.usb: host FIFOs rx 292, np-tx 256, p-tx 256 of 824 words (reset values 292/256/256; …)`
   and a second line `host FIFO layout from driver; GHWCFG3 … GDFIFOCFG … GRXFSIZ …`.
   The vendor layout (512+128+256 = 896 words) is gone: it never fitted the
   824-word FIFO. Test 6 runs exactly the layout test 5 ran. **Copy the second
   line back** (the raw registers).
2. **No** `rockchip-usb-phy 20008000.grf:usbphy: failed to create PHY`
   (the deferral is silent now; USB must still come up at ~4 s).
3. `rockchip_emac 10204000.ethernet: GRF_IO_CON3 xxxxxxxx -> yyyyyyyy (vendor RMII setting)`.
   **Copy it back**: `xxxxxxxx` is what the loader left there.
4. `[init] debug kit for Debian: /run/rk3188/bin (busybox devmem diag kuser-check mii ash …)`.
5. Everything else as in test 5 (usb cap 120 -> 32, fsck exit 0, Debian).

## 2. kuser helpers and unattended-upgrades

```bash
kuser-check; dmesg | grep -i kuser; systemctl --failed --no-legend
```

Expected: `kuser helpers: version 0x00000003, get_tls ok, dmb ok, cmpxchg ok - OK`
(version 3 or higher), no `KUSER_HELPERS disabled` line.

```bash
systemctl status unattended-upgrades --no-pager; journalctl -b -u unattended-upgrades --no-pager | tail -n 30
```

If it still fails, send the journal lines: then the kuser helpers were not
(or not the only) cause.

## 3. Ethernet: where do the large frames go?

What we know: the box's small frames (ARP, SYN-ACK, DHCP) arrive, its first
~1100-byte TCP segment never does (the laptop never ACKs it), and in test 4
the EMAC reported every frame as sent (TX errors 0). The 105 "RX dropped"
are not driver drops (the driver counts those as RX errors too, which were
0): they are frames the kernel had no protocol handler for (3d checks this).

Test 6 adds counters to `ethtool -S end0`:

| counter | meaning |
|---|---|
| `tx_ok_le128 … tx_ok_gt1280` | frames the EMAC reported as sent, by length |
| `tx_err_*`, `tx_bd_*` | frames with error bits; `tx_bd_crls` (carrier lost) and `tx_bd_rtry` (retries) were not counted anywhere before |
| `rx_ok_*` | frames received, by length |
| `tx_unaligned32`, `tx_cross_1k` | TX buffers not 32-byte aligned / crossing a 1 KiB address boundary |
| `reg_ctrl` | EMAC control register; bit 10 (0x400) = full duplex |
| `grf_io_con3`, `grf_soc_con1` | the two GRF registers of the MAC |
| `macref_hz`, `macref_parent_ext_rmii` | must be 50000000 and 1 (MAC clock from the PHY's 50 MHz) |
| `hclk_hz` | MAC bus clock |

and two private flags, both switchable at run time (`ethtool --show-priv-flags end0`):

* `vendor-io-con3` (default **on**): the vendor kernel's GRF_IO_CON3 bits 3:0;
  off = the bits as the loader left them.
* `tx-bounce` (default **off**): copy every TX frame into a fresh, aligned
  buffer before the EMAC reads it.

### 3a. Snapshot (read only, apart from one PHY page-select that `mii page7` restores)

```bash
diag eth > /root/t6-eth-1.txt 2>&1; mii -i end0 page7 >> /root/t6-eth-1.txt 2>&1; diag boot >> /root/t6-eth-1.txt 2>&1
```

### 3b. Ping size sweep (from the laptop)

Set the box address first (`ip -br a` on the box), e.g.:

```bash
BOX=192.168.1.11
```

```bash
for s in 56 200 400 600 800 900 950 1000 1050 1100 1200 1300 1400 1472; do printf '%5s ' $s; ping -c 10 -i 0.2 -W 1 -q -M do -s $s $BOX | grep -o '[0-9]* received'; done
```

Run `ethtool -S end0 | grep -E '_ok_|_err_|tx_bd|cross|unaligned'` on the
box before and after. For every size, 10 requests reach the box
(`rx_ok_*` grows) and 10 replies leave it (`tx_ok_*` grows): if the laptop
then reports fewer than 10 received, the box's MAC sent replies that never
arrived intact.

If there is a sharp size threshold, find it to the byte (replace 900/1100
with the last good and first bad size of the sweep):

```bash
lo=900; hi=1100; while [ $((hi - lo)) -gt 1 ]; do m=$(((lo + hi) / 2)); if ping -c 5 -i 0.2 -W 1 -q -M do -s $m $BOX | grep -q ' 5 received'; then lo=$m; else hi=$m; fi; done; echo "largest good payload $lo, first bad $hi"
```

Data patterns at one bad and one good size (bit-pattern dependence points
to signal timing):

```bash
for p in 00 ff 55 aa; do for s in 600 1400; do printf '%s %5s ' $p $s; ping -c 10 -i 0.2 -W 1 -q -M do -p $p -s $s $BOX | grep -o '[0-9]* received'; done; done
```

If the laptop is wired (not Wi-Fi), its NIC counts frames with a bad CRC:

```bash
ethtool -S <laptop-lan-if> | grep -i -E 'crc|fcs|align|symbol|rx_err|length'
```

Before and after the sweep. Growing CRC errors = the frames arrive damaged
on the wire. On a Wi-Fi laptop this number is not visible; if you can, plug
the box straight into the laptop's Ethernet port for this one test (static
addresses, e.g. `sudo ip addr add 10.99.0.1/24 dev <laptop-lan-if>` on the
laptop and `ip addr add 10.99.0.2/24 dev end0` on the box).

### 3c. Two A/B experiments **[changes, at run time only]**

Run the sweep of 3b again after each switch:

```bash
ethtool --set-priv-flags end0 vendor-io-con3 off; dmesg | tail -n 1
```

```bash
ethtool --set-priv-flags end0 vendor-io-con3 on tx-bounce on; dmesg | tail -n 1
```

Undo: `ethtool --set-priv-flags end0 vendor-io-con3 on tx-bounce off` (or
reboot). Meaning:

* sweep changes with `vendor-io-con3` → pad/IO setting matters (bits 3:0
  of GRF_IO_CON3; what they are is not documented: ASSUMED drive strength);
* large frames pass with `tx-bounce on` → the EMAC's DMA mishandles the
  stack's buffers (start alignment / bursts across 1 KiB), not the wire;
* nothing changes → RMII timing or the PHY: the page-7 dump of 3a and the
  laptop CRC counters decide the next build.

Then, for one ssh attempt (with `tx-bounce` as it worked best):

```bash
ssh -o ConnectTimeout=10 root@$BOX true; echo rc=$?
```

### 3d. What are the RX drops? (read only)

On the box, 60 s:

```bash
ip -s -s link show end0 | grep -A1 RX; timeout 60 tcpdump -ni end0 -e 'not ip and not ip6 and not arp' 2>/dev/null | awk '{print $2, $3, $4, $5, $6}' | sort | uniq -c | sort -rn | head; ip -s -s link show end0 | grep -A1 RX
```

(`apt install tcpdump` first if it is missing; apt's downloads are
received frames, which may work since only the box's large frames are
known to fail; if apt hangs, skip 3d.) If the number of captured frames is close to
the growth of "dropped", the drops are LAN frames of protocols Linux does
not handle here (LLDP, STP, IEEE 1905 from a mesh router, Realtek switch
frames …): harmless.

### 3e. Per-frame TX log (only if 3b/3c leave it open)

```bash
echo 'file emac_main.c +p' > /sys/kernel/debug/dynamic_debug/control
```

Ping once from the laptop with `-c 5 -s 1400`, then:

```bash
echo 'file emac_main.c -p' > /sys/kernel/debug/dynamic_debug/control; dmesg | grep -E 'tx done|rx bd' | tail -n 20
```

Each line gives the buffer address and the status word the EMAC wrote back.

**Send back:** `/root/t6-eth-1.txt`, all sweep outputs (with the
`ethtool -S` before/after), the 3c results, 3d.

## 4. USB large transfers without the 32 KiB cap

The cap stays in the initramfs. These steps lift it **for the running boot
only** (a reboot restores 32).

### 4a. Read-only stress

```bash
cat /sys/block/sda/queue/max_sectors_kb /sys/block/sda/queue/max_hw_sectors_kb; cat /sys/block/sda/stat
```

```bash
echo 120 > /sys/block/sda/queue/max_sectors_kb
```

```bash
for i in 1 2 3; do dd if=/dev/sda of=/dev/null bs=1M count=4096 iflag=direct status=progress; done; cat /sys/block/sda/stat
```

```bash
dmesg | grep -E 'reset high-speed|I/O error|EXT4-fs error' | tail -n 20
```

(`/sys/block/sda/stat`: fields 1 and 3 = reads and sectors read; the growth
of sectors / reads × 512 must be close to 120 KiB, i.e. the requests really
were large.) Test 4 failed within seconds like this. **No resets in
3 × 4 GiB = large reads work** with the restored PHY reset (patch 0005) and
the reset FIFO layout. If resets appear: `echo 32 >
/sys/block/sda/queue/max_sectors_kb` at once and go to 4c.

### 4b. Write stress **[changes: one 2 GiB scratch file]** (only if 4a was clean)

```bash
dd if=/dev/urandom of=/root/t6-pattern bs=1M count=64 && for i in $(seq 32); do cat /root/t6-pattern; done > /root/t6-big && sync && sha256sum /root/t6-big
```

```bash
echo 3 > /proc/sys/vm/drop_caches; sha256sum /root/t6-big; dmesg | grep -E 'reset high-speed|I/O error|EXT4-fs error' | tail
```

Both sums must match and dmesg must be empty. Undo: `rm /root/t6-big
/root/t6-pattern; echo 32 > /sys/block/sda/queue/max_sectors_kb`. If ext4
aborts, reboot: the initramfs repairs the filesystem before mounting it.

### 4c. Only if 4a fails: a larger host RX FIFO **[changes, RAM only]**

Test 6 can try the vendor's 512-word RX FIFO in a layout that fits
(512 + 128 + 164 = 804 of 824 words). From the **initramfs** (the root
filesystem must not be mounted while the host controller is rebound):
reboot, press ENTER at `[init] press ENTER within 3 s to stay in the
initramfs`, then:

```bash
umount /newroot; echo 512,128,164 > /sys/module/dwc2/parameters/rk_host_fifo; echo 101c0000.usb > /sys/bus/platform/drivers/dwc2/unbind; sleep 2; echo 101c0000.usb > /sys/bus/platform/drivers/dwc2/bind; sleep 8; dmesg | grep 'host FIFO'
```

The two `host FIFO` lines must say `rx 512, np-tx 128, p-tx 164` and
`layout from rk_host_fifo`. Then 4a's three commands (`echo 120 …`, the
`dd` loop, the `dmesg` check). Back to the reset layout: `echo 292,256,256 >
/sys/module/dwc2/parameters/rk_host_fifo` and rebind again, or reboot.
(Use the explicit numbers: after a rebind the "reset values" are read from
the controller and may be what the previous probe programmed.)

**Send back:** the 4a/4b outputs; for 4c the `host FIFO` lines and the
result.

## 5. Reboot (last: a failure needs a power cycle)

Patch 0011 restarts like the vendor kernel: clear the boot-ROM remap bit,
APLL/CPLL/GPLL to slow mode, then the *second* global soft reset (mainline:
first global reset with the PLLs running). It prints one line just before:
`rk3188 restart: mode 1, GRF_SOC_CON0 …, PMU_SYS_REG0 …, CRU_MODE_CON …`.
**Copy that line back every time.**

### 5a. Normal reboot

```bash
diag boot
```

```bash
reboot
```

Good: the `rk3188 restart` line, **one** `RK310B … DDR Version` banner, the
loader, the kernel. Bad: `RK310B` repeating → power cycle, then try the
other variants one per boot and note which ones come back:

```bash
echo 3 > /sys/module/clk_rk3188/parameters/restart_mode; reboot
```

(3 = remap clear + PLLs slow + first reset; 2 = PLLs slow + first reset;
0 = mainline as in test 5, expected to loop.) Then the same once with
`reboot -f` (your original case) and once from the initramfs shell
(`reboot -f` there).

### 5b. Experiment: reboot into the loader's USB download mode

UNPROVEN: the vendor kernel wrote `0x5242c301` to PMU_SYS_REG0 for
`reboot loader`; whether this 2013 loader reads it is not known (its binary
is not available offline). The kernel side is ready (`syscon-reboot-mode`
at PMU + 0x40; `loader` and `bootloader` = 0x5242c301, `recovery` removed,
normal reboots write 0x5242c300).

On the laptop, in a second terminal:

```bash
watch -n 1 'lsusb | grep -i 2207'
```

On the box, only after 5a found a mode that comes back (it is 1 after
every boot; set the working one first if it was 2 or 3, e.g.
`echo 3 > /sys/module/clk_rk3188/parameters/restart_mode`). With modes 2/3
the first global reset is used, and whether PMU_SYS_REG0 survives that one
is not known either:

```bash
systemctl reboot loader
```

Good: the `rk3188 restart` line shows `PMU_SYS_REG0 5242c301`, the loader
banner appears and **no kernel starts**; `lsusb` shows `2207:310b` (the same
mode as reset-button + power-on). Leave it with:

```bash
rkflashtool b
```

(or a power cycle). Neutral: the box just boots normally (the loader
ignores the flag). After a successful 5b, do one plain `reboot`: it must boot
normally (it writes 0x5242c300).

## What each result means

| result | meaning / next step |
|---|---|
| `kuser-check … - OK` and unattended-upgrades runs | the missing kuser helpers were the cause (process from step 0) |
| sweep: everything ≤ N passes, everything > N fails, `tx_ok_*` grows | box sends, frames never arrive intact: size-dependent wire/DMA problem; 3c decides which |
| large frames pass with `tx-bounce on` | DMA/buffer problem: test 7 bounces (or aligns) TX buffers permanently |
| sweep differs with `vendor-io-con3` on/off | pad setting matters; keep the better one |
| laptop CRC errors grow during the sweep | frames damaged on the wire: RMII timing / PHY page 7 / drive strength |
| `tx_bd_crls`, `tx_bd_rtry`, `tx_err_*` > 0 | the EMAC itself reports trouble: half-duplex/collision or underrun path |
| `macref_parent_ext_rmii` = 0 or `macref_hz` ≠ 50000000 | the MAC clock left the PHY's 50 MHz: clock fix next |
| 3d frame count ≈ RX dropped growth | RX drops are harmless unknown protocols |
| 4a clean with the cap lifted | test 7 drops the 32 KiB cap |
| 4a fails, 4c clean | the 512-word RX FIFO is needed: test 7 makes it the default |
| 5a mode 1 comes back | soft reboot fixed |
| only mode 2 or 3 comes back | the PLL state (and remap) matters, not which reset; test 7 uses that |
| 5b: `2207:310b` without the button | software entry to loader mode works |

## Rollback

Write the test-5 image back (`out/test5/plan-b/boot-planB-uart2.img`,
`b9c67381…3175`) or Android (`out/plan-b/ORIGINAL-boot.img`) as in
`docs/flash-and-rollback.md`. Test 6 changes nothing on the pen drive except
what e2fsck -p repairs and the 4b scratch file; every run-time switch above
is gone after a reboot.
