# SPDX-License-Identifier: MIT
"""Shared helpers for the safe-test toolkit (doctor.py, emmc-backup.py,
flash-boot.py). Standard library only.

Every call to rkflashtool goes through the Rk class, which only lets through the
commands a tool was built with. The read-only tools are built without "w", and
the flasher's "w" is checked against the one sector range it may write.
"""
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DEFAULT_BOARD = os.path.join(REPO, "boards", "kaiboer-kiui-3188")
SECTOR = 512
# rkflashtool 5.2 moves data in 16 KiB blocks: on the real box `r 0 8` returned
# 32 sectors (2026-12-03). Reads are rounded up and trimmed here; writes must be
# whole, aligned blocks so nothing past the requested range can be written.
RK_BLOCK = 0x20

# rkflashtool commands by effect (rkflashtool v5.2 usage text). These tools
# use v (chip version) and r (read flash), and w (write an LBA range) only in
# the flasher. n (flash info) and p (parameters) only read too.
NEVER_CMDS = {"P", "e", "j", "M", "B", "l", "L", "b", "m", "i"}  # never sent by these tools


class SafetyError(Exception):
    """A check failed: the tool stops and writes nothing."""


# Print why the tool refuses and exit.
def die(msg, code=2):
    print("REFUSED: " + msg, file=sys.stderr)
    sys.exit(code)


# --------------------------------------------------------------- board files
def load_board(board_dir):
    conf = {}
    path = os.path.join(board_dir, "board.conf")
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            k, _, v = line.partition("=")
            conf[k.strip()] = v.strip()
    for k in ("USB_ID", "FW_PART_OFFSET", "EMMC_SECTORS", "BOOT_NAME", "BOOT_OFFSET", "BOOT_SECTORS"):
        if k not in conf:
            raise SafetyError("%s: %s missing" % (path, k))
    for k in ("FW_PART_OFFSET", "EMMC_SECTORS", "BOOT_OFFSET", "BOOT_SECTORS"):
        conf[k] = int(conf[k], 0)
    conf["dir"] = board_dir
    with open(os.path.join(board_dir, "parameter.txt")) as f:
        conf["parameter"] = f.read()
    conf["parts"] = parse_mtdparts(conf["parameter"])
    return conf


# The loader-banner lines a board must (or should) show, from loader-banner.txt.
def load_banner_rules(board_dir):
    rules = []
    with open(os.path.join(board_dir, "loader-banner.txt")) as f:
        for line in f:
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            label, rx, req, why = [x.strip() for x in line.split("|", 3)]
            rules.append((label, rx, req == "yes", why))
    return rules


# ------------------------------------------------------- parameter block (PARM)
def parse_mtdparts(text):
    """[(name, offset, size_or_None)] from the 'mtdparts=rk29xxnand:...' in a
    Rockchip parameter text. Offsets/sizes in sectors, relative to FwPartOffset."""
    m = re.search(r"mtdparts=[^:\s]+:(\S+)", text)
    if not m:
        raise SafetyError("no mtdparts= in the parameter block")
    parts = []
    for item in m.group(1).split(","):
        pm = re.fullmatch(r"(-|0x[0-9a-fA-F]+)@(0x[0-9a-fA-F]+)\(([^)]+)\)", item)
        if not pm:
            raise SafetyError("cannot parse mtdparts item %r" % item)
        size = None if pm.group(1) == "-" else int(pm.group(1), 16)
        parts.append((pm.group(3), int(pm.group(2), 16), size))
    return parts


def parameter_fields(text):
    """KEY: value lines of a parameter text, CMDLINE without mtdparts."""
    out = {}
    for line in text.splitlines():
        if ":" in line and not line.startswith("#"):
            k, _, v = line.partition(":")
            out[k.strip()] = v.strip()
    return out


