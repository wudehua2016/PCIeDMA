#!/usr/bin/env python3.8
"""复现 Abel & Reineke (nanoBench) Fig.3 的年龄图，本机版。

协议（gb_prime 的 repro3 模式，一次原子完成）：
  clflush 全部目标行 + 新鲜行
  → 按序访问 B0..B(n-1) 把 set 填满
  → 再访问一次 B_hit（一次命中）
  → N 次「flush + 访问」新鲜行
  → prime 参考行 C / flush 参考行 F
驱动侧随后打乱顺序，把 n 条目标行各探一次（每条配一次 C 探针）。

与论文的差异（必须写在图注里）：
  · 论文横轴被 Ivy Bridge 的 follower-set 机制压缩了 ~16×（12 路却画到 200），
    本机没有 follower set 的证据，横轴就是原始插入次数（1 条 = 1 个 way）。
  · 论文纵轴是 64 个 set 的命中计数（0..64），本机是 N 次试验的命中次数。
"""
import argparse, os, random, sys, time

sys.path.insert(0, '/home/riscv/PCIeDMA/scripts/mes')
import mes_agegraph as M

MES = '/tmp/mes'


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fills', type=int, nargs='+', default=[20])
    ap.add_argument('--nmax', type=int, default=24)
    ap.add_argument('--trials', type=int, default=12)
    ap.add_argument('--hit', type=int, default=4, help='单个额外命中的目标下标（论文里是 B4）')
    ap.add_argument('--reverse', type=int, default=0,
                    help='1=倒序填充（诊断异常跟随位置还是跟随地址）')
    ap.add_argument('--inject-foreign', type=int, default=-1,
                    help='把第 K 个目标换成一条异 slice 的行（负对照）')
    ap.add_argument('--control', type=int, default=0,
                    help='0=全部命中；1=全部不命中；2=逐试验交替（同批对照，推荐）')
    ap.add_argument('--wbinvd', type=int, default=0,
                    help='1=每轮试验前用 /dev/wbinvd 清空整个 cache（默认 0=只 clflush 我们的行）')
    ap.add_argument('--hit-after', type=int, default=0,
                    help='填到第几条时命中（0=填完再命中，即原协议）')
    ap.add_argument('--delay', type=int, default=0,
                    help='额外命中之前等待的周期数（让填充的 fill 落盘）')
    ap.add_argument('--hits', type=int, nargs='+', default=None,
                    help='一次试验里给多个目标额外命中一次（如 --hits 4 6 8）')
    ap.add_argument('--pool-map', default='/home/riscv/PCIeDMA/results/cbox_1200.csv')
    ap.add_argument('--pool-t', type=lambda x: int(x, 0), default=None,
                    help='用于分组的偏移（默认 M.T）；换 set 时要跟着换')
    ap.add_argument('--out', default='/home/riscv/PCIeDMA/results/fig3_repro.csv')
    a = ap.parse_args()

    pool, sl = M.load_pool(a.pool_map, t_off=(a.pool_t if a.pool_t else M.T), nwant=80)
    R = M.Runner(pool=pool)
    P = R.gb_p
    hits = a.hits if a.hits else [a.hit]
    print('pbase=0x%x slice=%d 池 %d 行  额外命中: %s' % (P, sl, len(pool), hits))
    wa('%s/use_wbinvd.txt' % MES, '%d\n' % a.wbinvd)
    wa('%s/repro_delay.txt' % MES, '%d\n' % a.delay)
    if a.hits:
        wa('%s/repro_hits.txt' % MES, ' '.join(str(h) for h in a.hits) + '\n')
    else:
        try:
            os.remove('%s/repro_hits.txt' % MES)
        except OSError:
            pass

    def setup(n):
        tgt = pool[:n]
        if a.inject_foreign >= 0 and a.inject_foreign < len(tgt):
            # 从同一张表里挑一条 cbox 与目标组不同的偏移，替换掉该位置
            d = {}
            for ln in open(a.pool_map):
                if ln.startswith('#') or ln.startswith('offset,'):
                    continue
                q = ln.strip().split(',')
                d[int(q[0], 16)] = int(q[1])
            group = d[tgt[0]]
            foreign = [o for o, c in sorted(d.items()) if c != group]
            if not foreign:
                raise SystemExit('表里没有异 slice 的偏移')
            old = tgt[a.inject_foreign]
            tgt[a.inject_foreign] = foreign[0]
            print('注入异 slice 行: 位置 %d  %#x(slice %d) -> %#x(slice %d)'
                  % (a.inject_foreign, old, group, foreign[0], d[foreign[0]]))
        fsh = pool[n:n + 60]
        if len(fsh) < a.nmax:
            raise SystemExit('新鲜行不够: %d < %d' % (len(fsh), a.nmax))
        wa('%s/repro_targets.txt' % MES,
           ''.join('%x,%x\n' % (R.gb_v + o, R.gb_p + o) for o in tgt))
        wa('%s/repro_fresh.txt' % MES,
           ''.join('%x,%x\n' % (R.gb_v + o, R.gb_p + o) for o in fsh))
        wa('%s/mode' % MES, 'repro3\n')
        time.sleep(0.05)
        return tgt, fsh

    def trial(N, tgt, use_hit=True):
        R.tid += 1
        hidx = hits[0] if use_hit else 99          # 99 越界 → C 端不做额外访问
        wa('%s/repro.txt' % MES, '%d %d %d %d\n' % (hidx, N, a.hit_after, a.reverse))
        wa('%s/repro_id.txt' % MES, '%d\n' % R.tid)
        wa('%s/mode' % MES, 'repro3\n')
        dl = time.time() + 5
        while time.time() < dl:
            try:
                if ('id=%d' % R.tid) in open('%s/repro_done.txt' % MES).read():
                    break
            except Exception:
                pass
            time.sleep(0.0005)
        time.sleep(R.delay)
        # 每 trial 只测一次参考（C=驻留、F=驱逐），缩短状态寿命窗口；
        # 跨 trial 漂移由"同 trial 参考"吸收，trial 内漂移实测 <1 cycle。
        c = R.dma.probe(P + M.C)
        f = R.dma.probe(P + M.F)
        order = list(range(len(tgt)))
        random.shuffle(order)
        res = {}
        for i in order:
            x = R.dma.probe(P + tgt[i])
            res[i] = (x, c, 1 if (x is not None and c is not None and (x - c) < 2.5) else 0)
        res['_ref'] = (c, f, 0)
        return res, (1 if use_hit else 0)

    rows = []
    for n in a.fills:
        targets, fresh = setup(n)
        print('=== 填 %d 路（额外命中 %s）===' % (n, ['B%d' % h for h in hits]))
        for N in range(0, a.nmax + 1):
            hitcnt = [0] * n
            for t in range(a.trials):
                if a.control == 1:
                    use_hit = False
                elif a.control == 2:
                    use_hit = (t % 2 == 0)
                else:
                    use_hit = True
                res, cond = trial(N, targets, use_hit)
                for i, (x, c, h) in res.items():
                    if i == '_ref':
                        continue
                    hitcnt[i] += h
                    rows.append((n, N, i, x, c, h, cond))
            print('  N=%2d  ' % N + ' '.join('%2d' % h for h in hitcnt), flush=True)
        print()

    with open(a.out, 'w') as f:
        f.write('# fig3 repro: fill,N,idx,rttX,rttC,hit,cond  extra_hits=%s control=%d\n'
                % (hits, a.control))
        f.write('fill,N,idx,rttX,rttC,hit,cond\n')
        for r in rows:
            f.write('%d,%d,%d,%s,%s,%d,%d\n' % r)
    print('写出', a.out)
    R.dma.close()


if __name__ == '__main__':
    main()
