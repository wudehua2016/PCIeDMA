#!/usr/bin/env python3
"""Board-side time-series sampler.

Reads targets of the form  label,class,pa  and samples every target in
round-robin order, printing  time,round,label,class,rtt  as CSV.

RTT is returned by the zc_dma_mem driver in board clock cycles (16 ns).
"""
import os, fcntl, array, sys, time, random

path = sys.argv[1]
dur = float(sys.argv[2])
thr = int(sys.argv[3]) if len(sys.argv) > 3 else 0

targets = []
for line in open(path):
    line = line.strip()
    if not line:
        continue
    label, cls, pa = line.split(',')
    targets.append((label, cls, int(pa, 16)))

fd = os.open('/dev/zc_dma_mem_0', os.O_RDWR)
buf = array.array('I', [0])

def probe(pa):
    os.lseek(fd, pa, os.SEEK_SET)
    os.read(fd, 8)
    fcntl.ioctl(fd, 0x8004cc03, buf, True)
    return buf[0]

out = sys.stdout
out.write('time,round,label,class,rtt\n')
out.flush()
t0 = time.time()
rnd = 0
pending = []
while time.time() - t0 < dur:
    now = time.time() - t0
    order = targets[:]
    random.shuffle(order)
    for label, cls, pa in order:
        try:
            r = probe(pa)
        except OSError:
            continue
        pending.append(f'{now:.5f},{rnd},{label},{cls},{r}')
    rnd += 1
    if len(pending) >= 200:
        out.write('\n'.join(pending) + '\n')
        out.flush()
        pending = []
if pending:
    out.write('\n'.join(pending) + '\n')
out.flush()
sys.stderr.write(f'rounds={rnd} targets={len(targets)}\n')
