#!/usr/bin/env python3
"""Test-3 live debug kit: the mii tool (C, static ARM) and /bin/diag (read
only), plus the test-3 kernel config, DTBs and plan-B images.

Nothing here touches the box. The ARM build uses the project toolchain;
mii is also built for the host (if a host C compiler exists) to check its
argument handling and error paths without any PHY."""
import glob
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import rkimg  # noqa: E402
from test_dtb import parse_fdt, s  # noqa: E402

MII_C = os.path.join(ROOT, "initramfs", "mii.c")
DIAG = os.path.join(ROOT, "initramfs", "diag")
ARM_GCC = os.path.join(ROOT, "toolchain", "arm-gnu-toolchain-14.3.rel1-x86_64-arm-none-linux-gnueabihf",
                       "bin", "arm-none-linux-gnueabihf-gcc")
T3 = os.path.join(ROOT, "out", "test3")

# register windows diag may read (base, size): GRF, CRU, GPIO0, GPIO3, EMAC, dwc2 host, dwc2 otg,
# and since test 6 the PMU boot-flag registers (diag boot); since test 7 (diag qos) the memory
# scheduler +0x14 and priority/mode (+0x8, +0xc) of the always-on QoS blocks DMAC, CPU0, CPU1R,
# CPU1W, PERI only (never GPU/VPU/LCDC: their power domains may be off)
ALLOWED = [(0x20008000, 0x200), (0x20000000, 0x200), (0x2000A000, 0x100), (0x20080000, 0x100),
           (0x10204000, 0x3C), (0x101C0000, 0x1000), (0x10180000, 0x1000), (0x20004040, 0x10),
           (0x10128014, 4), (0x10129008, 8), (0x1012A008, 8), (0x1012A088, 8), (0x1012A108, 8),
           (0x1012C008, 8)]
FORBIDDEN = {0x101C0020, 0x10180020,          # dwc2 GRXSTSP: FIFO pop
             0x10204014, 0x10204018}          # EMAC RXERR/MISS: counters the driver accumulates


# Text of a repo file, given as path parts.
def read(*p):
    with open(os.path.join(ROOT, *p)) as f:
        return f.read()


# (class, machine, program header types) of an ELF file.
def elf_info(path):
    with open(path, "rb") as f:
        hdr = f.read(52)
        assert hdr[:4] == b"\x7fELF"
        ei_class, = struct.unpack_from("B", hdr, 4)
        e_machine, = struct.unpack_from("<H", hdr, 18)
        e_phoff, = struct.unpack_from("<I", hdr, 28)
        e_phentsize, e_phnum = struct.unpack_from("<HH", hdr, 42)
        f.seek(e_phoff)
        ph = f.read(e_phentsize * e_phnum)
    types = [struct.unpack_from("<I", ph, i * e_phentsize)[0] for i in range(e_phnum)]
    return ei_class, e_machine, types


