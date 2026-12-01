# Container formats on the KIUI-3188 box

Built and checked on the laptop only. Everything below comes from the
partition backups in `<vendor-backup>/`
(read-only). It is checked by `tests/test_rkimg.py`.

## Backup files and sizes

The files in the top folder `kiui3188-20261201/*.img` are **all 0 bytes**
(sha256 `e3b0c442…`, the empty-file hash). The real dumps are in `_bk/`.
Every `_bk/` file has exactly the size of its partition:

| partition | mtdparts (512-byte sectors) | bytes | `_bk` file size | sha256 |
|---|---|---|---|---|
| misc     | 0x2000 @ 0x2000   | 4 MiB   | 4194304   | bb9f8df6… (all zero) |
| kernel   | 0x4000 @ 0x4000   | 8 MiB   | 8388608   | b9ec1e5b3f812e6fcb2a2b6f91b3aa8137b6eeffac8e029d3627fa2f3f7fc293 |
| boot     | 0x8000 @ 0x8000   | 16 MiB  | 16777216  | c43cb88a832ed3d0e0623c1388eefbce7d52610f0f2df5aa2688d74f1b8ab856 |
| recovery | 0x10000 @ 0x10000 | 32 MiB  | 33554432  | d628315c5bf513a13eb35271e973c9fdedea0706a72380143893b8062d08e499 |
| backup   | 0x20000 @ 0x20000 | 64 MiB  | 67108864  | 1496cd6e… |
| kpanic   | 0x2000 @ 0x480000 | 4 MiB   | 4194304   | bb9f8df6… (all zero, same as misc) |
| system   | 0x100000 @ 0x482000 | 512 MiB | 536870912 | 1c3764e5… |

Full list: `data/images/SHA256SUMS` and the experiment record.

## 1. `kernel` partition: Rockchip "KRNL" container

```
offset   size  content
0x0000   4     magic "KRNL" (4b 52 4e 4c)
0x0004   4     u32 little-endian payload length N   (vendor: 0x0079c024 = 7,979,044)
0x0008   N     payload
8+N      4     u32 little-endian rkcrc32(payload)   (vendor: 0xc92a62ab, bytes ab 62 2a c9)
12+N     ...   zero padding up to the partition size (in the dump: 409,552 bytes of 0x00)
```

* **CRC**: Rockchip's own CRC32: polynomial **0x04C10DB7** (note: not the
  standard 0x04C11DB7), MSB-first, initial value 0, no reflection, no final
  XOR, computed over the payload only (not the header). This is the `rkcrc`
  used by rkflashtool. Our implementation reproduces the stored CRC of the
  vendor kernel exactly.
* **Vendor payload** = an **uncompressed ARM `Image`** (not a zImage): the
  first instruction is `msr cpsr_c, #0xd3` (bytes `d3 f0 21 e3`), there is no
  zImage magic `0x016f2818` at offset 0x24, and the payload contains the
  banner `Linux version 3.0.36+ (steven@ubuntu) … #159 SMP PREEMPT Wed Feb 26
  13:44:29 CST 2014` in plain text. It is linked to run at 0x60408000, which
  is where the loader puts the payload and jumps ("Starting kernel...@0x60408000").
* A **zImage** is position independent, so it can be put at 0x60408000 too:
  it decompresses itself to 0x60008000 (AUTO_ZRELADDR: load address & 0xf8000000
  + 0x8000). Our images use zImage + appended DTB as the payload.
* The largest payload the loader is **proven** to load is the vendor one,
  container size 7,979,056 bytes. The packer refuses anything larger than
  8 MiB − 256 KiB = 8,126,464 bytes, and warns above 7,979,056.

## 2. `boot` and `recovery` partitions: Android boot image v0

Both are standard AOSP boot images (header v0, magic `ANDROID!`), page size
**16384**:

| field | boot | recovery |
|---|---|---|
| kernel_size | 0x79c024 | 0x79c024 |
| kernel_addr | 0x60408000 | 0x60408000 |
| ramdisk_size | 0xf8a31 (1,018,417, gzip cpio) | 0x2c286e (2,893,934, gzip cpio) |
| ramdisk_addr | 0x62000000 | 0x62000000 |
| second_size / addr | 0 / 0x60f00000 | 0 / 0x60f00000 |
| tags_addr | 0x60088000 | 0x60088000 |
| name, cmdline | empty | empty |
| id (20 bytes) | 457708c8…3bb5 | 040c1143…0785 |
| used bytes | 9,043,968 | 10,911,744 |

Layout: header page (16 KiB) | kernel padded to 16 KiB | ramdisk padded to
16 KiB | zero to the end of the partition.

### Important finding: boot.img and recovery.img contain a kernel too

The kernel inside **both** `boot.img` and `recovery.img` is **byte-identical**
to the payload of `kernel.img` (sha256 `98210acc…70b1`). So the serial log
cannot tell us whether the loader takes the kernel from the `kernel`
partition or from the `boot` partition. Rockchip loaders of this generation
are commonly described as preferring the kernel inside an Android-format
boot image when its `kernel_size` is non-zero, and only falling back to the
`kernel` partition when the boot image carries no kernel; the Radxa Rock
(same SoC) Linux images were installed into the `boot` partition for that
reason. **Answered on the real box on 2026-12-01: the loader boots from
`boot`** and ignores the `kernel` partition (test 1: `kernel-uart2.img` in
`kernel`, old Android kernel still booted). See the experiment record
`docs/experiments/2026-12-01_1207_boot-hash-fix.md`.

