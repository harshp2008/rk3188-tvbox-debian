#!/usr/bin/env python3
"""Drive qemu-system-arm -M virt through the initramfs (test 4 onwards) and report.

Smoke test only (there is no RK3188 machine in QEMU): the kernel is the
QEMU build of tools/qemu-smoke.sh (same source, patches, fragment and
initramfs as the box kernel, plus kernel/qemu-virt.config). The serial
console is QEMU's stdio; this script waits for lines and types commands.

Scenarios
  noroot  no disk: init must run to the busybox shell; check the kernel
          (release, cgroup2 controllers, nf_tables, printk level)
  stay    no disk: ENTER during the rootfs wait must stop init in a shell
  debian  --disk = COPY of the first-stage rootfs image (virtio-scsi ->
          /dev/sda), with tools/fetch-nft-debs.sh output copied to /root/nft
          (debugfs -w): init must run debootstrap --second-stage + firstboot
          (or, on a finished disk, switch at once), systemd must autologin
          root on the console; then is-system-running, failed units, cgroup2,
          dpkg -i the nftables debs, nft -f the default-deny ruleset, poweroff
  nft     the same nftables checks from the initramfs shell in a chroot
          (ENTER at the switch window), for a disk whose systemd does not boot
  (test 5) debian also checks: 32 KiB request cap on sda, e2fsck -p before
          the mount, systemd-fsck-root skipped by the initramfs drop-in, no
          "Device or resource busy" in its journal
  fsckfix --disk = COPY of an installed disk with a wrong free-blocks count
          (debugfs ssv): init's e2fsck -p must repair it (exit 1) and mount;
          ENTER at the switch window, then e2fsck -n must find it clean
  fsckstop --disk = small ext4 "rootfs" with the root inode cleared: e2fsck -p
          must give up (exit 4) and init must NOT mount it; e2fsck in the
          rescue shell must run without LD_LIBRARY_PATH
  (test 6) noroot/debian also check: kuser helpers present (kuser-check),
          the run-time knobs /sys/module/{dwc2,clk_rk3188}/parameters exist,
          and in Debian the debug kit in /run/rk3188/bin
--tag = the expected kernel release tag (default kiui-test8).
Exit code 0 = every check passed. The whole console goes to --log.
"""
import argparse
import os
import re
import selectors
import subprocess
import sys
import time


ANSI = re.compile(r"\x1b(\[[0-9;?!]*[A-Za-z]|\][^\x07]*\x07|[()][A-Z0-9])")


# The QEMU serial console: wait for output, type commands.
class Console:
    def __init__(self, cmd, log):
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, bufsize=0)
        self.sel = selectors.DefaultSelector()
        self.sel.register(self.p.stdout, selectors.EVENT_READ)
        self.buf = ""
        self.pending = ""
        self.pos = 0          # expect() searches from here
        self.log = open(log, "w", errors="replace")
        self.t0 = time.time()

    def _pump(self, timeout):
        for _key, _ in self.sel.select(timeout):
            data = os.read(self.p.stdout.fileno(), 65536)
            if not data:
                return False
            text = data.decode("utf-8", "replace").replace("\r", "")
            self.log.write(text)
            # terminal control (colours, bracketed paste, cursor queries) out of
            # the searchable buffer; the log keeps it
            # a sequence may be split across two reads: hold back an
            # unfinished one until the next chunk
            text = self.pending + text
            self.pending = ""
            i = text.rfind("\x1b")
            if i != -1 and not ANSI.match(text, i) and len(text) - i < 64:
                self.pending, text = text[i:], text[:i]
            self.buf += ANSI.sub("", text)
            self.log.flush()
        return self.p.poll() is None or True

    # Wait until the console output matches pattern; TimeoutError if it does not.
    def expect(self, pattern, timeout, progress=None):
        rx = re.compile(pattern, re.M)
        end = time.time() + timeout
        last = time.time()
        while time.time() < end:
            m = rx.search(self.buf, self.pos)
            if m:
                self.pos = m.end()
                return m
            if self.p.poll() is not None:
                self._pump(0.1)
                m = rx.search(self.buf, self.pos)
                if m:
                    self.pos = m.end()
                    return m
                raise RuntimeError("QEMU exited (rc %s) while waiting for %r" % (self.p.returncode, pattern))
            self._pump(0.5)
            if progress and time.time() - last > progress:
                last = time.time()
                tail = self.buf[-200:].strip().splitlines()
                print("  [%5.0f s] still waiting for %r; last line: %s" %
                      (time.time() - self.t0, pattern, tail[-1][:100] if tail else ""), flush=True)
        raise TimeoutError("timeout (%d s) waiting for %r" % (timeout, pattern))

    # Type text on the console.
    def send(self, text):
        self.p.stdin.write(text.encode())
        self.p.stdin.flush()

    def run(self, cmd, timeout=120):
        """type a shell command, return its output (between markers)"""
        tag = "Q%d" % int(time.time() * 1000 % 1e8)
        self.send("echo %s-B; %s; echo %s-E rc=$?\n" % (tag, cmd, tag))
        self.expect(r"^%s-B$" % tag, timeout)
        start = self.pos
        m = self.expect(r"^%s-E rc=(\d+)$" % tag, timeout)
        return self.buf[start:m.start()].strip("\n"), int(m.group(1))

    # Wait for QEMU to exit (kill it after timeout) and close the log.
    def close(self, timeout=60):
        try:
            self.p.wait(timeout)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self._pump(0.1)
        self.log.close()


