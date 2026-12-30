#!/usr/bin/env python3
"""Static checks of the initramfs /init (test 4 since 2026-12-01 18:00), the
Debian rootfs overlay and recipe, the test-2 kernel config and the local
kernel patch. Pure python, laptop only."""
import os
import re
import stat
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# Text of a repo file, given as path parts.
def read(*p):
    with open(os.path.join(ROOT, *p)) as f:
        return f.read()


# initramfs/init: root search, eMMC limits, USB gadget, first boot.
class TestInit(unittest.TestCase):
    def setUp(self):
        self.init = read("initramfs", "init")

    def test_rootfs_search(self):
        # test 4: the pen drive (whole-device ext4 or its first partition);
        # test 17: the search moved to root-choice.sh (eMMC first, pen fallback)
        rc = read("initramfs", "root-choice.sh")
        self.assertIn('CANDIDATES="/dev/sda /dev/sda1"', self.init)
        self.assertIn('PEN_CANDIDATES=${PEN_CANDIDATES:-"/dev/sda /dev/sda1"}', rc)
        self.assertIn("PEN_WAIT=${PEN_WAIT:-30}", rc)
        self.assertIn('LABEL="rootfs"', rc)
        # failure path prints USB devices and USB dmesg lines
        self.assertIn("lsusb", self.init)
        self.assertIn("/sys/bus/usb/devices", self.init)
        self.assertRegex(self.init, r"dmesg \| grep -i -E 'usb")
        self.assertIn("R=/newroot", self.init)
        self.assertIn('exec switch_root "$R" /sbin/init', self.init)

    def test_emmc_only_the_emmcroot_partition(self):
        # test 4-16: no mmcblk at all; test 17: the only eMMC device named is
        # the emmcroot partition (the kernel guard lets only it be written),
        # never the whole card or the SD slot; still no destructive tools
        rc = read("initramfs", "root-choice.sh")
        both = self.init + rc
        self.assertEqual(set(re.findall(r"mmcblk\w*", both)), {"mmcblk1p10"})
        self.assertNotRegex(both, r"\bdd\s+(if|of)=")
        self.assertNotRegex(both, r"\bmkfs|mke2fs|wipefs|fdisk|sfdisk|parted")

    def test_gadget(self):
        self.assertIn("192.168.7.2/24", self.init)
        self.assertIn("functions/ecm.usb0", self.init)
        self.assertIn("functions/acm.GS0", self.init)
        self.assertIn("/sys/class/udc", self.init)

    def test_first_boot(self):
        self.assertIn("/debootstrap/debootstrap --second-stage", self.init)
        self.assertIn("/usr/local/sbin/rk3188-firstboot", self.init)
        self.assertIn("var/lib/rk3188/firstboot-done", self.init)
        # it goes back to read-only before handing over to systemd
        self.assertIn('mount -o remount,ro "$R"', self.init)

    def test_os_release(self):
        m = re.search(r'VERSION="test(\d+)', read("initramfs", "os-release"))
        self.assertGreaterEqual(int(m.group(1)), 8)


