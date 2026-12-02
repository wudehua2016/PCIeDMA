#!/usr/bin/env python3.8
"""满态插入年龄实验：先填 kfill 行 → 插入 T → rhits 次命中 → kafter 次压力 → 探 T

这是「条件插入年龄」真正被检验的地方：T 插入时 set 已满，
插入年龄 M 直接决定它是活还是立刻当受害者。
"""
import argparse, os, sys, time

sys.path.insert(0, '/home/riscv/PCIeDMA/scripts/mes')
import mes_agegraph as M

MES = '/tmp/mes'


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fills', type=int, nargs='+', default=[0, 14, 15, 16, 17, 18, 19, 20])
    ap.add_argument('--after', type=int, nargs='+', default=[0, 1, 2, 3, 4])
    ap.add_argument('--rhits', type=int, nargs='+', default=[0])
    ap.add_argument('--trials', type=int, default=15)
    ap.add_argument('--out', default='/home/riscv/PCIeDMA/results/agefill.csv')
    ap.add_argument('--npool', type=int, default=60)
    ap.add_argument('--pool-map', default='/home/riscv/PCIeDMA/results/cbox_1200.csv')
    a = ap.parse_args()

    pool, sl = M.load_pool(a.pool_map, nwant=a.npool)
    R = M.Runner(pool=pool)
    P = R.gb_p
    wa('%s/mode' % MES, 'agefill\n')
    time.sleep(0.05)

    def trial(kfill, kafter, rhits):
        R.tid += 1
        wa('%s/agefill.txt' % MES, '%d %d %d\n' % (kfill, kafter, rhits))
        wa('%s/target.txt' % MES, '%x %d\n' % (R.gb_v + M.T, R.tid))
        wa('%s/mode' % MES, 'agefill\n')
        dl = time.time() + 5
        while time.time() < dl:
            try:
                if ('id=%d' % R.tid) in open('%s/age_result' % MES).read():
                    break
            except Exception:
                pass
            time.sleep(0.0005)
        time.sleep(R.delay)
        t = R.dma.probe(P + M.T)
        c = R.dma.probe(P + M.C)
        f = R.dma.probe(P + M.F)
        return (t, c, f)

    rows = []
    for rh in a.rhits:
        print('=== rhits=%d ===' % rh)
        print('  kfill\\kafter  ' + ''.join('%6d' % j for j in a.after))
        for kf in a.fills:
            line = '     %2d        ' % kf
            for j in a.after:
                hits = 0
                for _ in range(a.trials):
                    tri = trial(kf, j, rh)
                    if tri[0] is not None and tri[1] is not None and tri[2] is not None:
                        if abs(tri[0] - tri[1]) <= abs(tri[0] - tri[2]):
                            hits += 1
                    rows.append((rh, kf, j, tri[0], tri[1], tri[2]))
                line += '%5d%%' % (100 * hits // a.trials)
            print(line, flush=True)
        print()

    with open(a.out, 'w') as fo:
        fo.write('# agefill: rhits,kfill,kafter,rttT,rttC,rttF\n')
        for r in rows:
            fo.write('%d,%d,%d,%s,%s,%s\n' % r)
    print('写出', a.out)
    R.dma.close()


if __name__ == '__main__':
    main()
