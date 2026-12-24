# data/: what the box said

Serial console captures (`serial-*.log`, 115200 8N1 from the CN1 header),
read-only dumps from the stock Android system (`box-dumps/`, `getprop.txt`,
`cmdline.txt`, `mtd.txt`) and measurement runs, referenced by the experiments
in `docs/experiments/`. Some logs contain raw bytes from the boot ROM and
loader; they are kept as captured.

## Placeholders in the published copy

Before publication, per-unit and personal identifiers were replaced in these
files, in the docs and in the whole git history
(`tools/publish/make-public-copy.sh`). When you read a log, these values are
stand-ins, not what the box printed:

| you see | stands for |
|---|---|
| `02:00:00:00:00:de` (also `02 00 00 00 00 de`, `0200000000de`, IPv6 `…0000:00ff:fe00:00de`) | the box's Ethernet MAC |
| `02:00:00:00:00:01` / `02:00:00:00:00:02` | the USB gadget MACs derived from it (box / laptop side) |
| `2001:db8:0:1`, `2001:db8:0:2` | the home network's global IPv6 prefixes |
| `example-ssid` | the Wi-Fi network name the stock Android joined |
| `XXXXXXXXXX`, `android-0000000000000000`, `02:00:00:00:00:b7` | the Android serial number, Android id hostname, Bluetooth address |
| `<repo>`, `<home>`, `<vendor-backup>` | paths on the build laptop |
| `000000000000`, `<usb-stick-serial>` after `SerialNumber:` | USB serial strings of the Wi-Fi adapter and the pen drive (replaced when the capture was committed) |

A line `[... this shell prompt repeated N times ...]` marks a stretch where a
shell printed its prompt in a loop (55 MB in the test 9 kernel's capture); only
the repeats were removed.

The private RFC 1918 addresses (192.168.1.x on the home LAN, 192.168.7.x on
the USB link) are left as they were.
