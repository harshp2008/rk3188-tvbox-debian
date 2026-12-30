#!/usr/bin/env python3
"""DTB sanity checks for the four shipped device trees (out/dtb/) and the DTBs
appended inside out/kernel-uartN.img. Pure python (small FDT reader), so it
does not need the kernel build tree."""
import os
import struct
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import rkimg  # noqa: E402

sys.path.insert(0, os.path.join(ROOT, "tests"))
from repo_helpers import local_env  # noqa: E402

UART_BASE = {0: 0x10124000, 1: 0x10126000, 2: 0x20064000, 3: 0x20068000}


# A flattened device tree as {node path: {property: bytes}}.
def parse_fdt(blob):
    magic, total, off_struct, off_strings = struct.unpack_from(">IIII", blob, 0)
    assert magic == 0xD00DFEED, "bad FDT magic"
    assert total == len(blob), "totalsize %d != blob %d" % (total, len(blob))
    nodes = {}
    path = []
    pos = off_struct
    while True:
        tok = struct.unpack_from(">I", blob, pos)[0]
        pos += 4
        if tok == 1:  # BEGIN_NODE
            end = blob.index(b"\0", pos)
            name = blob[pos:end].decode()
            pos = (end + 4) & ~3
            path.append(name)
            nodes["/" + "/".join(p for p in path if p)] = {}
        elif tok == 2:  # END_NODE
            path.pop()
        elif tok == 3:  # PROP
            ln, nameoff = struct.unpack_from(">II", blob, pos)
            pos += 8
            val = blob[pos:pos + ln]
            pos = (pos + ln + 3) & ~3
            pname = blob[off_strings + nameoff:blob.index(b"\0", off_strings + nameoff)].decode()
            nodes["/" + "/".join(p for p in path if p)][pname] = val
        elif tok == 4:  # NOP
            continue
        elif tok == 9:  # END
            break
        else:
            raise AssertionError("bad token %d" % tok)
    return nodes


# A device tree string property.
def s(v):
    return v.rstrip(b"\0").decode()