# initramfs/mii.c, the PHY register tool: it builds, and uses the MII ioctls safely.
class TestMiiTool(unittest.TestCase):
    @unittest.skipUnless(os.access(ARM_GCC, os.X_OK), "project toolchain not unpacked")
    def test_builds_static_arm(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "mii")
            subprocess.run([ARM_GCC, "-std=gnu11", "-Os", "-Wall", "-Wextra", "-Werror",
                            "-static", "-s", "-o", out, MII_C], check=True)
            cls, mach, types = elf_info(out)
            self.assertEqual(cls, 1)            # 32-bit
            self.assertEqual(mach, 40)          # EM_ARM
            self.assertNotIn(3, types)          # no PT_INTERP: static
            self.assertLess(os.path.getsize(out), 1_000_000)

    def test_build_script_matches(self):
        t = read("tools", "build-debugkit.sh")
        self.assertIn("-static", t)
        self.assertIn("initramfs/mii.c", t)
        self.assertIn("build/debugkit", t.replace("$REPO/", ""))
        self.assertIn('"$REPO/tools/build-debugkit.sh"', read("tools", "make-initramfs.sh"))

    def test_source_uses_mii_ioctls_and_restores_page(self):
        c = read("initramfs", "mii.c")
        for sym in ("SIOCGMIIPHY", "SIOCGMIIREG", "SIOCSMIIREG"):
            self.assertIn(sym, c)
        self.assertIn("0x001c && id2 == 0xc816", c)      # paged access only on RTL8201F
        self.assertIn("if (mii_write(RTL_PAGE_SEL, old))", c)

    @unittest.skipUnless(shutil.which("cc"), "no host C compiler")
    def test_host_build_error_paths(self):
        with tempfile.TemporaryDirectory() as d:
            exe = os.path.join(d, "mii")
            subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-o", exe, MII_C], check=True)
            r = subprocess.run([exe], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn("usage: mii", r.stderr)
            r = subprocess.run([exe, "-p", "99", "dump"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
            self.assertIn("bad PHY address", r.stderr)
            r = subprocess.run([exe, "-i", "nosuchif0", "dump"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)
            self.assertIn("SIOCGMIIPHY", r.stderr)
            # loopback has no MII: must fail cleanly, never write anything
            r = subprocess.run([exe, "-i", "lo", "w", "0", "0x8000"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 1)


# initramfs/diag, the on-box report script, only reads.
class TestDiagReadOnly(unittest.TestCase):
    # The diag script without comments.
    def code(self):
        return "\n".join(l.split(" #")[0] for l in read("initramfs", "diag").splitlines()
                         if not l.lstrip().startswith("#"))

    def test_syntax(self):
        subprocess.run(["dash", "-n", DIAG], check=True)
        self.assertTrue(os.stat(DIAG).st_mode & stat.S_IXUSR)

    def test_static_no_writes(self):
        c = self.code()
        # devmem only in rd(): address + width = read
        # (devmem as a command: at line start, after ; & | ( or $( )
        calls = re.findall(r"(?:^|[;&|(])\s*(devmem\b[^\n|;)]*)", c, re.M)
        self.assertEqual([x.strip() for x in calls], ['devmem "$a" 32 2>/dev/null'])
        # mii only as "dump"
        self.assertEqual(re.findall(r"^\s*mii .*$", c, re.M), ["\t\tmii -i \"$ETH\" dump 2>&1 | sed 's/^/  /'"])
        # no output redirection into files (only 2>/dev/null, 2>&1, >&2)
        # ('>>' only as a shift inside $(( )), '>]' only inside a grep bracket expression)
        self.assertEqual(re.findall(r"(?<![2&>])>(?![>&\]]|\s*/dev/null)", c), [])
        for line in c.splitlines():
            if ">>" in line:
                self.assertIn("$((", line, line)
        cmds = re.sub(r'"[^"\n]*"', '""', c)      # commands only, not the printed hints
        for bad in ("ip link set", "echo on", "i2cset", "mii w", "mii pw", "unbind", "/authorized",
                    "power/control >", "insmod", "rmmod", "ifconfig"):
            self.assertNotIn(bad, cmds, bad)

    def test_runs_with_stubs(self):
        with tempfile.TemporaryDirectory() as d:
            bindir = os.path.join(d, "bin")
            os.mkdir(bindir)
            log = os.path.join(d, "calls.log")

            def stub(name, body):
                p = os.path.join(bindir, name)
                with open(p, "w") as f:
                    f.write("#!/bin/sh\necho \"%s $*\" >> %s\n%s\n" % (name, log, body))
                os.chmod(p, 0o755)

            # devmem: a write (3 args) fails the test via exit 99
            stub("devmem", '[ $# -le 2 ] || exit 99\necho 0x0000AEAA')
            stub("mii", 'echo "reg  0 (0x00) = 0x3100"')
            stub("ip", 'echo "2: eth0: <BROADCAST,MULTICAST,UP,LOWER_UP> mtu 1500"')
            stub("lsusb", 'echo "Bus 001 Device 001: ID 1d6b:0002"')
            stub("dmesg", 'echo "[ 1.0] dwc2 101c0000.usb: DWC OTG Controller"')
            stub("mount", 'exit 0')
            sysfs = os.path.join(d, "sys")
            for dev in ("10204000.ethernet", "101c0000.usb", "10180000.usb"):
                os.makedirs(os.path.join(sysfs, "bus", "platform", "devices", dev, "driver"))
            dbg = os.path.join(d, "debug")
            os.makedirs(os.path.join(dbg, "101c0000.usb"))
            with open(os.path.join(dbg, "101c0000.usb", "params"), "w") as f:
                f.write("power_down : 0\n")
            env = dict(os.environ, PATH=bindir + ":/usr/bin:/bin", DIAG_SYSFS=sysfs, DIAG_DEBUGFS=dbg,
                       DIAG_IF="eth0")
            r = subprocess.run(["dash", DIAG], capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            out = r.stdout
            for sec in ("ETHERNET: PHY registers", "ETHERNET: GRF", "ETHERNET: CRU", "ETHERNET: ARC EMAC",
                        "USB: GRF PHY control", "USB: dwc2 HOST controller 101c0000", "LINESTATE=",
                        "USB: dwc2 OTG controller", "power_down : 0", "BOOT/REBOOT", "PMU_SYS_REG0",
                        "diag done (read only"):
                self.assertIn(sec, out, sec)
            self.assertIn("C4=f2 C5=f3 C6=f2", out)   # stub value 0xAEAA = the expected test-2/3 mux
            self.assertNotIn("= ERR", out)
            calls = open(log).read().splitlines()
            reads = [c.split() for c in calls if c.startswith("devmem ")]
            self.assertGreater(len(reads), 60)
            for c in reads:
                self.assertEqual(len(c), 3, c)        # devmem ADDR 32
                self.assertEqual(c[2], "32")
                a = int(c[1], 16)
                self.assertNotIn(a, FORBIDDEN, hex(a))
                self.assertTrue(any(b <= a < b + n for b, n in ALLOWED), hex(a))
                self.assertEqual(a % 4, 0)
            self.assertEqual([c for c in calls if c.startswith("mii ")], ["mii -i eth0 dump"])
            for c in calls:
                self.assertFalse(c.startswith("ip ") and " set " in c, c)

    def test_diag_skips_unbound_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            bindir = os.path.join(d, "bin")
            os.mkdir(bindir)
            log = os.path.join(d, "calls.log")
            for name, body in (("devmem", "echo 0x00000000"), ("mii", ""), ("lsusb", ""), ("dmesg", ""),
                               ("ip", 'echo "2: eth0: <BROADCAST,MULTICAST> mtu 1500"')):
                p = os.path.join(bindir, name)
                with open(p, "w") as f:
                    f.write("#!/bin/sh\necho \"%s $*\" >> %s\n%s\n" % (name, log, body))
                os.chmod(p, 0o755)
            env = dict(os.environ, PATH=bindir + ":/usr/bin:/bin", DIAG_SYSFS=os.path.join(d, "nosys"),
                       DIAG_DEBUGFS=os.path.join(d, "nodebug"), DIAG_IF="eth0")
            r = subprocess.run(["dash", DIAG], capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("emac driver not bound: registers skipped", r.stdout)
            self.assertIn("dwc2 host driver not bound: registers skipped", r.stdout)
            self.assertIn("eth0 is administratively DOWN", r.stdout)
            calls = open(log).read()
            self.assertNotIn("devmem 0x1020", calls)
            self.assertNotIn("devmem 0x101c", calls)
            self.assertNotIn("mii ", calls)

    def test_initramfs_list_has_kit(self):
        lst = os.path.join(ROOT, "build", "initramfs", "initramfs.list")
        if not os.path.exists(lst):
            self.skipTest("initramfs list not generated")
        t = open(lst).read()
        self.assertRegex(t, r"(?m)^file /bin/diag \S+/initramfs/diag 755 0 0$")
        self.assertRegex(t, r"(?m)^file /bin/mii \S+/build/debugkit/mii 755 0 0$")
        self.assertIn("mount -t debugfs debugfs /sys/kernel/debug", read("initramfs", "init"))


# The old out/test3 build against test 2 (skipped if absent).
class TestTest3Build(unittest.TestCase):
    def test_kernel_config(self):
        cfg = read("kernel", "config-6.18.66-kiui-test3")
        for sym in ('CONFIG_LOCALVERSION="-kiui-test3"', "CONFIG_DEVMEM=y", "CONFIG_STRICT_DEVMEM=y",
                    "CONFIG_DEBUG_FS=y", "CONFIG_DEBUG_FS_ALLOW_ALL=y", "CONFIG_USB_DWC2_DUAL_ROLE=y",
                    "CONFIG_EMAC_ROCKCHIP=y", "CONFIG_REALTEK_PHY=y", "CONFIG_PHY_ROCKCHIP_USB=y"):
            self.assertIn(sym + "\n", cfg, sym)
        self.assertIn("# CONFIG_IO_STRICT_DEVMEM is not set", cfg)
        self.assertIn("# CONFIG_MODULES is not set", cfg)
        # test 2 config kept as it was (devmem off there: the reason for test 3)
        self.assertIn("# CONFIG_DEVMEM is not set", read("kernel", "config-6.18.66-kiui-test2"))

    # (uart number, test-2 DTB, test-3 DTB) for the four consoles.
    def dtb_pairs(self):
        for n in range(4):
            with open(os.path.join(ROOT, "out", "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                t2 = f.read()
            with open(os.path.join(T3, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                t3 = f.read()
            yield n, parse_fdt(t2), parse_fdt(t3)

    @unittest.skipUnless(os.path.isdir(os.path.join(ROOT, "out", "test3")), "out/test3 (old test-3 build) not here")
    def test_dtb_only_usb_host_compatible_changed(self):
        for n, a, b in self.dtb_pairs():
            with self.subTest(uart=n):
                self.assertEqual(set(a), set(b))
                diff = {(k, p) for k in a for p in set(a[k]) | set(b[k]) if a[k].get(p) != b[k].get(p)}
                self.assertEqual(diff, {("/usb@101c0000", "compatible")})
                self.assertEqual(b["/usb@101c0000"]["compatible"],
                                 b"rockchip,rk3188-usb\0rockchip,rk3066-usb\0snps,dwc2\0")
                self.assertEqual(s(a["/usb@101c0000"]["compatible"]), "snps,dwc2")

    @unittest.skipUnless(os.path.isdir(os.path.join(ROOT, "out", "test3")), "out/test3 (old test-3 build) not here")
    def test_planb_images(self):
        for n in range(4):
            with self.subTest(uart=n):
                p = os.path.join(T3, "plan-b", "boot-planB-uart%d.img" % n)
                with open(p, "rb") as f:
                    data = f.read()
                self.assertEqual(len(data), 16 * 1024 * 1024)
                _, img = rkimg.parse_android(data)
                kern = img["kernel"]
                with open(os.path.join(T3, "dtb", "rk3188-kiui-box-uart%d.dtb" % n), "rb") as f:
                    dtb = f.read()
                self.assertTrue(kern.endswith(dtb), "uart%d: appended DTB differs" % n)
                ze = struct.unpack_from("<I", kern, 0x2C)[0]
                self.assertEqual(len(kern), ze + len(dtb))
                r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "rkimg.py"),
                                    "verify-android", p], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    @unittest.skipUnless(os.path.isdir(os.path.join(ROOT, "out", "test3")), "out/test3 (old test-3 build) not here")
    def test_test2_outputs_untouched_in_sums(self):
        sums = read("out", "SHA256SUMS")
        for line in ("7b00faefefe6dbe7a9aeb88d8a397c53ab8c189215aad2994ed02e6723b074d8  plan-b/boot-planB-uart2.img",
                     "1794eba9c7871e810db6e5f662590fb8b5791a27f05f457ce8ec1f4f6ab23f0e  plan-b/boot-planB-uart1.img",
                     "c295627177f02694b9a1c5b1214910ca105940f23fa00b35e0bf9e9c03bc408f  plan-b/boot-planB-uart3.img",
                     "34133e839f099ac0eeff94cb0db889f0de8d3ae85d2e622ae1283b0f61c5139b  plan-b/boot-planB-uart0.img",
                     "c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856  plan-b/ORIGINAL-boot.img",
                     "b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293  ORIGINAL-kernel.img"):
            self.assertIn(line + "\n", sums)
        self.assertEqual(len(glob.glob(os.path.join(T3, "plan-b", "*.img"))), 4)
        for n in range(4):
            self.assertIn("  test3/plan-b/boot-planB-uart%d.img\n" % n, sums)


sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from repo_helpers import local_env  # noqa: E402

# this box's vendor boot.img (optional: VENDOR_BACKUP_DIR in local.env)
BOOT_BK = os.path.join(local_env("VENDOR_BACKUP_DIR") or "/nonexistent", "boot.img")


@unittest.skipUnless(os.path.exists(BOOT_BK), "vendor backup not on this machine")
class TestVendorKallsyms(unittest.TestCase):
    """tools/vendor-kallsyms.py on the vendor kernel (backup read only, unpacked to a temp dir)."""

    @classmethod
    def setUpClass(cls):
        with open(BOOT_BK, "rb") as f:
            _, parts = rkimg.parse_android(f.read())
        cls.kernel = parts["kernel"]
        with tempfile.TemporaryDirectory() as d:
            k = os.path.join(d, "kernel.bin")
            with open(k, "wb") as f:
                f.write(cls.kernel)
            out = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "vendor-kallsyms.py"), k],
                                 capture_output=True, text=True, check=True).stdout
        cls.syms = {}
        cls.rows = []
        for line in out.splitlines():
            a, t, n = line.split(" ", 2)
            cls.rows.append((int(a, 16), n))
            cls.syms.setdefault(n, set()).add(int(a, 16))   # static names can repeat

    # The 32-bit word at a vendor kernel virtual address.
    def word(self, addr):
        return struct.unpack_from("<I", self.kernel, addr - 0xC0408000)[0]

    def test_count_and_known_functions(self):
        self.assertEqual(len(self.rows), 39241)
        for name, addr in (("rk30_rmii_power_control", 0xC049A2C4), ("rk30_vmac_register_set", 0xC0498AFC),
                           ("usb20host_soft_reset", 0xC072B334), ("usb20host_phy_suspend", 0xC072B254),
                           ("usb20host_hw_init", 0xC072B42C), ("iomux_set", 0xC049D6AC)):
            self.assertEqual(self.syms[name], {addr}, name)

    def test_initcalls_point_at_their_functions(self):
        checked = 0
        for name, addrs in self.syms.items():
            m = re.match(r"__initcall_(\w+?)(\d|early)s?$", name)
            if m and m.group(1) in self.syms:
                for addr in addrs:
                    self.assertIn(self.word(addr), self.syms[m.group(1)], name)
                checked += 1
        self.assertGreater(checked, 500)

    def test_vendor_platform_data_tables(self):
        # usb20_host platform data: hw_init, phy_suspend, soft_reset, clock_init, clock_enable, power_enable
        host = [self.word(0xC0B78E04 + 4 * i) for i in range(6)]
        self.assertEqual(host, [min(self.syms[n]) for n in ("usb20host_hw_init", "usb20host_phy_suspend",
                                                        "usb20host_soft_reset", "usb20host_clock_init",
                                                        "usb20host_clock_enable", "usb20host_power_enable")])


if __name__ == "__main__":
    unittest.main()