# The qemu-system-arm command line for the chosen kernel and disk.
def qemu_cmd(a):
    cmd = [a.qemu, "-M", "virt", "-cpu", "cortex-a15", "-smp", "4", "-m", "2048",
           "-kernel", a.kernel, "-display", "none", "-serial", "stdio", "-monitor", "none",
           "-no-reboot", "-nic", "none"]
    if a.disk:
        cmd += ["-device", "virtio-scsi-device,id=scsi0",
                "-drive", "if=none,id=d0,format=raw,cache=unsafe,file=" + a.disk,
                "-device", "scsi-hd,drive=d0,bus=scsi0.0"]
    return cmd


# Collects named pass/fail checks and prints each one.
class Checks:
    def __init__(self):
        self.results = []

    def __call__(self, name, ok, detail=""):
        self.results.append((name, bool(ok), detail))
        print("  %-4s %s%s" % ("OK" if ok else "FAIL", name, (": " + detail) if detail else ""), flush=True)

    # True if every check so far passed.
    def ok(self):
        return all(r[1] for r in self.results)


# Wait for the initramfs rescue shell prompt.
def shell_ready(c):
    c.expect(r"starting a busybox shell on the console", 60)
    time.sleep(2)
    c.send("\n")
    c.expect(r"# $", 30)


TAG = "kiui-test8"


# Kernel features the initramfs needs, checked from its shell.
def kernel_checks(c, chk):
    out, _ = c.run("uname -r")
    chk("kernel release", TAG in out, out)
    out, _ = c.run("cat /proc/sys/kernel/printk")
    chk("console loglevel 8 in the initramfs", out.split()[0] == "8", out)
    out, rc = c.run("mkdir -p /tmp/cg && mount -t cgroup2 none /tmp/cg && cat /tmp/cg/cgroup.controllers")
    ctl = out.split()
    chk("cgroup2 controllers cpu memory pids", rc == 0 and {"cpu", "memory", "pids"} <= set(ctl), out)
    out, rc = c.run("cat /proc/pressure/memory")
    chk("PSI /proc/pressure/memory", rc == 0 and "avg10" in out, out.splitlines()[0] if out else "")
    out, rc = c.run("ls /proc/sys/net/netfilter/ | head -n 3; cat /proc/sys/net/netfilter/nf_conntrack_max")
    chk("netfilter + conntrack sysctls", rc == 0 and out.strip().splitlines()[-1].isdigit(), out.replace("\n", " "))
    out, rc = c.run("cat /proc/sys/net/core/default_qdisc; ls /sys/fs/bpf 2>&1 | head -n 1; grep -c . /proc/keys")
    chk("qdisc/keys present", rc == 0, out.replace("\n", " "))
    if TAG not in ("kiui-test4", "kiui-test5"):
        test6_kernel_checks(c, chk, "kuser-check")


