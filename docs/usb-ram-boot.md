# Can a kernel be test-booted over USB from RAM, writing nothing?

**Short answer: not verified. Every boot on this project's box so far came from
the eMMC `boot` partition.** Use the first-test profile
(`docs/first-test-profile.md`) for a first boot that cannot write the eMMC.
This page records what was checked (2026-12-03) so nobody has to re-derive it.
None of it was tried on the box.

## What the tools can send

`rkflashtool` 5.2 (Debian package `0~20160324-2`) has three RAM commands in its
usage text and `/usr/share/doc/rkflashtool/protocol.txt`:

| command | rockusb opcode | meaning |
|---|---|---|
| `rkflashtool m offset nbytes > file` | 0x17 ReadSDRAM | read DRAM |
| `rkflashtool M offset nbytes < file` | 0x18 WriteSDRAM | write DRAM |
| `rkflashtool B krnl_addr parm_addr` | 0x19 ExecuteSDRAM | "exec SDRAM" |

`rkdeveloptool` is not installed here and was not checked.

## What this box's loader does with them (static reading only)

Source: the loader `RK3188Loader(L)_V1.28.bin` from the vendor firmware in the
`backup` partition, its FlashBoot stage RC4-decoded and disassembled
(`experiments/2026-12-02_2235_loader-emmc-reset-path.md` describes how). The
loader banner on the box says `Boot ver: 2013-11-21#1.28`.

* The rockusb command dispatcher (FlashBoot `0x31c4`) reads the opcode from
  byte 15 of the command block. Its second jump table (`0x3244`–`0x3264`,
  opcodes 23–27) has handlers for **0x17, 0x18 and 0x19** (and 0x1a, 0x1b).
  So the loader does not reject the RAM commands as unknown.
* The 0x19 (ExecuteSDRAM) handler (`0x2c78`) does **not** jump. It stores the
  two addresses from the command block (bytes 17–20 and 22–25, the
  `krnl_addr` / `parm_addr` that `rkflashtool B` sends), each **plus
  0x60000000** (the start of DRAM on RK3188), for later use.
* Where the loader later jumps to the stored address, and with which register
  values, was **not found** in a time-boxed look. A mainline zImage needs
  r0 = 0, r1 = machine id (or ~0), r2 = the DTB address; whether this loader
  passes `parm_addr` in r2, or at all, is unknown.

## Not done, and why

Testing it needs the box in loader mode and a write to its RAM. This task
excluded touching the box. Before anyone relies on it:

1. `rkflashtool m 0 0x80` on a box in loader mode (read only) to confirm the
   RAM commands answer at all.
2. Find the jump in the loader (search for uses of the stored address), or
   test with a tiny ARM stub that prints on the UART and loops.
3. Only then try zImage + DTB, with a serial console attached.

Until those are done, the docs promise nothing about RAM booting.
