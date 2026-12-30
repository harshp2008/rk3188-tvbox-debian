# Layout: what is where, and how it fits together

For *why* things are the way they are, see [INDEX.md](INDEX.md) and the lab
notebook under `experiments/`.

## Folders

| folder | what it holds | ends up in |
|---|---|---|
| `kernel/` | local patches, device tree, config fragment, one resolved config per test | the kernel inside `boot.img` |
| `initramfs/` | `/init`, the root choice, the on-box helpers (`diag`, `mii`, `kuser-check`), busybox config | the same `boot.img` (built into the kernel) |
| `rootfs/overlay/` | files laid over Debian: network, firewall, systemd units and drop-ins, small scripts | the root filesystem image |
| `boards/<name>/` | everything specific to one board: partition table, loader banner, reference hashes | read by `tools/safe/` and `tools/build-all.sh` |
| `tools/` | fetch, build and package scripts, plus the groups below | laptop only, except `tools/box/` |
| `tools/safe/` | read the box, back it up, flash `boot` only (`rksafe.py` is the shared guard) | laptop |
| `tools/box/` | measurement and install scripts used against a **running** box | copied to the box, or run from the laptop over ssh |
| `tools/publish/` | make the scrubbed public copy, audit it, push it | laptop, see [publishing.md](publishing.md) |
| `tests/` | laptop-only checks (`tests/run-all.sh`) | |
| `data/` | serial logs and read-only dumps from the box, identifiers removed | |
| `docs/` | guides; `experiments/` (notebook), `archive/` (finished plans) | |

Git-ignored and created as needed: `src/`, `toolchain/`, `build/`, `out/`,
`backups/`, `local.env`, `local.scrub-rules`, `local.scrub-literals`.

## The build (`tools/build-all.sh`)

```
fetch-sources.sh ─ pinned, hash-checked downloads (+ fetch-initramfs-debs.sh)
build-busybox.sh ─ static busybox                      (skipped if built)
make-initramfs.sh ─ initramfs list; calls build-debugkit.sh and initramfs-e2fsck.sh
build-kernel.sh ── apply kernel/patches, configure, zImage + four DTBs
package.sh ─────── boot images with rkimg.py  ->  out/<test>/plan-b/
(build-all.sh then compares them with the board's reference hashes)
```

All build scripts source `tools/env.sh`. `PROFILE=firsttest` selects the build
that refuses every eMMC write.

Outside that chain: `build-rootfs.sh` (Debian image for the USB stick),
`rootfs-add-key.sh`, `pendrive-guard.sh`, `qemu-smoke.sh`/`qemu-smoke.py`
(smoke test in QEMU, with `fetch-nft-debs.sh`), `gather-box-dumps.py` (facts
from a box still on Android) and `vendor-kallsyms.py` (symbols of the vendor
kernel).

## Tests

`tests/test_testN.py` checks what test image N changed (patch, config, images);
the other files check one area each (`test_safe_tools.py`, `test_rkimg.py`,
`test_dtb.py`, …). Checks that need `src/`, `toolchain/`, `out/`, vendor images
or `git-filter-repo` skip themselves when those are missing.

## Two rules that shape the layout

* **Image inputs are frozen by their hashes.** One changed byte in
  `initramfs/`, a comment included, changes every image and its reference hash.
* **Names are kept.** Scripts and documents that the images themselves mention
  (`tools/make-initramfs.sh`, `docs/test5-plan.md`,
  `docs/first-boot-checklist.md`, `docs/live-poke-table.md`, …) do not move.

## Moves that older records do not know about

| old path (in records before 30 December 2026) | now |
|---|---|
| `tools/box-*.sh`, `tools/box-*.py` | `tools/box/box-*` |
| `tools/rootfs-recipe.sh` | removed; `tools/build-rootfs.sh` replaced it |