# The kuser-helper checks added for test 6.
def test6_kernel_checks(c, chk, kuser):
    out, rc = c.run(kuser)
    chk("kuser helpers (CONFIG_KUSER_HELPERS=y): " + kuser,
        rc == 0 and "cmpxchg ok" in out and out.rstrip().endswith("- OK"), out)
    out, rc = c.run("dmesg | grep -c 'KUSER_HELPERS disabled'")
    chk("no 'KUSER_HELPERS disabled' in dmesg", out.strip().splitlines()[-1] == "0", out)
    out, rc = c.run("cat /sys/module/clk_rk3188/parameters/restart_mode "
                    "/sys/module/dwc2/parameters/rk_host_fifo; echo end")
    lines = out.splitlines()
    # test 12 made mainline FST (0) the default restart_mode (was 1 in test 6)
    chk("restart_mode = 0 (test 12 default) and rk_host_fifo empty (reset values)",
        rc == 0 and lines[:3] == ["0", "", "end"], out.replace("\n", " | "))
    if TAG not in ("kiui-test4", "kiui-test5", "kiui-test6"):
        # test 7: EMAC knobs exist (built in; no EMAC in QEMU, so no device)
        out, rc = c.run("cat /sys/module/emac_rockchip/parameters/qos_peri "
                        "/sys/module/emac_rockchip/parameters/qos_cpu "
                        "/sys/module/emac_rockchip/parameters/msch_readlatency "
                        "/sys/module/arc_emac/parameters/pollrate; echo end")
        lines = out.splitlines()
        chk("test-7 EMAC parameters: qos_peri 10, qos_cpu 0, msch_readlatency 63, pollrate 0",
            rc == 0 and lines[:5] == ["10", "0", "63", "0", "end"], out.replace("\n", " | "))


# No root filesystem anywhere: init must end in the rescue shell.
def scenario_noroot(c, chk):
    c.expect(r"\[init\] usb: no 101c0000\.usb platform device", 300)
    chk("USB host section skipped cleanly (no such device in QEMU)", True)
    # test 17: root choice (eMMC first, pen drive fallback); QEMU has neither.
    # test 18: no USB disk -> 5 s first look, 10 s eMMC, 30 s pen fallback
    c.expect(r"\[init\] root: no pen drive: no USB disk at all after 5 s", 120)
    c.expect(r"\[init\] root: no eMMC root .* after 10 s", 60)
    c.expect(r"\[init\] root order: pen", 30)
    c.expect(r"\[init\] eMMC root not usable: waiting for the pen drive up to 30 s", 30)
    c.expect(r"\[init\] root: no pen drive \(LABEL=rootfs\) after the 30 s fallback wait", 90)
    c.expect(r"\[init\] NO root filesystem found", 30)
    chk("root wait ends after 5 s (pen) + 10 s (eMMC) + 30 s (pen fallback) without a disk", True)
    shell_ready(c)
    kernel_checks(c, chk)
    out, rc = c.run("ls -l /init /bin/sh /sbin/switch_root /bin/busybox /bin/diag /bin/mii | wc -l")
    chk("rescue shell path: /bin/sh, switch_root, busybox, diag, mii", out.strip() == "6", out)
    c.send("poweroff -f\n")


# ENTER during the wait stops init in the rescue shell.
def scenario_stay(c, chk):
    c.expect(r"\[init\] press ENTER within that time to stay", 300)
    c.send("\n")
    c.expect(r"\[init\] stopped on request", 30)
    chk("ENTER during the rootfs wait stops init", "NO root filesystem" not in c.buf, "")
    shell_ready(c)
    out, _ = c.run("test -e /run/stay && echo present")
    chk("/run/stay set", out.strip() == "present", out)
    c.send("poweroff -f\n")


