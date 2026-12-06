#!/usr/bin/env python3
"""Synthetic benign / streaming workloads for the SC7 RDT/CMT reproduction.

Usage:
  sc7_workload.py new    <MB> <hold_seconds>
  sc7_workload.py stream <MB> <hold_seconds>
  sc7_workload.py fit    <MB> <hold_seconds>

`new` touches every page once, then cycles over every 64 B line for hold seconds.
`stream` touches every page once, then repeatedly writes one byte per 4 KB page.
`fit` touches every page once, then cycles over every 64 B line for hold seconds.

These are reconstructions, not the original SC7 workload commands.
"""
import mmap
import sys
import time

mode = sys.argv[1]
mb = int(sys.argv[2])
hold = float(sys.argv[3])
size = mb << 20

buf = mmap.mmap(-1, size)
for i in range(0, size, 4096):
    buf[i] = 1

if mode == "new":
    # keep the 128 MB allocation resident by cycling over all 64 B lines
    t0 = time.time()
    while time.time() - t0 < hold:
        for i in range(0, size, 64):
            buf[i] = (buf[i] + 1) & 0xFF
elif mode == "stream":
    t0 = time.time()
    while time.time() - t0 < hold:
        for i in range(0, size, 4096):
            buf[i] = (buf[i] + 1) & 0xFF
elif mode == "fit":
    t0 = time.time()
    while time.time() - t0 < hold:
        for i in range(0, size, 64):
            buf[i] = (buf[i] + 1) & 0xFF
else:
    raise SystemExit("unknown mode")
