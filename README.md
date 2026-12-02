# rk3188-box: first mainline Linux test for the KIUI-3188 TV box

**Built and checked on the laptop only. Nothing here has been tried on the real box.**

Goal of test 1: boot a kernel.org LTS kernel (6.18.66) on the RK3188 box to a
busybox shell on the serial console (CN1), with Ethernet if possible and
SD/USB storage visible. The test kernel replaces only the `kernel` partition;
the initramfs is embedded.

| where | what |
|---|---|
| `out/` | the images to flash (`kernel-uart{0..3}.img`), the rollback copy, plan-B image, checksums, versions, sizes |
| `docs/first-boot-checklist.md` | **start here**: what to flash first, what you should see, what failures mean |
| `docs/live-poke-table.md` | test 3: live register trials from the box shell (`diag`, `mii`, `devmem`), safe order, do-not-try list |
| `out/test3/` | test-3 plan-B images (kernel `6.18.66-kiui-test3`, live debug kit) |
| `out/test8/` | **test-8 plan-B images** (kernel `6.18.66-kiui-test8` = test 7 + patch 0014: the RTL8201F driver writes the RMII TX sampling offset from DT `kiui,rmii-tx-offset = <5>`; fixes the ~9 % loss of the box's large frames, verified live). Image `out/test8/plan-b/boot-planB-uart2.img`, sha256 `00a21dea7b86ae6846b8c6906110b6e474bb0532efe9e92d09fe6a007929c755`; rollback to test 7 `8f3a5a03…9b01`. Runs on the box (seen 2026-12-02 19:00). Flash: `docs/flash-and-rollback.md`, test-8 section; then `docs/test7-plan.md`, "Test 8" |
| `out/test9/` | **test-9 plan-B images** (kernel `6.18.66-kiui-test9` = test 8 + patch 0015 + `CONFIG_HOTPLUG_CPU`: CPUs 1-3 powered off before a reboot as the vendor kernel did, the vendor reset sequence, `kiui-rst:` console lines around every write). Image `out/test9/plan-b/boot-planB-uart2.img`, sha256 `14af83b8514ac3b852110651b287ebdc04eb019a5c584ca86b2d9578afe20cdf`; rollback to test 8 `00a21dea…c755`. Runs on the box; its reboot reached the boot ROM (25 `RK310B` frames) and then hung. Flash: `docs/flash-and-rollback.md`, test-9 section; why: `docs/experiments/2026-12-02_1858_reboot-root-cause.md` |
| `out/test10/` | **test-10 plan-B images** (kernel `6.18.66-kiui-test10` = test 9 + patch 0016: `restart_mode` 4 (default) runs the vendor loader's own reset routine from SRAM, putting DDR into self-refresh before the PLLs go slow and the SND reset; prints `S<DDR state>`). Image `out/test10/plan-b/boot-planB-uart2.img`, sha256 `bb5bcbb3640794169cad79d4d7bc63015a902fd88cdd111585f36b278eecd4ad`; rollback to test 9 `14af83b8…0cdf`. NOT yet tried on the box. Flash: `docs/flash-and-rollback.md` top section; then `docs/test7-plan.md`, "Test 10" |
| `out/test7/` | test-7 plan-B images (runs on the box now) (kernel `6.18.66-kiui-test7`: EMAC TX underflow work — the vendor kernel's CPU AXI QoS (PERI priority 0xa) with private flag `vendor-qos` (default on) and module parameters; experiment flags `tx-retry` (re-send on UFLO) and `tx-sram` (send from on-chip SRAM); failing-frame-length counters; `pollrate` knob; `diag qos`). Image `out/test7/plan-b/boot-planB-uart2.img`, sha256 `8f3a5a032a38c440703a8e799ea09ee885ebbb0a23ab892003ce7ac384789b01`; rollback to test 6 `out/test6/plan-b/boot-planB-uart2.img`, sha256 `544ac057d6253db4d17262be4d66934318b2beb7fc063fed337153ac05592a47`. Flash: `docs/flash-and-rollback.md` top section; **then `docs/test7-plan.md`** |
| `out/test6/` | test-6 plan-B images (kernel `6.18.66-kiui-test6`: dwc2 host FIFO back to the reset layout + run-time layout knob, silent USB PHY deferral, EMAC TX/RX counters + run-time A/B flags `tx-bounce` / `vendor-io-con3`, vendor RK3188 restart sequence + `reboot loader`, kuser helpers; init hands the debug kit to Debian in `/run/rk3188/bin`). Runs on the box now; plan `docs/test6-plan.md` |
| `out/test5/` | test-5 plan-B images (kernel `6.18.66-kiui-test5`: dwc2 host FIFOs from the vendor kernel, USB PHY reset leak fixed, EMAC TX watchdog + counters, dynamic debug; init: host-port rebinds up to 180 s, 32 KiB USB cap, e2fsck before mount). Ran on the box: `data/serial-test7-test5kernel-uart2.log`; plan `docs/test5-plan.md` |
| `out/test4/` | test-4 plan-B images (kernel `6.18.66-kiui-test4`: Debian 13 capable — time32 syscalls, systemd options, nftables; USB host fix + rebind fallback; EMAC stall-restart patch; new init). Ran on the box: `data/serial-test6-test4kernel-uart2.log` |
| `tools/qemu-smoke.sh`, `tools/qemu-smoke.py` | QEMU `virt` smoke test of the same kernel config + initramfs (+ Debian second stage, systemd boot, nftables) |
| `docs/pen-drive-setup.md` | test 2: Debian root filesystem on the 32 GB USB stick (guard, the one sudo `dd`, resize) |
| `rootfs/`, `tools/build-rootfs.sh` | rootless Debian 13 armhf image recipe (first stage on the laptop, second stage on the box) |
| `docs/flash-and-rollback.md` | how to write one partition and how to restore it (all UNTESTED) |
| `docs/formats.md` | the KRNL and Android boot image containers, the eMMC finding |
| `docs/hardware-from-log.md` | board facts: KNOWN / GUESSED / UNKNOWN |
| `docs/kernel-config.md` | kernel options chosen and why |
| `docs/experiments/` | the experiment record (decisions, bugs, checksums, limitations) |
| `kernel/` | device tree sources, config fragment, final .config |
| `initramfs/` | `/init`, DHCP script, os-release, busybox config |
| `tools/` | `rkimg.py` (pack/unpack/verify), fetch and build scripts |
| `tests/` | `python3 -m unittest discover -s tests -v` |
| `data/` | serial logs, read-only ADB dumps, backup checksums |

Rebuild from scratch (no sudo; ~8 GB in `src/`, `toolchain/`, `build/`):

```bash
tools/fetch-sources.sh && tools/build-busybox.sh && tools/make-initramfs.sh \
  && tools/build-kernel.sh && tools/package.sh && python3 -m unittest discover -s tests
```