# Wait for init to find the pen drive; True if the boot-from-pen override file was seen.
def pen_found(c, chk):
    # test 17: the pen drive is found first; with /rk3188-boot-from-pen it is
    # used at once, without it the (absent) eMMC is looked for, then the pen
    m = c.expect(r"\[init\] root: (override /rk3188-boot-from-pen found on the pen drive /dev/sda|pen drive /dev/sda present, no /rk3188-boot-from-pen)", 300)
    chk("pen drive /dev/sda found (LABEL=rootfs)", True, m.group(1))
    if "override" not in m.group(1):
        c.expect(r"\[init\] root: no eMMC root .* after 10 s", 60)
    c.expect(r"\[init\] root order: pen", 30)
    return "override" in m.group(1)


# Boot the Debian root filesystem from the USB disk and check it.
def scenario_debian(c, chk):
    override = pen_found(c, chk)
    chk("override file %s" % ("seen" if override else "absent"), True)
    if TAG != "kiui-test4":
        m = c.expect(r"\[init\] usb cap: sda max_sectors_kb (\d+) -> (\d+)", 60)
        chk("32 KiB request cap on sda before any I/O", m.group(2) == "32", m.group(0))
        m = c.expect(r"\[init\] fsck: exit (\d+)", 600)
        chk("e2fsck -p ran before the mount (exit 0..3)", m.group(1) in "0123", m.group(0))
        c.expect(r"\[init\] root: pen /dev/sda: checked and mounted read-only on /newroot", 60)
    m = c.expect(r"\[init\] (FIRST BOOT: /sbin/init is missing|FIRST BOOT: running rk3188-firstboot|switching to)", 120)
    if "switching" in m.group(1):
        # a disk that was finished by an earlier run: the normal second boot
        chk("image already installed: no second stage, straight to the switch", True)
    else:
        chk("second stage started because /sbin/init is missing", "init is missing" in m.group(1), m.group(1))
    if "switching" not in m.group(1):
        m = c.expect(r"\[init\] (first boot finished OK|FIRST BOOT FAILED.*)$", 6 * 3600, progress=300)
        chk("second stage + firstboot finished", "finished OK" in m.group(1), m.group(1))
        chk("no futex abort", "futex facility" not in c.buf)
        if "FAILED" in m.group(1):
            return
        c.expect(r"\[init\] switching to /dev/sda:/sbin/init", 120)
    # the image's serial-getty@ drop-in logs root in on every serial console
    m = c.expect(r"(rk3188-box:~# *$|login: *$|Kernel panic|Freezing execution)", 3600, progress=300)
    chk("systemd started a root shell on the console (autologin)", "~#" in m.group(1), m.group(1))
    for pat in ("futex facility", "Kernel panic", "Oops"):
        chk("no '%s' on the console" % pat, pat not in c.buf)
    if "~#" not in m.group(1):
        c.p.kill()
        return
    debian_checks(c, chk)


