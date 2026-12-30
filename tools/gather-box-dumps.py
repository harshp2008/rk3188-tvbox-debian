#!/usr/bin/env python3
"""Read-only fact gathering from a box still on its stock Android firmware, over
ADB (section 3.2 of docs/experiments/2026-12-01_1044_first-test-kernel.md).

Every command here only READS (cat/ls/dmesg/id). Nothing is written to the
box. Output files go only under data/box-dumps/ of this repo. The exact
adb command lines are appended to data/box-dumps/ADB-COMMANDS.txt.
"""
import pathlib
import subprocess
import sys

SERIAL = "192.168.1.10:5555"
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = (ROOT / "data" / "box-dumps").resolve()

# (output file, remote command)  -- read-only commands only
DUMPS = [
    ("id.txt", "id"),
    ("dmesg.txt", "dmesg"),
    ("iomem.txt", "cat /proc/iomem"),
    ("interrupts.txt", "cat /proc/interrupts"),
    ("cpuinfo.txt", "cat /proc/cpuinfo"),
    ("meminfo.txt", "cat /proc/meminfo"),
    ("cmdline.txt", "cat /proc/cmdline"),
    ("mounts.txt", "cat /proc/mounts"),
    ("partitions.txt", "cat /proc/partitions"),
    ("gpio.txt", "cat /sys/kernel/debug/gpio"),
    ("clk_summary.txt", "cat /sys/kernel/debug/clk/clk_summary"),
    ("regulator_summary.txt", "cat /sys/kernel/debug/regulator/regulator_summary"),
    ("eth0-ls.txt", "ls /sys/class/net/eth0"),
    ("eth0-address.txt", "cat /sys/class/net/eth0/address"),
    ("regulators.txt", "for r in /sys/class/regulator/regulator.*; do echo == $r; "
     "cat $r/name $r/microvolts $r/state $r/num_users 2>&1; done"),
    ("debugfs-regulator.txt", "ls -R /sys/kernel/debug/regulator"),
    ("gpiochips.txt", "for g in /sys/class/gpio/gpiochip*; do echo == $g; cat $g/base $g/ngpio $g/label; done"),
    ("debugfs-mmc.txt", "for f in /sys/kernel/debug/mmc0/ios /sys/kernel/debug/mmc1/ios; do echo == $f; cat $f; done"),
    ("debugfs-usb.txt", "cat /sys/kernel/debug/usb/devices"),
    ("cpufreq.txt", "cd /sys/devices/system/cpu/cpu0/cpufreq && for f in *; do echo == $f; cat $f; done"),
    ("cpufreq-stats.txt", "cat /sys/devices/system/cpu/cpu0/cpufreq/stats/time_in_state"),
    ("proc-clocks.txt", "cat /proc/clocks"),
]

ALLOWED_VERBS = {"id", "dmesg", "cat", "ls", "for", "cd"}  # "for" loops above only cat


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    log = OUT / "ADB-COMMANDS.txt"
    names = sys.argv[1:] or [d[0] for d in DUMPS]
    with log.open("a") as lg:
        for name, cmd in DUMPS:
            if name not in names:
                continue
            assert cmd.split()[0] in ALLOWED_VERBS, cmd
            target = (OUT / name).resolve()
            assert target.parent == OUT, target
            argv = ["adb", "-s", SERIAL, "shell", cmd]
            lg.write(" ".join(argv) + f"   -> data/box-dumps/{name}\n")
            try:
                r = subprocess.run(argv, capture_output=True, timeout=30)
                data = r.stdout + r.stderr
            except subprocess.TimeoutExpired:
                data = b"<timeout>\n"
            target.write_bytes(data)
            print(f"{name}: {len(data)} bytes")


if __name__ == "__main__":
    main()
