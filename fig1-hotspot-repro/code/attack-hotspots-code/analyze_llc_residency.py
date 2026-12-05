#!/usr/bin/env python3
"""What characterises the lines that are actually resident in LLC?

For every scanned line we know its hot% (DMA RTT) and, via the slice hash /
set index, its (slice, set).  Then we ask: is residency concentrated in any
slice or set, or is it purely temporal?
"""
import csv, ctypes, os, statistics, struct, subprocess, sys
from collections import defaultdict
from pathlib import Path

BASE = Path('/home/riscv/paper/20250916-dma/upload')
RR = Path('/home/riscv/nanoBench/reload_refresh')
sys.path.insert(0, str(RR))
import llc_hash

IMG = '/mnt/hugetlbfs/evset.img'
SIZE = 128 << 20
GRID = 512
D = 5


def pa_of(va):
    with open('/proc/self/pagemap', 'rb') as f:
        f.seek((va >> 12) * 8)
        d = f.read(8)
    e = struct.unpack('<Q', d)[0]
    if not (e >> 63):
        return None
    pfn = e & ((1 << 55) - 1)
    return None if pfn == 0 else ((pfn << 12) | (va & 0xFFF))


class Img:
    def __init__(self):
        fd = os.open(IMG, os.O_RDWR)
        libc = ctypes.CDLL('libc.so.6', use_errno=True)
        libc.mmap.restype = ctypes.c_void_p
        libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_long]
        self.addr = libc.mmap(None, SIZE, 3, 0x01, fd, 0)
        ctypes.memset(ctypes.c_void_p(self.addr), 0x5a, SIZE)
        os.close(fd)

    def pa(self, off):
        return pa_of(self.addr + off)


def hot_by_label(path):
    br, rt = defaultdict(list), {}
    for r in csv.DictReader(open(path)):
        k = int(r['round'])
        rt[k] = float(r['time'])
        br[k].append((r['label'], r['class'], int(r['rtt'])))
    hot = defaultdict(list)
    for k, s in br.items():
        cold = [x[2] for x in s if x[1] == 'cold']
        if not cold:
            continue
        b = statistics.median(cold)
        for lbl, cls, rtt in s:
            hot[lbl].append(1 if (b - rtt) >= D else 0)
    return {l: 100 * sum(v) / len(v) for l, v in hot.items()}


def main():
    phase = sys.argv[1] if len(sys.argv) > 1 else 'attack'
    reps = sorted(BASE.joinpath('data').glob(f'sc5_{phase}_2[1-3].csv'))
    acc = defaultdict(list)
    for p in reps:
        for l, v in hot_by_label(p).items():
            acc[l].append(v)
    hot = {l: statistics.mean(v) for l, v in acc.items()}

    img = Img()
    step = SIZE // GRID
    e_b, phi_b, H = llc_hash.load()

    rows = []
    for i in range(GRID):
        off = i * step + i * 0x40
        pa = img.pa(off)
        if pa is None:
            continue
        l = f'g{i:03d}'
        if l not in hot:
            continue
        rows.append((hot[l], pa, (pa >> 6) & 0x7FF, llc_hash.slice_of(pa, e_b, phi_b, H)))

    vals = sorted(r[0] for r in rows)
    print(f'{phase}: {len(rows)} grid lines, 3 reps')
    print(f'  hot%: mean {statistics.mean(vals):.3f}  median {statistics.median(vals):.2f} '
          f'p90 {vals[int(.9*len(vals))]:.2f}  max {vals[-1]:.2f}')
    print(f'  lines with hot% > 1: {sum(1 for v in vals if v > 1)}')

    # residence vs set index (32 buckets of 64 sets)
    buck = defaultdict(list)
    for h, pa, s, sl in rows:
        buck[s // 64].append(h)
    bm = {k: statistics.mean(v) for k, v in sorted(buck.items())}
    print('\n  hot% by set bucket (64 sets each):')
    print('   ', ' '.join(f'{k:02d}:{v:.2f}' for k, v in bm.items()))
    print(f'    spread across buckets: min {min(bm.values()):.2f} max {max(bm.values()):.2f}')

    # residence vs slice (model)
    sl = defaultdict(list)
    for h, pa, s, slc in rows:
        sl[slc].append(h)
    print('\n  hot% by model slice:')
    print('   ', ' '.join(f'{k}:{statistics.mean(v):.2f}' for k, v in sorted(sl.items())))

    # top lines, with measured CBox
    print('\n  top 6 lines (hot% | PA | set | model slice | measured CBox):')
    for h, pa, s, slc in sorted(rows, reverse=True)[:6]:
        r = subprocess.run(['./slice_probe', f'img:{pa and 0:#x}'] if False else
                           ['env', f'LD_LIBRARY_PATH={RR}',
                            str(RR / 'slice_probe'), f'img:0x{_off_of(pa, img):x}', '50000', 'x'],
                           capture_output=True, text=True)
        cb = ''
        for line in r.stdout.splitlines():
            if line.startswith('argmax'):
                cb = line.split()[1]
        print(f'    {h:6.2f}%  {pa:#x}  set {s:5d}  slice {slc:2d}  {cb}')


def _off_of(pa, img):
    for i in range(GRID):
        off = i * (SIZE // GRID) + i * 0x40
        if img.pa(off) == pa:
            return off
    return 0


if __name__ == '__main__':
    main()