# A device tree cell-list property as integers.
def u32s(v):
    return list(struct.unpack(">%dI" % (len(v) // 4), v))


# The built device trees against the values taken from the vendor kernel.
class TestDtbs(unittest.TestCase):
    # The four shipped DTBs, one per console UART (skips before a build).
    def dtbs(self):
        out = []
        for n in range(4):
            p = os.path.join(ROOT, "out", "dtb", "rk3188-kiui-box-uart%d.dtb" % n)
            if not os.path.exists(p):
                raise unittest.SkipTest("out/ not built yet")
            with open(p, "rb") as f:
                out.append((n, f.read()))
        return out

    # The hardware facts every DTB of console uart n must state.
    def check(self, n, blob):
        t = parse_fdt(blob)
        root = t["/"]
        self.assertIn("console uart%d" % n, s(root["model"]))
        # memory: 2 GiB at 0x60000000
        self.assertEqual(u32s(t["/memory@60000000"]["reg"]), [0x60000000, 0x80000000])
        # console
        self.assertEqual(s(t["/chosen"]["stdout-path"]), "serial%d:115200n8" % n)
        self.assertEqual(s(t["/aliases"]["serial%d" % n]), "/serial@%x" % UART_BASE[n])
        okay_uarts = [k for k, v in t.items() if k.startswith("/serial@")
                      and s(v.get("status", b"okay\0")) == "okay"]
        self.assertEqual(okay_uarts, ["/serial@%x" % UART_BASE[n]])
        # internal eMMC must stay disabled; SD enabled with polling card detect
        self.assertEqual(s(t["/mmc@1021c000"]["status"]), "disabled")
        self.assertEqual(s(t["/mmc@10218000"]["status"]), "disabled")
        self.assertEqual(s(t["/mmc@10214000"]["status"]), "okay")
        self.assertIn("broken-cd", t["/mmc@10214000"])
        # no DVFS: no OPP table or cpu-supply on any CPU
        for c in range(4):
            cpu = t["/cpus/cpu@%x" % c]
            self.assertNotIn("operating-points-v2", cpu)
            self.assertNotIn("cpu-supply", cpu)
        # PMIC: every regulator pinned (min == max), always-on, expected values
        want = {1: 1200000, 2: 1000000, 3: 1000000, 4: 3300000, 5: 1000000, 6: 1200000,
                7: 1800000, 8: 3300000, 9: 3300000, 10: 1800000, 11: 1800000, 12: 2800000}
        pm = "/i2c@2002f000/pmic@5a"
        self.assertEqual(s(t[pm]["compatible"]), "active-semi,act8846")
        self.assertNotIn("system-power-controller", t[pm])
        for r, uv in want.items():
            node = t[pm + "/regulators/REG%d" % r]
            self.assertEqual(u32s(node["regulator-min-microvolt"]), [uv], "REG%d" % r)
            self.assertEqual(u32s(node["regulator-max-microvolt"]), [uv], "REG%d" % r)
            self.assertIn("regulator-always-on", node)
        self.assertNotIn(pm + "/regulators/REG13", t)
        # Ethernet
        e = t["/ethernet@10204000"]
        self.assertEqual(s(e["status"]), "okay")
        self.assertEqual(s(e["phy-mode"]), "rmii")
        # out/dtb is the test-2 build: the box's own MAC (BOARD_MAC in local.env)
        mac = local_env("BOARD_MAC")
        if mac:
            self.assertEqual(e["local-mac-address"], bytes.fromhex(mac.replace(":", "")))
        self.assertIn("/ethernet@10204000/mdio/ethernet-phy@0", t)
        self.check_test2(t, e)
        # nothing that drives a display/GPU/watchdog
        for k in ("/gpu@10090000", "/vop@1010c000", "/vop@1010e000", "/watchdog@2004c000"):
            self.assertEqual(s(t[k]["status"]), "disabled", k)

    def check_test2(self, t, e):
        """Test-2 values taken from the vendor kernel binary (docs/hardware-from-log.md)."""
        gpio0 = u32s(t["/pinctrl/gpio@2000a000"]["phandle"])[0]
        gpio3 = u32s(t["/pinctrl/gpio@20080000"]["phandle"])[0]
        ACTIVE_HIGH, ACTIVE_LOW = 0, 1
        # Ethernet: PHY reset GPIO3_D2 (pin 26) active low, 20 ms; then a wait
        md = t["/ethernet@10204000/mdio"]
        self.assertEqual(u32s(md["reset-gpios"]), [gpio3, 26, ACTIVE_LOW])
        self.assertEqual(u32s(md["reset-delay-us"]), [20000])
        self.assertGreaterEqual(u32s(md["reset-post-delay-us"])[0], 10000)
        self.assertEqual(u32s(t["/ethernet@10204000/mdio/ethernet-phy@0"]["reg"]), [0])
        # RMII pins: C0..C7 function 2, except C5 = function 3 (RMII_CLKIN)
        grp = t["/pinctrl/emac/emac-xfer-clkin"]
        pins = u32s(grp["rockchip,pins"])
        quads = [tuple(pins[i:i + 3]) for i in range(0, len(pins), 4)]
        self.assertEqual(quads, [(3, 16 + i, 3 if i == 5 else 2) for i in range(8)])
        self.assertEqual(u32s(t["/pinctrl/emac/phy-rst"]["rockchip,pins"])[:3], [3, 26, 0])
        p0 = u32s(e["pinctrl-0"])
        self.assertIn(u32s(grp["phandle"])[0], p0)
        self.assertIn(u32s(t["/pinctrl/emac/phy-rst"]["phandle"])[0], p0)
        self.assertIn(u32s(t["/pinctrl/emac/emac-mdio"]["phandle"])[0], p0)
        # USB: host port = 101c0000 with VBUS GPIO0_A3 active high (always on)
        host = t["/regulator-usb-host"]
        self.assertEqual(u32s(host["gpio"]), [gpio0, 3, ACTIVE_HIGH])
        self.assertIn("regulator-always-on", host)
        self.assertEqual(s(t["/usb@101c0000"]["dr_mode"]), "host")
        self.assertEqual(u32s(t["/usb@101c0000"]["vbus-supply"]), u32s(host["phandle"]))
        # OTG port = 10180000, gadget only; its VBUS switch GPIO3_D5 exists but is never on
        otg = t["/regulator-usb-otg"]
        self.assertEqual(u32s(otg["gpio"]), [gpio3, 29, ACTIVE_HIGH])
        for prop in ("regulator-always-on", "regulator-boot-on", "phandle"):
            self.assertNotIn(prop, otg)          # no consumer, never enabled
        self.assertEqual(s(t["/usb@10180000"]["dr_mode"]), "peripheral")
        self.assertNotIn("vbus-supply", t["/usb@10180000"])
        # USB PHY resets (CRU SRST_USBPHY0 = 70, SRST_USBPHY1 = 73)
        self.assertEqual(u32s(t["/grf@20008000/usbphy/usb-phy@10c"]["resets"])[1], 70)
        self.assertEqual(u32s(t["/grf@20008000/usbphy/usb-phy@11c"]["resets"])[1], 73)
        self.assertEqual(s(t["/grf@20008000/usbphy"]["status"]), "okay")

    def test_shipped_dtbs(self):
        for n, blob in self.dtbs():
            with self.subTest(uart=n):
                self.check(n, blob)

    def test_appended_dtbs_match(self):
        for n, blob in self.dtbs():
            with open(os.path.join(ROOT, "out", "kernel-uart%d.img" % n), "rb") as f:
                p = rkimg.parse_krnl(f.read())["payload"]
            ze = struct.unpack_from("<I", p, 0x2C)[0]
            self.assertEqual(p[ze:], blob, "uart%d appended DTB differs" % n)

    def test_variants_differ_only_in_console(self):
        trees = [parse_fdt(b) for _, b in self.dtbs()]
        base = trees[2]
        for n, t in enumerate(trees):
            diff = set()
            for k in set(base) | set(t):
                if base.get(k) != t.get(k):
                    for prop in set(base.get(k, {})) | set(t.get(k, {})):
                        if base.get(k, {}).get(prop) != t.get(k, {}).get(prop):
                            diff.add((k, prop))
            allowed = {("/", "model"), ("/chosen", "stdout-path"),
                       ("/serial@%x" % UART_BASE[n], "status"), ("/serial@%x" % UART_BASE[2], "status")}
            self.assertTrue(diff <= allowed, "uart%d: %s" % (n, sorted(diff - allowed)))


if __name__ == "__main__":
    unittest.main()