# Checks run inside the booted Debian.
def debian_checks(c, chk):
    c.run("export SYSTEMD_PAGER= SYSTEMD_COLORS=0 TERM=dumb")
    out, _ = c.run("uname -r; cat /etc/debian_version")
    chk("Debian on the %s config" % TAG, TAG in out, out.replace("\n", " "))
    out, _ = c.run("timeout 600 systemctl is-system-running --wait", 700)
    state = out.strip().splitlines()[-1] if out.strip() else ""
    chk("systemctl is-system-running", state == "running", state)
    out, _ = c.run("systemctl --failed --no-legend --plain")
    chk("no failed units", out.strip() == "", out.replace("\n", "; "))
    out, _ = c.run("cat /sys/fs/cgroup/cgroup.controllers; stat -fc %T /sys/fs/cgroup")
    chk("cgroup2 with cpu memory pids", {"cpu", "memory", "pids", "cgroup2fs"} <= set(out.split()), out)
    out, _ = c.run("journalctl -b -p warning --no-pager -q | grep -v -i -E 'pl011|virtio|qemu' | tail -n 25")
    print("  --- journal warnings and errors (this boot, last 25):\n" +
          "\n".join("      " + l for l in out.splitlines()), flush=True)
    out, rc = c.run("findmnt -no OPTIONS /; systemd-analyze 2>/dev/null | head -n 1")
    chk("root remounted rw by systemd", out.startswith("rw"), out.replace("\n", " | "))
    if TAG not in ("kiui-test4", "kiui-test5"):
        out, _ = c.run("ls /run/rk3188/bin | xargs")
        chk("debug kit handed to Debian in /run/rk3188/bin",
            {"busybox", "devmem", "diag", "mii", "kuser-check"} <= set(out.split()), out)
        test6_kernel_checks(c, chk, "/run/rk3188/bin/kuser-check")
    if TAG != "kiui-test4":
        out, _ = c.run("systemctl show -p ConditionResult --value systemd-fsck-root.service; "
                       "cat /run/systemd/system/systemd-fsck-root.service.d/10-rk3188-initramfs.conf | grep Condition")
        chk("systemd-fsck-root skipped (initramfs checked root)",
            out.splitlines()[0].strip() == "no" and "fsck-root-done" in out, out.replace("\n", " | "))
        out, _ = c.run("journalctl -b --no-pager -q | grep -c -i 'resource busy'")
        chk("no 'Device or resource busy' in this boot's journal", out.strip().splitlines()[-1] == "0", out)
        out, _ = c.run("tail -n 2 /run/rk3188/fsck.log; cat /sys/block/sda/queue/max_sectors_kb")
        chk("fsck log kept in /run; cap still 32 in Debian", out.strip().splitlines()[-1] == "32",
            out.replace("\n", " | "))
    # dpkg-deb unpacks with a decompressor thread: the futex path that aborted
    out, rc = c.run("dpkg -i /root/nft/*.deb > /root/nft/dpkg.log 2>&1; echo dpkg=$?; grep -c '^Setting up' /root/nft/dpkg.log", 1800)
    chk("dpkg -i nftables + libs (Debian armhf dpkg-deb)", "dpkg=0" in out, out.replace("\n", " "))
    out, rc = c.run("nft -f /root/nft/ruleset.nft", 300)
    chk("nft -f default-deny inet ruleset", rc == 0, out)
    out, rc = c.run("nft list ruleset", 300)
    for tok in ("policy drop", "ct state established,related accept", "ct state invalid",
                "limit rate 10/second", "log prefix", "reject with tcp reset",
                "reject with icmpx admin-prohibited", "counter packets"):
        chk("ruleset has '%s'" % tok, tok in out)
    out, rc = c.run("if command -v ping >/dev/null; then ping -c 1 -W 1 127.0.0.1 >/dev/null; else echo no-ping; fi")
    chk("loopback still works under the ruleset", rc == 0, "ping not installed: not checked" if "no-ping" in out else "")
    out, rc = c.run("nft flush ruleset; systemctl --failed --no-legend --plain | wc -l")
    c.send("systemctl poweroff\n")
    c.expect(r"(reboot: Power down|Power down|System halted)", 600)
    chk("clean poweroff", True)


# Load the firewall rules under the test kernel.
def scenario_nft(c, chk):
    c.expect(r"\[init\] press ENTER within 3 s to stay", 600)
    c.send("\n")
    c.expect(r"\[init\] stopped on request", 30)
    shell_ready(c)
    R = "/newroot"
    out, rc = c.run("mount -o remount,rw %s && for m in proc sys dev; do mount --bind /$m %s/$m; done" % (R, R))
    chk("remount rw + binds", rc == 0, out)
    out, rc = c.run("chroot %s sh -c 'dpkg -i /root/nft/*.deb >/root/nft/dpkg.log 2>&1; echo dpkg=$?; tail -n 3 /root/nft/dpkg.log'" % R, 1800)
    chk("dpkg -i nftables (chroot, Debian armhf userland)", "dpkg=0" in out, out.replace("\n", " | "))
    out, rc = c.run("chroot %s nft -f /root/nft/ruleset.nft" % R, 300)
    chk("nft -f default-deny ruleset", rc == 0, out)
    out, rc = c.run("chroot %s nft list ruleset" % R, 300)
    for tok in ("policy drop", "ct state established,related accept", "ct state invalid drop",
                "limit rate", "log prefix", "reject with", "counter packets"):
        chk("ruleset has '%s'" % tok, tok in out)
    out, rc = c.run("chroot %s nft list ruleset | grep -c 'chain'" % R)
    c.run("sync; umount %s/dev %s/sys %s/proc; mount -o remount,ro %s" % (R, R, R, R))
    c.send("poweroff -f\n")


