#!/usr/bin/python3
# Box-side READ-ONLY block device stress (copy to the box, run as root):
#   python3 box-read-stress.py DEV SEQ_GIB RAND4K_COUNT RAND1M_COUNT
# Opens DEV O_RDONLY|O_DIRECT only. For a USB disk, also run `blockdev --setro DEV` first.
# Used in docs/experiments/2026-12-04_1300_gadget-console-and-pendrive-resets.md
import os, sys, time, mmap, random, zlib, re, subprocess
dev, seq_gib, n4k, n1m = sys.argv[1], float(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
name = os.path.basename(dev)
disk = re.sub(r'p?\d+$', '', name) if not name.startswith('sd') else re.sub(r'\d+$', '', name)
size = int(open('/sys/class/block/%s/size' % name).read()) * 512
EV = re.compile(r'reset high-speed USB device|I/O error|hostbyte=0x0[1-9]|USB disconnect|mmc\d+: (error|timeout)|Buffer I/O error|blk_update_request')
# The kernel log, one string per line.
def kmsg_lines():
    return subprocess.run(['dmesg'], capture_output=True, text=True).stdout.splitlines()
# The disk's SCSI error/timeout counters and read totals, from sysfs.
def counters():
    p = '/sys/block/%s/device/' % disk
    out = {}
    for c in ('ioerr_cnt', 'iodone_cnt', 'iorequest_cnt', 'iotmo_cnt'):
        try: out[c] = int(open(p + c).read().strip(), 0)
        except Exception: pass
    st = open('/sys/block/%s/stat' % disk).read().split()
    out['rd_ios'], out['rd_sect'] = int(st[0]), int(st[2])
    return out
fd = os.open(dev, os.O_RDONLY | os.O_DIRECT)
buf = mmap.mmap(-1, 1 << 20)
# One read pass over the offsets in gen with bs-byte reads; prints speed, latency
# and new kernel events, returns the CRCs of a sequential pass.
def phase(label, gen, bs):
    k0 = len(kmsg_lines()); c0 = counters(); t0 = time.time(); n = 0; lat = []; crcs = []; fails = 0
    mv = memoryview(buf)[:bs]
    for off in gen:
        t = time.time()
        try:
            r = os.preadv(fd, [mv], off)
        except OSError as e:
            fails += 1; print('  READ FAILED at %d: %s' % (off, e), flush=True); continue
        lat.append(time.time() - t); n += r
        if label.startswith('seq'): crcs.append(zlib.crc32(mv[:r]))
    dt = time.time() - t0; c1 = counters()
    new = [l for l in kmsg_lines()[k0:] if EV.search(l)]
    lat.sort()
    print('%-22s %8.1f MiB in %6.1f s = %5.1f MiB/s  reads %6d  lat med %.1f ms p99 %.1f ms max %.0f ms  failed %d  kernel events %d  scsi ioerr +%s iotmo +%s  disk reads +%d' % (
        label, n / 2**20, dt, n / 2**20 / dt, len(lat), 1000*lat[len(lat)//2], 1000*lat[int(len(lat)*.99)], 1000*lat[-1], fails, len(new),
        c1.get('ioerr_cnt', 0) - c0.get('ioerr_cnt', 0) if 'ioerr_cnt' in c0 else '-', c1.get('iotmo_cnt', 0) - c0.get('iotmo_cnt', 0) if 'iotmo_cnt' in c0 else '-',
        c1['rd_ios'] - c0['rd_ios']), flush=True)
    for l in new: print('    ' + l, flush=True)
    return crcs
print('device %s (%s), %.2f GiB, max_sectors_kb %s, start %s' % (dev, disk, size / 2**30, open('/sys/block/%s/queue/max_sectors_kb' % disk).read().strip(), time.strftime('%H:%M:%S')), flush=True)
MB = 1 << 20; seq = int(seq_gib * 1024)
rnd = random.Random(1234)
c1 = phase('seq 1MiB O_DIRECT', (i * MB for i in range(min(seq, size // MB))), MB)
c4 = phase('rand 4KiB O_DIRECT', (rnd.randrange(size // 4096) * 4096 for _ in range(n4k)), 4096)
cm = phase('rand 1MiB O_DIRECT', (rnd.randrange(size // MB) * MB for _ in range(n1m)), MB)
c2 = phase('seq again (1st GiB)', (i * MB for i in range(min(1024, size // MB))), MB)
same = sum(1 for a, b in zip(c1, c2) if a == b)
print('CRC compare first GiB: %d of %d MiB blocks identical' % (same, len(c2)), flush=True)
os.close(fd)
# buffered pass through the page cache (like dd bs=1M without iflag=direct)
k0 = len(kmsg_lines()); t0 = time.time(); n = 0
with open(dev, 'rb', buffering=0) as f:
    f.seek(2 << 30)
    while n < (1 << 30):
        d = f.read(MB)
        if not d: break
        n += len(d)
dt = time.time() - t0; new = [l for l in kmsg_lines()[k0:] if EV.search(l)]
print('%-22s %8.1f MiB in %6.1f s = %5.1f MiB/s  kernel events %d' % ('seq buffered @2GiB', n / MB, dt, n / MB / dt, len(new)), flush=True)
for l in new: print('    ' + l, flush=True)
print('end %s' % time.strftime('%H:%M:%S'), flush=True)