# The files laid over Debian: nothing secret, the services they enable.
class TestRootfsOverlay(unittest.TestCase):
    OV = os.path.join(ROOT, "rootfs", "overlay")

    def test_files(self):
        self.assertEqual(read("rootfs", "overlay", "etc", "hostname").strip(), "rk3188-box")
        self.assertRegex(read("rootfs", "overlay", "etc", "fstab"), r"(?m)^LABEL=rootfs\s+/\s+ext4")
        usb0 = read("rootfs", "overlay", "etc", "systemd", "network", "10-usb0.network")
        self.assertIn("Name=usb0", usb0)
        self.assertIn("Address=192.168.7.2/24", usb0)
        self.assertNotIn("Gateway", usb0)
        eth0 = read("rootfs", "overlay", "etc", "systemd", "network", "20-eth0.network")
        self.assertIn("Name=eth0", eth0)
        self.assertIn("DHCP=yes", eth0)

    def test_ssh_key_only(self):
        c = read("rootfs", "overlay", "etc", "ssh", "sshd_config.d", "10-rk3188.conf")
        self.assertRegex(c, r"(?m)^PasswordAuthentication no$")
        self.assertRegex(c, r"(?m)^PermitRootLogin prohibit-password$")
        self.assertRegex(c, r"(?m)^KbdInteractiveAuthentication no$")

    def test_no_passwords_or_private_keys(self):
        for d, _, files in os.walk(self.OV):
            for f in files:
                p = os.path.join(d, f)
                with open(p, errors="replace") as fh:
                    t = fh.read()
                self.assertNotRegex(t, r"\$(1|5|6|y|2b)\$[^ ]{8,}", p)   # crypt hashes
                self.assertNotIn("PRIVATE KEY", t, p)
                self.assertNotRegex(t, r"chpasswd|usermod -p|passwd [a-z]+ *<", p)

    def test_ttygs0_stop(self):
        # 2026-12-03: the ttyGS0 autologin session stalled reboots (90 s stop
        # timeout; 15 s u_serial close waits). Helper unit + drop-ins + script.
        sysd = ("rootfs", "overlay", "etc", "systemd", "system")
        dropin = read(*sysd, "serial-getty@ttyGS0.service.d", "20-rk3188-stop-session.conf")
        self.assertRegex(dropin, r"(?m)^Wants=rk3188-ttyGS0-hangup\.service$")
        self.assertRegex(dropin, r"(?m)^TimeoutStopSec=10s$")
        self.assertNotRegex(dropin, r"(?m)^ExecStop")      # would run on the stuck tty
        unit = read(*sysd, "rk3188-ttyGS0-hangup.service")
        for line in ("PartOf=serial-getty@ttyGS0.service", "After=serial-getty@ttyGS0.service",
                     "Type=oneshot", "RemainAfterExit=yes", "StandardInput=null",
                     "ExecStop=/usr/local/sbin/rk3188-tty-hangup ttyGS0"):
            self.assertRegex(unit, r"(?m)^" + re.escape(line) + r"$")
        self.assertNotRegex(unit, r"(?m)^(TTYPath|StandardInput=tty)")
        scope = read(*sysd, "session-.scope.d", "20-rk3188-ttyGS0-order.conf")
        self.assertRegex(scope, r"(?m)^Before=rk3188-ttyGS0-hangup\.service$")
        sb = os.path.join(self.OV, "usr", "local", "sbin", "rk3188-tty-hangup")
        self.assertTrue(os.stat(sb).st_mode & stat.S_IXUSR)
        t = read("rootfs", "overlay", "usr", "local", "sbin", "rk3188-tty-hangup")
        self.assertTrue(t.startswith("#!/usr/bin/perl\n"))
        self.assertIn("is-system-running", t)
        self.assertIn('"disconnect\\n"', t)                # only at shutdown
        self.assertIn("O_NOCTTY", t)
        self.assertNotIn('"connect\\n"', t)
        b = read("tools", "build-rootfs.sh")
        self.assertIn('chmod 755 "$TREE/usr/local/sbin/rk3188-firstboot" "$TREE/usr/local/sbin/rk3188-tty-hangup"', b)

    def test_firstboot(self):
        fb = os.path.join(self.OV, "usr", "local", "sbin", "rk3188-firstboot")
        self.assertTrue(os.stat(fb).st_mode & stat.S_IXUSR)
        t = read("rootfs", "overlay", "usr", "local", "sbin", "rk3188-firstboot")
        self.assertIn("passwd -l root", t)
        for u in ("systemd-networkd.service", "ssh.service", "serial-getty@ttyS2.service",
                  "serial-getty@ttyGS0.service"):
            self.assertIn(u, t)
        self.assertIn("firstboot-done", t)
        # samba: no share sections in the replacement smb.conf
        smb = t.split("cat > /etc/samba/smb.conf <<'EOF'")[1].split("\nEOF")[0]
        self.assertEqual(re.findall(r"(?m)^\[([^\]]+)\]", smb), ["global"])


# The rootfs and pen drive scripts need no root and refuse unsafe input.
class TestRecipes(unittest.TestCase):
    def test_build_rootfs_rootless(self):
        t = read("tools", "build-rootfs.sh")
        code = "\n".join(l for l in t.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotRegex(code, r"\bsudo\b")
        self.assertIn("fakeroot -s", code)
        self.assertIn("--foreign", code)
        self.assertIn("-L \"$LABEL\"", code)
        self.assertIn("IMG_SIZE=8G", code)
        self.assertIn('"$HOME"/.ssh/*.pub', code)
        self.assertIn("umask 022", code)

    def test_add_key_refuses_private(self):
        t = read("tools", "rootfs-add-key.sh")
        self.assertIn("*.pub) ;;", t)
        self.assertIn("PRIVATE KEY", t)

    def test_pendrive_guard_readonly(self):
        t = read("tools", "pendrive-guard.sh")
        code = "\n".join(l for l in t.splitlines()
                         if not l.lstrip().startswith("#") and "echo" not in l)
        self.assertNotRegex(code, r"\bdd\b|\bsudo\b|wipefs|mkfs")
        self.assertIn("MIN=28000000000", t)


# The wanted config symbols and local patch are in the final kernel config.
class TestKernelConfig(unittest.TestCase):
    def test_fragment_symbols_in_final_config(self):
        cfg = read("kernel", "config-6.18.66-kiui-test2")
        for sym in ("CONFIG_USB_DWC2_DUAL_ROLE=y", "CONFIG_USB_GADGET=y", "CONFIG_USB_CONFIGFS=y",
                    "CONFIG_USB_CONFIGFS_ECM=y", "CONFIG_USB_CONFIGFS_NCM=y", "CONFIG_USB_CONFIGFS_ACM=y",
                    "CONFIG_USB_STORAGE=y", "CONFIG_USB_UAS=y", "CONFIG_BLK_DEV_SD=y", "CONFIG_EXT4_FS=y",
                    "CONFIG_PHY_ROCKCHIP_USB=y", "CONFIG_CGROUPS=y", "CONFIG_INOTIFY_USER=y",
                    "CONFIG_AUTOFS_FS=y", "CONFIG_DEVTMPFS=y", "CONFIG_FHANDLE=y", "CONFIG_IPV6=y",
                    "CONFIG_EMAC_ROCKCHIP=y", 'CONFIG_LOCALVERSION="-kiui-test2"'):
            self.assertIn(sym + "\n", cfg, sym)
        self.assertIn("# CONFIG_MODULES is not set", cfg)

    def test_patch_present(self):
        p = read("kernel", "patches", "0001-phy-rockchip-usb-release-soft-control-on-power-on.patch")
        self.assertIn("UOC_CON2_SOFT_CON_SEL, 0", p)
        self.assertTrue(p.startswith("--- a/drivers/phy/rockchip/phy-rockchip-usb.c"))


if __name__ == "__main__":
    unittest.main()
