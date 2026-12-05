#!/usr/bin/env python3.8
"""PRP (Prime + Rank + Prune) 与 Probe+Prune 基线的对比实验。

论文只有五阶段文字描述（main.tex:750-768），没有伪代码。本实现按文字落地，
并在 README 里逐条标注解释；不可视为论文实现的唯一形式。

用法:
  prp.py --pool 60 --reps 3 --rank-rounds 5 --out results/prp.csv
"""
import argparse, csv, os, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, '/home/riscv/PCIeDMA/scripts/mes')
import mes_agegraph as M
from prp_probe import Prober


def load_pool(path, n, t_off):
    """取与 t_off 同 slice 的前 n 条偏移（不含 t_off 本身）"""
    d = {}
    for ln in open(path):
        if ln.startswith('#') or ln.startswith('offset,'):
            continue
        p = ln.strip().split(',')
        d[int(p[0], 16)] = int(p[1])
    c = d[t_off]
    same = [o for o in sorted(d) if d[o] == c and o != t_off]
    return same[:n], c


class Rec:
    """记录 (run, 算法, 轮次, 候选集大小)，用于画曲线"""

    def __init__(self, run=0):
        self.rows = []
        self.run = run

    def add(self, algo, rnd, size, note='', accepted=None):
        if accepted is None:
            accepted = size
        self.rows.append((self.run, algo, rnd, size, note, accepted))


def evicts(prober, s, reps, thresh=0.5, min_valid=4):
    """概率式判据：重复 reps 次，驱逐比例 >= thresh 即认为"该集合能驱逐 T"。
    单次判决不可靠（阈值附近是斜坡），必须用比例。"""
    votes = 0
    got = 0
    tries = 0
    while got < reps and tries < reps * 3:
        tries += 1
        r = prober.target_evicted(s)
        if r is None:
            continue
        got += 1
        votes += 1 if r else 0
    if got < min_valid:
        return None
    return (votes / got) >= thresh


def rank_by_evictions(prober, s, rounds):
    """S2：反复淹没，统计每行被驱逐次数；never-evicted 在前，其余按次数升序"""
    cnt = {o: 0 for o in s}
    for _ in range(rounds):
        t_ev, ev = prober.scan(s)
        if ev is None:
            continue
        for o, m in ev.items():
            if m:
                cnt[o] += 1
    return sorted(s, key=lambda o: (cnt[o], o))


