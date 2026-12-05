#!/usr/bin/env python3.8
"""DMA 读是否"分配"——看受害者（pressure test）。

协议（每 trial）：
  1. fill：把 N 条同 set 行填满（gb_prime repro3，命中关闭）
  2. before：DMA 逐条探测这 N 条 → 谁还在
  3. 施加压力（三条腿之一）：
       A 处理组：DMA 读 M 条【同 set】入侵行
       B 阴性对照：DMA 读 M 条【不同 set】入侵行（偏移 +0x40，set_index 必不同）
       C 阳性对照：CPU 访问（flush+access）M 条【同 set】入侵行
  4. after：再探测这 N 条 → 统计被驱逐了几条

判读：
  A ≈ B << C  → DMA 读不分配（现有结论成立）
  A ≈ C >> B  → DMA 读会分配（结论被推翻）
"""
import argparse, os, random, sys, time

sys.path.insert(0, '/home/riscv/PCIeDMA/scripts/mes')
import mes_agegraph as M

MES = '/tmp/mes'


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


class Rig:
    def __init__(self, host='166.111.238.97', port=9903, delay=0.006):
        lines = open(MES + '/gb_page.txt').read().strip().splitlines()
        self.gb_v, self.gb_p = (int(x, 16) for x in lines[0].split(','))
        self.dma = M.Dma(host, port)
        self.tid = int(time.time() * 1000) * 1000
        self.delay = delay
        # repro3/touch 都从 ref.txt 读参考行；不写就不会 prime C / flush F
        wa(MES + '/ref.txt', '%x,%x\n%x,%x\n' % (
            self.gb_v + M.C, self.gb_p + M.C, self.gb_v + M.F, self.gb_p + M.F))

    # ---- 1. 填满 N 条 ----
    def fill(self, resident, scratch):
        self.tid += 1
        wa(MES + '/repro_targets.txt', ''.join(
            '%x,%x\n' % (self.gb_v + o, self.gb_p + o) for o in resident))
        wa(MES + '/repro_fresh.txt', ''.join(
            '%x,%x\n' % (self.gb_v + o, self.gb_p + o) for o in scratch))
        wa(MES + '/repro.txt', '99 0 0 0\n')          # 无额外命中、无压力
        wa(MES + '/repro_id.txt', '%d\n' % self.tid)
        wa(MES + '/mode', 'repro3\n')
        dl = time.time() + 5
        while time.time() < dl:
            try:
                if ('id=%d' % self.tid) in open(MES + '/repro_done.txt').read():
                    return True
            except Exception:
                pass
            time.sleep(0.0005)
        return False

    # ---- 2/4. 逐条探测（同试验 C/F 参考）----
    def _med(self, off, k=3):
        v = sorted(x for x in (self.dma.probe(self.gb_p + off) for _ in range(k))
                   if x is not None)
        return v[len(v) // 2] if v else None

    def probe_set(self, offs):
        c = self._med(M.C)
        f = self._med(M.F)
        thr = None
        if c is not None and f is not None and abs(c - f) >= 2:
            thr = (c + f) / 2.0
        order = list(offs)
        random.shuffle(order)
        out = {}
        for o in order:
            x = self.dma.probe(self.gb_p + o)
            out[o] = None if (thr is None or x is None) else (x < thr)
        return out, c, f

    # ---- 3A/3B. DMA 读 M 条 ----
    def dma_read(self, offs):
        out = []
        for o in offs:
            out.append(self.dma.probe(self.gb_p + o))
        return out

    # ---- 3C. CPU 访问 M 条 ----
    def touch(self, offs):
        self.tid += 1
        wa(MES + '/touch_list.txt', ''.join(
            '%x,%x\n' % (self.gb_v + o, self.gb_p + o) for o in offs))
        wa(MES + '/touch_id.txt', '%d\n' % self.tid)
        wa(MES + '/mode', 'touch\n')
        dl = time.time() + 5
        while time.time() < dl:
            try:
                if ('id=%d' % self.tid) in open(MES + '/touch_done.txt').read():
                    return True
            except Exception:
                pass
            time.sleep(0.0005)
        return False

    def close(self):
        self.dma.close()


def load_pool(path, n, t_off):
    d = {}
    for ln in open(path):
        if ln.startswith('#') or ln.startswith('offset,'):
            continue
        p = ln.strip().split(',')
        d[int(p[0], 16)] = int(p[1])
    c = d[t_off]
    same = [o for o in sorted(d) if d[o] == c and o != t_off]
    return same[:n], c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--n-fill', type=int, default=24,
                    help='填充条数，应 > 相联度（过填以保证 set 满）')
    ap.add_argument('--arms', default='ABC',
                    help='要跑哪几条腿，例如 A / AB / ABC')
    ap.add_argument('--min-resident', type=int, default=18,
                    help='before 至少这么多条驻留，才认为 set 是满的')
    ap.add_argument('--n-intrude', type=int, default=16)
    ap.add_argument('--trials', type=int, default=60)
    ap.add_argument('--target', type=lambda x: int(x, 0), default=0x21a0180)
    ap.add_argument('--pool-map', default='/home/riscv/PCIeDMA/results/cbox_1200.csv')
    ap.add_argument('--out', default='/home/riscv/PCIeDMA/pcie_probe_semantics/pressure_test/results/pressure.csv')
    a = ap.parse_args()

    need = a.n_fill + a.n_intrude
    pool, sl = load_pool(a.pool_map, need + 8, a.target)
    if len(pool) < need:
        raise SystemExit('同 slice 候选不足: %d < %d' % (len(pool), need))

    resident = pool[:a.n_fill]
    same_set = pool[a.n_fill:a.n_fill + a.n_intrude]          # A/C 用：同 set
    other_set = [o + 0x100 for o in same_set]                 # B 用：set_index +4（避开 C 的 set 7）
    scratch = pool[-8:]                                        # 填充时一并 flush 的无关行

    print('T=0x%x slice=%d  填 %d 条（过填，保证 set 满）  入侵 %d 条  试验 %d 次  满态门槛 before>=%d'
          % (a.target, sl, len(resident), len(same_set), a.trials, a.min_resident))
    print('A/C 入侵行:', ['%#x' % o for o in same_set[:3]], '...')
    print('B   入侵行:', ['%#x' % o for o in other_set[:3]], '...')

    rig = Rig()
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    rows = []
    random.seed(1)

    for t in range(a.trials):
        # 选定的腿在同一 trial 内交替，共享时间窗
        for arm in a.arms:
            if not rig.fill(resident, scratch):
                continue
            time.sleep(rig.delay)
            before, c0, f0 = rig.probe_set(resident)
            nb = sum(1 for v in before.values() if v)
            rtts = []
            if arm == 'C':
                rig.touch(same_set)
            elif arm == 'A':
                rtts = rig.dma_read(same_set)
            else:
                rtts = rig.dma_read(other_set)
            time.sleep(rig.delay)
            after, c1, f1 = rig.probe_set(resident)
            na = sum(1 for v in after.values() if v)
            if nb < a.min_resident or na is None:
                rows.append((t, arm, nb, na, c0, f0, c1, f1, 'SKIP',
                             '|'.join('' if x is None else str(x) for x in rtts)))
                continue
            if any(v is None for v in after.values()):
                rows.append((t, arm, nb, na, c0, f0, c1, f1, 'SKIP',
                             '|'.join('' if x is None else str(x) for x in rtts)))
                continue
            rows.append((t, arm, nb, na, c0, f0, c1, f1, '',
                         '|'.join('' if x is None else str(x) for x in rtts)))
        if (t + 1) % 10 == 0:
            done = [r for r in rows if not r[8]]
            print('  trial %d/%d  有效 %d' % (t + 1, a.trials, len(done)), flush=True)

    with open(a.out, 'w') as f:
        f.write('# trial,arm,before_res,after_res,rttC0,rttF0,rttC1,rttF1,note,intruder_rtts\n')
        for r in rows:
            f.write('%d,%s,%d,%d,%s,%s,%s,%s,%s,%s\n' % r)
    print('写出', a.out)

    for arm in a.arms:
        v = [r[2] - r[3] for r in rows if r[1] == arm and not r[8]]
        if v:
            v.sort()
            print('  %s: n=%3d  被驱逐 中位=%d  均值=%.2f  范围 %d-%d'
                  % (arm, len(v), v[len(v) // 2], sum(v) / len(v), v[0], v[-1]))
    rig.close()


if __name__ == '__main__':
    main()