def parse_parm_block(data):
    """The parameter text from a raw PARM block (as read with rkflashtool r 0 N)
    or from plain text (as printed by rkflashtool p). Checks the CRC when raw."""
    if data[:4] == b"PARM":
        n = struct.unpack_from("<I", data, 4)[0]
        if n <= 0 or 8 + n + 4 > len(data):
            raise SafetyError("PARM length %d does not fit in %d bytes" % (n, len(data)))
        text = data[8:8 + n]
        stored = struct.unpack_from("<I", data, 8 + n)[0]
        sys.path.insert(0, os.path.join(REPO, "tools"))
        import rkimg  # noqa: E402  (Rockchip CRC32, same as rkflashtool's rkcrc)
        calc = rkimg.rkcrc32(text)
        return text.decode("latin1"), (stored == calc), stored, calc
    return data.decode("latin1"), None, None, None


def compare_layout(found, known):
    """Rows (name, status, found, known) comparing two mtdparts lists."""
    kd = {n: (o, s) for n, o, s in known}
    fd = {n: (o, s) for n, o, s in found}
    rows = []
    for n, o, s in known:
        if n not in fd:
            rows.append((n, "MISSING", None, (o, s)))
        elif fd[n] == (o, s):
            rows.append((n, "MATCH", fd[n], (o, s)))
        else:
            rows.append((n, "DIFFERS", fd[n], (o, s)))
    for n, o, s in found:
        if n not in kd:
            rows.append((n, "EXTRA", (o, s), None))
    return rows


# One partition as text: offset, eMMC sector and size.
def fmt_part(t, fw):
    if t is None:
        return "-"
    o, s = t
    size = "rest of card" if s is None else "0x%x (%s)" % (s, human(s * SECTOR))
    return "offset 0x%x (eMMC sector 0x%x), size %s" % (o, o + fw, size)


# A byte count as B, KiB, MiB or GiB.
def human(nbytes):
    for unit in ("B", "KiB", "MiB", "GiB"):
        if nbytes < 1024 or unit == "GiB":
            return ("%d %s" % (nbytes, unit)) if unit == "B" else ("%.2f %s" % (nbytes, unit)).replace(".00 ", " ")
        nbytes /= 1024.0


# ------------------------------------------------------------------ USB check
def usb_devices(usb_id):
    lsusb = os.environ.get("LSUSB", "lsusb")
    if not shutil.which(lsusb):
        raise SafetyError("lsusb not found (package usbutils)")
    out = subprocess.run([lsusb], capture_output=True, text=True).stdout
    return [l for l in out.splitlines() if (" ID %s " % usb_id) in l + " "]


