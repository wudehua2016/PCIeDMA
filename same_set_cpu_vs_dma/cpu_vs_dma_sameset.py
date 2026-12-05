#!/usr/bin/env python3
"""Same-set CPU rdtscp vs PCIe DMA accuracy experiment.

Protocol
--------
The C helper (`gb_prime_cpuhit`, mode=cpuhit) holds a 1 GB hugepage and the
target T = 0x21a0180 (set 6, slice 8).  For every trial it does:

  hot  : wbinvd -> load T -> load 19 same-set lines (T + 19 = 20 ways)
  cold : wbinvd -> load 20 same-set lines (T not resident)

Then it signals `cpuhit_ready`.  Python probes T with K DMA reads, writes
`cpuhit_go`, and the C helper performs one `rdtscp` load of T.  A post-CPU
DMA probe checks whether the CPU load changed the state.

Everything is same-set: the 20 subset offsets are stride 0x20000 from the
CBox map, so set_index = (PA>>6)&0x7FF is identical to T, and the CBox slice
is the measured slice 8.
"""
import argparse
import os
import random
import statistics
import sys
import time

sys.path.insert(0, '/home/riscv/PCIeDMA/scripts/mes')
from mes_agegraph import Dma, MES, T, load_pool, wa  # noqa: E402

POOL_MAP = '/home/riscv/PCIeDMA/results/cbox_1200.csv'
OUT = '/home/riscv/PCIeDMA/results/cpu_vs_dma_sameset.csv'


def read_kv(path):
    try:
        txt = open(path).read()
    except OSError:
        return {}
    out = {}
    for tok in txt.replace('\n', ' ').split():
        if '=' in tok:
            k, v = tok.split('=', 1)
            out[k] = v
    return out


def wait_for(path, key, value, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        d = read_kv(path)
        if d.get(key) == str(value):
            return d
        time.sleep(0.0005)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--hot', type=int, default=200)
    ap.add_argument('--cold', type=int, default=200)
    ap.add_argument('--k', type=int, default=8, help='DMA reads per trial before CPU')
    ap.add_argument('--kpost', type=int, default=4, help='DMA reads after CPU')
    ap.add_argument('--hotn', type=int, default=17,
                    help='subset lines loaded in the hot state (target + hotn <= 20)')
    ap.add_argument('--out', default=OUT)
    a = ap.parse_args()

    lines = open('%s/gb_page.txt' % MES).read().strip().splitlines()
    gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))
    pool, sl = load_pool(POOL_MAP, t_off=T, nwant=20)
    if len(pool) < 20:
        raise SystemExit('pool has only %d same-slice lines' % len(pool))
    print('gb_v=%#x gb_p=%#x slice=%d target=%#x set=%d' %
          (gb_v, gb_p, sl, T, (T >> 6) & 0x7ff))
    print('subset: ' + ' '.join('%#x' % o for o in pool))

    wa('%s/subset.txt' % MES,
       ''.join('%x,%x\n' % (gb_v + o, gb_p + o) for o in pool))
    wa('%s/cpuhit_hotn.txt' % MES, '%d\n' % a.hotn)
    wa('%s/mode' % MES, 'cpuhit\n')
    time.sleep(0.05)

    dma = Dma('166.111.238.97', 9903)
    tid0 = int(time.time() * 1000) * 1000
    trials = [1] * a.hot + [0] * a.cold
    random.Random(20261205).shuffle(trials)
    rows = []
    for i, state in enumerate(trials):
        tid = tid0 + i + 1
        for f in ('cpuhit_ready', 'cpuhit_go', 'cpuhit_done', 'cpu_result'):
            try:
                os.unlink('%s/%s' % (MES, f))
            except OSError:
                pass
        wa('%s/cpuhit_state.txt' % MES, '%d\n' % state)
        wa('%s/target.txt' % MES, '%x %d\n' % (gb_v + T, tid))
        if wait_for('%s/cpuhit_ready' % MES, 'id', tid) is None:
            print('trial %d: no ready (state=%d)' % (i, state))
            continue
        pre = [dma.probe(gb_p + T) for _ in range(a.k)]
        open('%s/cpuhit_go' % MES, 'w').write('go\n')
        if wait_for('%s/cpuhit_done' % MES, 'id', tid) is None:
            print('trial %d: no done (state=%d)' % (i, state))
            continue
        cpu = int(read_kv('%s/cpu_result' % MES).get('cycles', -1))
        post = [dma.probe(gb_p + T) for _ in range(a.kpost)]
        pre = [x for x in pre if x is not None]
        post = [x for x in post if x is not None]
        rows.append((i, state, tid, cpu, pre, post))
        if (i + 1) % 50 == 0:
            print('  %d/%d' % (i + 1, len(trials)), flush=True)

    dma.close()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, 'w') as f:
        f.write('i,state,tid,cpu,pre,post\n')
        for i, state, tid, cpu, pre, post in rows:
            f.write('%d,%d,%d,%d,%s,%s\n' %
                    (i, state, tid, cpu,
                     '|'.join(map(str, pre)), '|'.join(map(str, post))))
    print('wrote', a.out, 'rows', len(rows))

    # ---------------- summary ----------------
    def med(v):
        return statistics.median(v) if v else float('nan')

    print('\n=== distributions ===')
    for state, name in ((1, 'hot'), (0, 'cold')):
        rs = [r for r in rows if r[1] == state]
        cpu = [r[3] for r in rs]
        pre = [x for r in rs for x in r[4]]
        post = [x for r in rs for x in r[5]]
        print('%-4s n=%3d  cpu med=%6.1f mean=%6.1f  dma_pre med=%5.1f mean=%5.2f  dma_post med=%5.1f'
              % (name, len(rs), med(cpu), statistics.mean(cpu) if cpu else float('nan'),
                 med(pre), statistics.mean(pre) if pre else float('nan'), med(post)))

    # per-decision accuracy; CPU threshold 200, DMA threshold 98
    print('\n=== per-decision accuracy ===')
    for k in (1, 2, 4, 8):
        if k > a.k:
            break
        ok_cpu = ok_dma = n = 0
        for _, state, _, cpu, pre, _ in rows:
            if len(pre) < k:
                continue
            n += 1
            # CPU: one sample per trial, threshold 200
            ok_cpu += ((cpu < 200) == (state == 1))
            # DMA: median of first k reads, threshold 98
            ok_dma += ((med(pre[:k]) < 98) == (state == 1))
        if n:
            print('K=%d  n=%d  CPU err=%.3f%%  DMA err=%.3f%%' %
                  (k, n, 100.0 * (n - ok_cpu) / n, 100.0 * (n - ok_dma) / n))

    # perturbation: cold trials whose post-CPU DMA is in the hit band
    cold = [r for r in rows if r[1] == 0]
    hot = [r for r in rows if r[1] == 1]
    if cold:
        flipped = sum(1 for r in cold if r[5] and med(r[5]) < 98)
        print('\nCPU self-pollution: cold trials with post-CPU DMA<98: %d/%d = %.1f%%'
              % (flipped, len(cold), 100.0 * flipped / len(cold)))
    if hot:
        still = sum(1 for r in hot if r[5] and med(r[5]) < 98)
        print('CPU on hot: still hot after CPU load: %d/%d = %.1f%%'
              % (still, len(hot), 100.0 * still / len(hot)))


if __name__ == '__main__':
    main()
