#!/usr/bin/env python3
"""box-cpu-bench.py : two tiny benchmarks for the test-7 QoS check (run on
the box, idle network). 'loop' = a pure Python integer loop (CPU, mostly in
cache); 'memcpy' = copying a 64 MiB buffer 8 times (DDR bandwidth, the CPU
AXI ports whose QoS priority test 7 lowers to 0). Prints seconds for each."""
import time

t = time.time()
s = 0
for i in range(3_000_000):
    s += i * i % 7
loop = time.time() - t

buf = bytearray(64 << 20)
t = time.time()
for _ in range(8):
    b2 = bytes(buf)
    del b2
mem = time.time() - t
print("loop %.3f s  memcpy 8x64MiB %.3f s (%.0f MB/s)" % (loop, mem, 8 * 64 * 2**20 / mem / 1e6))
