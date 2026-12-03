# Adapting this project to your box with Claude Code

This project was built in sessions with Claude Code (an AI coding agent working
in this folder, with you approving its commands). You can do the same for your
own RK3188 box. The agent reads the repo, your serial logs and your box's
read-only dumps, and proposes changes; **you** decide what is written to the
box. Nothing here replaces your own judgement: a wrong write can brick a box.

## Hard requirements before you start

* **A UART serial console on the box** (3.3 V USB-serial adapter, 115200 8N1),
  with a capture of the stock firmware's power-on. Without it neither you nor
  the agent can see why a boot fails. Do not start without one.
* Loader mode and Mask ROM mode both reachable (README.md, "Recovery").
* A verified backup of YOUR box: `tools/safe/emmc-backup.py`.
* Linux laptop, ~10 GB free, `rkflashtool`, `python3`, `curl`, `gpg`, `xz`.

## Checklist: what usually differs on another board

- [ ] loader version and its banner (`Boot ver:`), DDR size and type
- [ ] partition layout (`tools/safe/doctor.py`), boot partition offset/size
- [ ] console UART (which of uart0..3 the header is)
- [ ] PMIC (ACT8846 here) and which regulator feeds what
- [ ] Ethernet PHY model, its reset GPIO, RMII clock in or out, PHY power regulator
- [ ] RMII TX timing (here a sampling offset of 5 on the RTL8201F)
- [ ] USB host/OTG port wiring and VBUS GPIOs
- [ ] eMMC: does it initialise with the default CMD1 argument
- [ ] the box's MAC address (`local.env`)
- [ ] the loader's reset/reboot expectations (reboots that hang are the classic RK3188 symptom)

## Prompt template

Copy this into Claude Code, started in your clone of this repo, and fill in
the brackets:

```text
I have an RK3188 TV box: [vendor and model, e.g. "Acme TVB-88"], stock
Android [version]. I want to adapt this repo to it, starting from the
first-test profile (docs/first-test-profile.md). Read README.md,
docs/porting.md and boards/kaiboer-kiui-3188/README.md first.

What I have:
- serial capture of a stock power-on: [path]
- output of tools/safe/doctor.py --serial-log [path]: [path or paste]
- verified backup: backups/[folder] (do not read the image unless I ask)
- read-only dumps from stock Android (adb shell): [paths: dmesg,
  /proc/iomem, regulator_summary, clk_summary, gpio, cpuinfo]

Rules:
- Do NOT write to the box or flash anything. You may only build on this
  computer. I run every rkflashtool write myself with tools/safe/flash-boot.py.
- Create boards/[vendor]-[model]/ from boards/kaiboer-kiui-3188/; do not edit
  the existing board's files.
- Mark every board value KNOWN (from my box's logs/dumps), GUESSED, or
  UNKNOWN, with the source, as docs/hardware-from-log.md does.
- Start with the first-test profile only: eMMC read-only guard fully on,
  root on a USB stick.
- After every change, rebuild with tools/build-all.sh and either show that
  the unchanged images still match the reference hashes, or explain each
  difference.
- Record what you did as an experiment under docs/experiments/.

First task: compare my box with the reference board from the logs and list,
item by item, what differs and what the device tree / board.conf needs.
```

## How to work with it

* One change per test image. Write down the image hash you flash and the one you
  read back (`flash-boot.py` does both).
* Give the agent the serial log of every boot, good or bad.
* Keep the rollback command `flash-boot.py` prints until the new image has
  booted and rebooted cleanly.