def run_prp(prober, pool, prober_reps, rank_rounds, rec, max_rounds=400):
    """PRP：S2 排名 → S3 按排名重排 → S4 批量删+回滚 → 单条收敛 → S5 终止"""
    s = list(pool)
    rnd = 0
    rec.add('PRP', rnd, len(s), 'start', len(s))

    while rnd < max_rounds and len(s) > 2:
        ranked = rank_by_evictions(prober, s, max(1, rank_rounds // 2))

        # ---- 批量阶段：试图一次删掉最弱的一半（失败则回滚并转单条）----
        if len(s) > 8:
            keep = ranked[:max(2, len(ranked) // 2)]     # 保强的一半
            rnd += 1
            ok = evicts(prober, keep, prober_reps)
            if ok:
                rec.add('PRP', rnd, len(keep), 'batch -%d' % (len(s) - len(keep)), len(keep))
                s = keep
                continue
            rec.add('PRP', rnd, len(keep), 'batch -%d (rejected)' % (len(s) - len(keep)), len(s))
            rec.add('PRP', rnd, len(s), 'ROLLBACK', len(s))   # 论文图里的向上跳变

        # ---- 单条阶段：从最弱的一端开始逐条试删，成功一条就重排重来 ----
        progressed = False
        for x in reversed(ranked):
            trial = [o for o in s if o != x]
            rnd += 1
            ok = evicts(prober, trial, prober_reps)
            rec.add('PRP', rnd, len(trial), 'try -1' if ok else 'try -1 (rejected)',
                    len(trial) if ok else len(s))
            if ok:
                s = trial
                progressed = True
                break
            if rnd >= max_rounds:
                break
        if not progressed:
            break                                    # S5：再删任何一条都不行
    return s, rnd


def run_baseline(prober, pool, prober_reps, rec, max_rounds=400):
    """Probe+Prune：固定顺序，逐行试删，不排序、不调序、不回滚"""
    s = list(pool)
    rnd = 0
    rec.add('Probe+Prune', rnd, len(s), 'start', len(s))
    i = 0
    while i < len(s) and rnd < max_rounds:
        cand = s[:i] + s[i + 1:]
        rnd += 1
        ok = evicts(prober, cand, prober_reps)
        rec.add('Probe+Prune', rnd, len(cand), 'try -1' if ok else 'try -1 (rejected)',
                len(cand) if ok else len(s))
        if ok:
            s = cand          # 删掉，i 不动（下一条顶上）
        else:
            i += 1
    return s, rnd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pool', type=int, default=60)
    ap.add_argument('--reps', type=int, default=3, help='每次判定重复几次取多数')
    ap.add_argument('--rank-rounds', type=int, default=5)
    ap.add_argument('--target', type=lambda x: int(x, 0), default=0x21a0180)
    ap.add_argument('--pool-map', default='/home/riscv/PCIeDMA/results/cbox_1200.csv')
    ap.add_argument('--out', default='/home/riscv/PCIeDMA/prp/results/prp.csv')
    ap.add_argument('--max-rounds', type=int, default=400)
    ap.add_argument('--repeats', type=int, default=1, help='每个算法重复几次（独立运行）')
    a = ap.parse_args()

    pool, sl = load_pool(a.pool_map, a.pool, a.target)
    print('目标 T=0x%x  slice=%d  候选池 %d 条  重复 %d 次'
          % (a.target, sl, len(pool), a.repeats))

    pr = Prober(a.target)

    # ---- S1：整池能否驱逐 T（只验一次）----
    t0 = time.time()
    ok = evicts(pr, pool, a.reps)
    print('S1 整池能否驱逐 T: %s  (%.1fs)' % (ok, time.time() - t0))
    if not ok:
        print('!! 整池不能驱逐 T，检查 pool 是否同 slice / 容量是否够')
        pr.close()
        return 1

    all_rows = []
    summary = {'PRP': [], 'Probe+Prune': []}
    for run in range(a.repeats):
        rec = Rec(run)
        t0 = time.time()
        s_prp, r_prp = run_prp(pr, pool, a.reps, a.rank_rounds, rec, a.max_rounds)
        t_prp = time.time() - t0
        t0 = time.time()
        s_base, r_base = run_baseline(pr, pool, a.reps, rec, a.max_rounds)
        t_base = time.time() - t0
        summary['PRP'].append((len(s_prp), r_prp, t_prp))
        summary['Probe+Prune'].append((len(s_base), r_base, t_base))
        print('  run %d: PRP %d 条/%d 轮 (%.1fs)   baseline %d 条/%d 轮 (%.1fs)'
              % (run, len(s_prp), r_prp, t_prp, len(s_base), r_base, t_base))
        all_rows.extend(rec.rows)

    for algo in ('PRP', 'Probe+Prune'):
        v = summary[algo]
        if v:
            sizes = [x[0] for x in v]
            rnds = [x[1] for x in v]
            print('%s: 集合 %d-%d (中位 %d)  轮数 %d-%d (中位 %d)'
                  % (algo, min(sizes), max(sizes), sorted(sizes)[len(sizes)//2],
                     min(rnds), max(rnds), sorted(rnds)[len(rnds)//2]))

    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['run', 'algo', 'round', 'candidate_size', 'note', 'accepted'])
        for r in all_rows:
            w.writerow(r)
    print('写出', a.out)
    pr.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