### The `id` field = the hash the loader checks (VERIFIED)

On 2026-12-01 the loader rejected our first plan-B image with `SHA ERROR!` /
`Load failed!` / `Begin recover...` (`data/serial-test2-planB-uart2.log`).
The value it checks is the header `id` field (0x240, 32 bytes):

```
id = SHA1( kernel   || u32le(kernel_size)
         || ramdisk || u32le(ramdisk_size)
         || second  || u32le(second_size)
         || header[0x20:0x240] )          # tags_addr, page_size, header_version,
                                          # os_version, name[16], cmdline[512]
     || 12 zero bytes
```

i.e. the AOSP rule **plus** the header bytes from `tags_addr` to the end of
`cmdline`, hashed as they are stored. Proof: it reproduces the stored id of
the vendor `boot.img` (`457708c8…3bb5`) and `recovery.img` (`040c1143…0785`)
byte for byte, including the 12 trailing zero bytes; the `boot` entry inside
the `backup` partition's RKAF image has the same id as `boot.img`. The
`kernel` partition (KRNL) carries no SHA, only the rkcrc32 trailer (§1).

Rejected hypotheses (each computed for both images, none matched):

| hypothesis | boot.img result | why rejected |
|---|---|---|
| AOSP: SHA1(kernel, size, ramdisk, size, second, size) | 9be7ec1d… | ≠ 457708c8…; also what the rejected plan-B image carried |
| AOSP without the second-stage part | 7accc34a… | no match |
| AOSP + tags_addr + page_size only | eab8b75e… | no match |
| AOSP + tags_addr, page_size, header_version, name, cmdline (no os_version) | 27d0ccc9… | no match (4 bytes short) |
| AOSP + header[0x20:0x240] + extra_cmdline | 6d1ac39c… | no match |
| as the match but page_size before tags_addr | — | no match |
| every variant above with SHA-256 | — | no match |
| (earlier session) MD5, padded parts | — | no match |

**Limit of the proof:** in both vendor images `header_version`, `os_version`,
`name` and `cmdline` are all zero, so the order in which the loader hashes
*those* fields cannot be distinguished. `rkimg.py` therefore refuses any image
where they are not zero; with them zero, the bytes hashed are proven.

`tools/rkimg.py` computes this id for every Android image it packs
(`rk_id()`), re-verifies every packed image (`verify_android_bytes()`,
CLI `verify-android`), and shows the check in `info`.

### The initrd size puzzle (not needed for the test, noted for completeness)

The vendor command line says `initrd=0x62000000,0x00130000` and the vendor
kernel printed `Freeing initrd memory: 1216K` (= 0x130000), but the boot.img
ramdisk is only 0xf8a31 bytes. So the loader does not simply pass
`ramdisk_size`. Unexplained; irrelevant for us because our kernel ignores the
loader's command line and ATAGs (see docs/kernel-config.md).

## 3. Where the bytes really live (eMMC, not raw NAND)

The vendor kernel log shows `No.1 FLASH INFO:ff ff ff ff ff`, `gBootMedia = 2
gSdmmcFwPartOffset =2000!`, `EmmcBus_khz = 37125`, `SDM_Init OK`,
`SdmmcInit UserCapSize: 0xe70800`, and `/proc/interrupts` shows 26,126 `emmc`
interrupts against 0 `nandc` interrupts. The storage is an **eMMC** (7.2 GiB
user area, 0xe70800 sectors) driven through Rockchip's `rk29xxnand` FTL
wrapper, not raw NAND. The loader's `FwPartOffset=2000` means the mtdparts
offsets are relative to eMMC sector **0x2000** (4 MiB): the `kernel`
partition (mtd offset 0x4000) is at eMMC sector 0x6000 (byte 0xC00000).

Consequences:
* Mainline Linux *does* have a driver for this storage (dw_mmc "emmc" node).
  For this first test the eMMC node is **deliberately left disabled** in our
  device tree so the test kernel cannot touch the box's internal storage.
* Anyone who later writes the eMMC from mainline must add the 0x2000-sector
  offset. Do not do that without re-reading this section.

## 4. Tool

`tools/rkimg.py` (python 3, no dependencies):

```
python3 tools/rkimg.py info FILE
python3 tools/rkimg.py unpack-krnl kernel.img OUTDIR
python3 tools/rkimg.py pack-krnl payload.bin out.img --pad-to 0x800000
python3 tools/rkimg.py verify-krnl out.img
python3 tools/rkimg.py unpack-android boot.img OUTDIR
python3 tools/rkimg.py pack-android out.img --kernel K --ramdisk R --pad-to 0x1000000
```

Round-trip results (tests/test_rkimg.py, all byte-identical):

* kernel.img → unpack → pack (`--pad-to 8 MiB`) → identical sha256 b9ec1e5b…
* boot.img → parse → rebuild (original header page, and also a header
  regenerated from the parsed fields) → identical
* boot.img → rebuild with the id **recomputed** by the packer → identical
  (sha256 c43cb88a…)
* recovery.img → same → identical

Safety checks (also tested): refuses a KRNL container bigger than the
partition minus 256 KiB, padding beyond the partition, a wrong CRC, a wrong
magic, a length that runs past the file, and non-zero padding; every packed
file is read back and re-verified.
