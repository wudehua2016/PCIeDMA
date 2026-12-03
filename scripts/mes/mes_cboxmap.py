#!/usr/bin/env python3.8
"""在当前 1GB 大页基址下重建「偏移 → slice」映射（uncore CBox LLC_LOOKUP argmax）。

用于恢复同余地址集：stride 0x20000 保证 set_index 不变，再由本工具把
同一 slice 的偏移筛出来，才是真正会互相驱逐的 20+ 行。
"""
import os, sys, time, argparse

MES = '/tmp/mes'


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--step', type=lambda x: int(x, 0), default=0x20000)
    ap.add_argument('--base', type=lambda x: int(x, 0), default=0x180)
    ap.add_argument('--n', type=int, default=8192)
    ap.add_argument('--iters', type=int, default=20000)
    ap.add_argument('--out', default='/home/riscv/PCIeDMA/results/cbox_map.csv')
    a = ap.parse_args()

    lines = open('%s/gb_page.txt' % MES).read().strip().splitlines()
    gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))
    print('vbase=0x%x pbase=0x%x  step=0x%x n=%d iters=%d' % (gb_v, gb_p, a.step, a.n, a.iters))

    offs = [a.base + i * a.step for i in range(a.n)]
    # 先删掉上一次的结果，否则"行数 >= 请求数"会立刻命中陈旧文件
    try:
        os.remove('%s/cbox_result.txt' % MES)
    except OSError:
        pass
    wa('%s/cbox_list.txt' % MES,
       ''.join('%x,%x\n' % (gb_v + o, gb_p + o) for o in offs))
    wa('%s/flood_passes.txt' % MES, '%d\n' % a.iters)
    tid = int(time.time() * 1000) * 1000
    wa('%s/cbox_id.txt' % MES, '%d\n' % tid)
    wa('%s/mode' % MES, 'cbox\n')

    t0 = time.time()
    last = -1
    while True:
        time.sleep(0.5)
        try:
            res = open('%s/cbox_result.txt' % MES).read().splitlines()
        except Exception:
            continue
        if len(res) == last and time.time() - t0 > 3:
            break
        last = len(res)
        if len(res) >= len(offs):
            break
        print('  ... %d/%d  %.0fs' % (len(res), len(offs), time.time() - t0), flush=True)
        if time.time() - t0 > 3600:
            break

    rows = []
    for ln in open('%s/cbox_result.txt' % MES):
        p = ln.split()
        if len(p) == 4:
            rows.append((int(p[0], 16) - gb_p, int(p[1]), int(p[2]), int(p[3])))
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, 'w') as f:
        f.write('# offset,cbox,best,total  (base 0x%x, step 0x%x, iters %d)\n' % (gb_p, a.step, a.iters))
        f.write('offset,cbox,best,total\n')
        for o, c, b, t in rows:
            f.write('%x,%d,%d,%d\n' % (o, c, b, t))
    print('写出 %s  (%d 行, %.0fs)' % (a.out, len(rows), time.time() - t0))

    from collections import Counter
    cnt = Counter(c for _, c, _, _ in rows)
    print('slice 分布:', dict(sorted(cnt.items())))


if __name__ == '__main__':
    main()
