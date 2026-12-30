#!/usr/bin/env python3
"""box-usb-read.py DEV OFFSET_GIB GIB : read-only load on the box's USB stick.
Reads GIB GiB from DEV starting at OFFSET_GIB GiB in 1 MiB chunks with
pread (never opened for writing) and prints bytes, seconds and MB/s.
Copied to the box and run there for the test-7 A-big and D runs."""
import os
import sys
import time

dev, off, n = sys.argv[1], int(sys.argv[2]) << 30, int(sys.argv[3]) << 30
fd = os.open(dev, os.O_RDONLY)
t, done = time.time(), 0
while done < n:
    b = os.pread(fd, 1 << 20, off + done)
    if not b:
        break
    done += len(b)
os.close(fd)
dt = time.time() - t
print("usb read %d bytes from %s at %d GiB in %.1f s, %.1f MB/s" % (done, dev, off >> 30, dt, done / dt / 1e6))
