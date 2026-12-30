# Docs index

Start with the README (risk and recovery first). The experiments under
`experiments/` are a dated lab notebook; this page points at the ones that
matter, grouped by problem, so you do not have to read all of them.

## Safety and first steps

| | |
|---|---|
| `../README.md` | risk, recovery ladder, step 0 (loader mode) |
| `ARCHITECTURE.md` | what is in which folder, the build chain, what may not move |
| `first-test-profile.md` | the recommended first build: eMMC writes all refused, root on a USB stick |
| `backup-and-restore.md` | backup of your own eMMC (read twice), restore, why never another box's image |
| `toolkit-real-runs.md` | what `tools/safe/` did on the real box, with output; what is not validated |
| `usb-ram-boot.md` | can a kernel be tried from RAM over USB? (not verified) |
| `flash-and-rollback.md` | every image that was flashed on the box, with hashes and rollbacks |
| `first-boot-checklist.md`, `archive/test6-checklist.md` | step-by-step checklists used on the box |

## Ethernet (RK3188 EMAC + RTL8201F): from "no link" to no loss

| problem | fix | where |
|---|---|---|
| PHY never answers on MDIO | PHY reset GPIO3_D2 released, RMII clock pin as INPUT (GPIO3_C5 func 3), PHY power LDO5 | `hardware-from-log.md` ("Ethernet"), dtsi |
| TX FIFO underflow (UFLO) under load | vendor CPU AXI QoS (PERI priority 0xa) | patch `0013`, `experiments/2026-12-02_1158_eth-tx-underflow-test7.md`, validated in `…_1320_test7-box-validation.md` |
| ~9 % of large frames lost after the MAC | RTL8201F samples RMII TX data at a bad point; set its TX timing offset to 5 from the DT | patch `0014`, `kiui,rmii-tx-offset`, `experiments/2026-12-02_1555_eth-rmii-tx-timing.md` |
| stalls, no counters | TX watchdog, stall restart, ethtool stats | patches `0003`, `0006`, `0009`, `0010`, `0012` |

## Reboot: from "never comes back" to clean reboots

| step | where |
|---|---|
| why a soft reboot hangs in the boot ROM | `experiments/2026-12-02_1858_reboot-root-cause.md` |
| what the vendor loader does to the eMMC before its own reset (disassembly) | `experiments/2026-12-02_2235_loader-emmc-reset-path.md` |
| the fix: de-init the eMMC like the loader (CMD0 pre-idle, 1-bit, RST_n/PWREN pulse) | patch `0017`, `experiments/2026-12-03_0005_reboot-test11-works.md` |
| `reboot loader`, OTG USB reset | patches `0011`, `0019` |
| last piece: the CMD0 "done" bit was eaten by dw_mmc's interrupt handler; controller interrupts off before CMD0 | patches `0026`, `0027`, `experiments/2026-12-04_0800_test19-cd0-diagnosis.md`, `…_0900_test19-variants-and-test20.md`, `…_1000_test20-on-box.md` |
| live tests that ruled other causes out | `experiments/2026-12-02_2115_…`, `…_2125_…`, `…_2132_…`, `…_2215_…`, `…_2330_…` |
| slow shutdowns (90 s / 15 s) from the USB console session on ttyGS0; helper unit soft-disconnects the gadget first | `rootfs/overlay/…/rk3188-ttyGS0-hangup.service`, `rk3188-tty-hangup`, `tools/box/box-install-ttygs0-stop.sh`, `experiments/2026-12-04_1300_gadget-console-and-pendrive-resets.md` |

## eMMC: read-only first, then a Debian root on it

| step | where |
|---|---|
| scope and plan | `experiments/2026-12-03_0105_emmc-migration-scope.md` |
| write guard (everything read-only) | patch `0020`, `experiments/2026-12-03_1950_emmc-test14-on-box.md` |
| card stuck in power-up busy: CMD1 argument `0x40300000` | patch `0022`, `experiments/2026-12-03_2015_emmc-init-diagnosis.md`, `…_2110_emmc-cmd1-test15.md`, `…_2205_emmc-test15-on-box.md` |
| full backup (read twice) | `experiments/2026-12-03_2230_emmc-full-backup.md`, `backup-and-restore.md` |
| partitions from the cmdline, only `emmcroot` writable | patch `0023`, `experiments/2026-12-03_2330_emmc-partitions-test16.md`, `…_0000_emmc-test16-on-box.md` |
| Debian copied to `emmcroot`, initramfs root choice | `experiments/2026-12-04_0100_emmcroot-format-copy.md`, `…_0200_emmc-root-initramfs-test17.md`, `…_0300_emmc-root-test17-on-box.md` |

## USB

| | |
|---|---|
| host port enumeration, PHY soft control, dwc2 FIFO layout, 32 KiB request cap | patches `0001`, `0002`, `0004`, `0005`, `0007`, `0008`; `experiments/2026-12-01_2038_usb-eth-fsck-fixes.md`, `experiments/2026-12-02_1053_eth-reboot-test5-followup.md` |
| pen drive (USB stick) root | `pen-drive-setup.md` |
| pen drive USB resets after the cap: evidence, stress (pen vs eMMC), next step | `experiments/2026-12-04_1300_gadget-console-and-pendrive-resets.md` |

## Board facts, kernel config, formats

| | |
|---|---|
| `hardware-from-log.md` | every board fact marked KNOWN / GUESSED / UNKNOWN with its source |
| `kernel-config.md` | kernel options chosen and why |
| `formats.md` | KRNL and Android boot image containers, the Rockchip id |
| `live-poke-table.md` | register pokes from the box shell (debug kit) |
| `porting.md` | chip vs board vs generic pieces; how to check a change |
| `publishing.md` | how the GitHub copy is scrubbed and kept in step (`publish-sync.sh`), and how to review a change as a pull request. Last runs: `experiments/2026-12-25_0031_publish-sync.md`, `experiments/2026-12-30_1451_codebase-cleanup.md` |

## Finished plans

`test5-plan.md` (finished). Older finished plans and the running log of tests
7–21 are in `archive/` (`archive/README.md`).

## Remote access

| | |
|---|---|
| `mcp-hub.md` | the box as an always-on MCP hub (mcp-gateway hub role): unprivileged user, memory cap, Funnel from the box, approvals on the PC, tailnet names without Tailscale DNS, what the hub can and cannot reach. Record: `experiments/2026-12-04_1500_mcp-hub-on-box.md` |
| `tailscale.md` | Tailscale on the box: kernel needs (test 21: TUN, policy routing), signed apt repo, two systemd drop-ins (single TUN queue, no boot wait), nftables (ssh only on `tailscale0`, no inbound UDP), joining, key expiry; personal values as placeholders. Record: `experiments/2026-12-04_1400_tailscale-test21.md` |