# ------------------------------------------------------------ rkflashtool wrapper
class Rk:
    """rkflashtool with an allow-list. write_range=(first, count) in rkflashtool
    sectors limits every 'w' to that range."""

    def __init__(self, allowed, write_range=None, log=print):
        bad = set(allowed) & NEVER_CMDS
        if bad:
            raise SafetyError("internal: tool asked for forbidden rkflashtool commands %s" % sorted(bad))
        if "w" in allowed and write_range is None:
            raise SafetyError("internal: write allowed without a write range")
        self.allowed = set(allowed)
        self._wrange = write_range
        self.exe = os.environ.get("RKFLASHTOOL", "rkflashtool")
        self.log = log
        if not shutil.which(self.exe):
            raise SafetyError("rkflashtool not found (Debian/Ubuntu package rkflashtool)")

    def _check(self, args):
        cmd = args[0]
        if cmd not in self.allowed:
            raise SafetyError("rkflashtool %s is not allowed in this tool" % cmd)
        if cmd in ("r", "w"):
            if len(args) != 3:
                raise SafetyError("rkflashtool %s needs an explicit offset and count" % cmd)
            off, cnt = int(args[1], 0), int(args[2], 0)
            if cnt <= 0 or off < 0:
                raise SafetyError("bad range %s %s" % (args[1], args[2]))
            if cmd == "w":
                if off % RK_BLOCK or cnt % RK_BLOCK:
                    raise SafetyError("write 0x%x+0x%x is not whole 0x%x-sector blocks" % (off, cnt, RK_BLOCK))
                first, count = self._wrange
                if off < first or off + cnt > first + count:
                    raise SafetyError("write 0x%x+0x%x lies outside the allowed range 0x%x+0x%x"
                                      % (off, cnt, first, count))

    def read(self, args, out_path=None):
        """Run a read command; return bytes (or stream into out_path)."""
        self._check(args)
        self.log("  $ %s %s" % (os.path.basename(self.exe), " ".join(args)))
        if out_path:
            with open(out_path, "wb") as f:
                p = subprocess.run([self.exe] + args, stdout=f, stderr=subprocess.PIPE)
        else:
            p = subprocess.run([self.exe] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode != 0:
            raise SafetyError("rkflashtool %s failed (exit %d): %s"
                              % (" ".join(args), p.returncode, p.stderr.decode(errors="replace").strip()[-300:]))
        return None if out_path else p.stdout

    def read_range(self, off, cnt):
        """Exactly cnt sectors from offset off (rkflashtool returns whole blocks)."""
        want = -(-cnt // RK_BLOCK) * RK_BLOCK
        data = self.read(["r", "0x%x" % off, "0x%x" % want])
        if len(data) != want * SECTOR:
            raise SafetyError("read 0x%x+0x%x returned %d bytes, expected %d" % (off, want, len(data), want * SECTOR))
        return data[:cnt * SECTOR]

    def version(self):
        """'chip version: ...' (rkflashtool prints it on stderr)."""
        self._check(["v"])
        self.log("  $ %s v" % os.path.basename(self.exe))
        p = subprocess.run([self.exe, "v"], capture_output=True, text=True)
        lines = [l for l in (p.stdout + p.stderr).splitlines() if "chip version" in l]
        return lines[-1].split("info:", 1)[-1].strip() if lines else ""

    # Write data at sector off, only inside the allowed range.
    def write_range(self, off, data):
        if len(data) % SECTOR:
            raise SafetyError("internal: write data not sector aligned")
        cnt = len(data) // SECTOR
        args = ["w", "0x%x" % off, "0x%x" % cnt]
        self._check(args)
        self.log("  $ %s %s < (%d bytes)" % (os.path.basename(self.exe), " ".join(args), len(data)))
        p = subprocess.run([self.exe] + args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if p.returncode != 0:
            raise SafetyError("rkflashtool %s failed (exit %d): %s"
                              % (" ".join(args), p.returncode, p.stderr.decode(errors="replace").strip()[-300:]))


def read_parm(rk, sectors=RK_BLOCK):
    """Parameter text from rkflashtool offset 0 (raw PARM block, CRC checked)."""
    raw = rk.read_range(0, sectors)
    text, crc_ok, stored, calc = parse_parm_block(raw)
    if crc_ok is False:
        raise SafetyError("parameter block CRC mismatch (stored %08x, computed %08x)" % (stored, calc))
    return text


# ------------------------------------------------------------------- hashing
def sha256_file(path, limit=None):
    h = hashlib.sha256()
    left = limit
    with open(path, "rb") as f:
        while True:
            n = 1 << 20 if left is None else min(1 << 20, left)
            if n == 0:
                break
            b = f.read(n)
            if not b:
                break
            h.update(b)
            if left is not None:
                left -= len(b)
    return h.hexdigest()


# SHA-256 of a byte string, in hex.
def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


# The backup-info.json of a backup folder.
def read_backup_info(backup_dir):
    path = os.path.join(backup_dir, "backup-info.json")
    if not os.path.isfile(path):
        raise SafetyError("%s: no backup-info.json (make one with tools/safe/emmc-backup.py)" % backup_dir)
    with open(path) as f:
        return json.load(f)