# A damaged disk that e2fsck -p can repair is repaired and booted.
def scenario_fsckfix(c, chk):
    pen_found(c, chk)
    m = c.expect(r"\[init\] fsck: exit (\d+) \(([^)]*)\)", 900)
    chk("e2fsck -p repaired the damaged disk (exit 1)", m.group(1) == "1", m.group(0))
    chk("repair printed by e2fsck", re.search(r"(?i)free blocks count wrong|FIXED", c.buf) is not None)
    c.expect(r"\[init\] root: pen /dev/sda: checked and mounted read-only on /newroot", 60)
    c.expect(r"\[init\] press ENTER within 3 s to stay", 600)
    c.send("\n")
    c.expect(r"\[init\] stopped on request", 30)
    shell_ready(c)
    out, rc = c.run("cat /run/systemd/system/systemd-fsck-root.service.d/10-rk3188-initramfs.conf")
    chk("drop-in for systemd written", "ConditionPathExists=!/run/rk3188/fsck-root-done" in out, out)
    out, rc = c.run("umount /newroot && e2fsck -n /dev/sda > /tmp/n.log 2>&1; echo rc=$?; tail -n 1 /tmp/n.log")
    chk("filesystem clean after the repair (e2fsck -n)", "rc=0" in out and "clean" in out, out.replace("\n", " | "))
    c.send("poweroff -f\n")


# A disk that e2fsck -p cannot repair is not used.
def scenario_fsckstop(c, chk):
    pen_found(c, chk)
    m = c.expect(r"\[init\] fsck: exit (\d+)", 300)
    chk("e2fsck -p gives up on a cleared root inode (exit 4)", m.group(1) == "4", m.group(0))
    c.expect(r"\[init\] root: pen /dev/sda: e2fsck left errors, not used", 30)
    c.expect(r"\[init\] no usable root \(tried: pen\)", 30)
    chk("init does not mount the damaged filesystem", True)
    shell_ready(c)
    out, rc = c.run("grep -c ' /newroot ' /proc/mounts; test -e /run/rk3188/fsck-root-done && echo marker")
    chk("nothing mounted on /newroot, no 'checked' marker", out.strip() == "0", out.replace("\n", " | "))
    out, rc = c.run("e2fsck -V 2>&1 | head -n 1; e2fsck -n /dev/sda >/dev/null 2>&1; echo rc=$?")
    # 12 = 4 (errors left) + 8 (-n cannot proceed without a root inode), as on the host
    m = re.search(r"rc=(\d+)", out)
    chk("e2fsck runs from the rescue shell without LD_LIBRARY_PATH and sees the damage",
        "e2fsck 1.47.2" in out and m is not None and int(m.group(1)) & 4, out.replace("\n", " | "))
    c.send("poweroff -f\n")


def main():
    global TAG
    ap = argparse.ArgumentParser()
    ap.add_argument("scenario", choices=["noroot", "stay", "debian", "nft", "fsckfix", "fsckstop"])
    ap.add_argument("--tag", default=TAG)
    ap.add_argument("--qemu", required=True)
    ap.add_argument("--kernel", required=True)
    ap.add_argument("--disk")
    ap.add_argument("--log", required=True)
    a = ap.parse_args()
    TAG = a.tag
    if a.scenario in ("debian", "nft", "fsckfix", "fsckstop") and not a.disk:
        ap.error("this scenario needs --disk")
    chk = Checks()
    print("scenario %s: %s" % (a.scenario, " ".join(qemu_cmd(a))), flush=True)
    c = Console(qemu_cmd(a), a.log)
    try:
        globals()["scenario_" + a.scenario](c, chk)
    except (TimeoutError, RuntimeError) as e:
        chk("scenario ran to the end", False, str(e))
    finally:
        c.close()
    print("console log: %s (%d lines, %.0f s)" % (a.log, c.buf.count("\n"), time.time() - c.t0))
    print("RESULT %s: %s" % (a.scenario, "PASS" if chk.ok() else "FAIL"))
    return 0 if chk.ok() else 1


if __name__ == "__main__":
    sys.exit(main())
