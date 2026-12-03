#!/usr/bin/env python3.8
"""PRP 的硬件层：一轮「prime T + 单遍淹没 subset」+ 逐行 DMA 探测。

复用现有链路，不新增 C 代码：
  gb_prime 的 flood1 模式 = clflush T → access T → 按序 access subset 每行一次
  之后由宿主侧用 DMA 单发探测 T（以及 subset 的每一行）。
"""
import os, sys, time

sys.path.insert(0, '/home/riscv/PCIeDMA/scripts/mes')
import mes_agegraph as M

MES = '/tmp/mes'


class Prober:
    def __init__(self, target_off, host='166.111.238.97', port=9903):
        lines = open(MES + '/gb_page.txt').read().strip().splitlines()
        self.gb_v, self.gb_p = (int(x, 16) for x in lines[0].split(','))
        self.tgt = target_off
        self.dma = M.Dma(host, port)
        self.tid = int(time.time() * 1000) * 1000
        M.wa(MES + '/ref.txt', '%x,%x\n%x,%x\n' % (
            self.gb_v + M.C, self.gb_p + M.C, self.gb_v + M.F, self.gb_p + M.F))
        M.wa(MES + '/mode', 'mes\n')
        time.sleep(0.05)

    # ---- 一次试验：prime T，单遍淹没 subset，静默 ----
    def _run(self, subset):
        self.tid += 1
        M.wa(MES + '/subset.txt', ''.join(
            '%x,%x\n' % (self.gb_v + o, self.gb_p + o) for o in subset))
        time.sleep(0.006)   # 让 gb_prime 的下一轮循环先读到新 subset（它每轮先读 subset 再读 target）
        M.wa(MES + '/target.txt', '%x %d\n' % (self.gb_v + self.tgt, self.tid))
        M.wa(MES + '/ref.txt', '%x,%x\n%x,%x\n' % (
            self.gb_v + M.C, self.gb_p + M.C, self.gb_v + M.F, self.gb_p + M.F))
        M.wa(MES + '/mode', 'mes\n')
        dl = time.time() + 5
        while time.time() < dl:
            try:
                st = open(MES + '/age_result').read()
                if ('id=%d' % self.tid) in st:
                    return True
            except Exception:
                pass
            time.sleep(0.0005)
        return False

    # ---- 判定：T 是否被驱逐（同试验 C/F 参考）----
    def target_evicted(self, subset):
        if not self._run(subset):
            return None
        time.sleep(0.003)
        # T 取 3 次中位数（DMA 读不分配，重复探测无副作用）
        ts = sorted(x for x in (self.dma.probe(self.gb_p + self.tgt) for _ in range(3))
                    if x is not None)
        if not ts:
            return None
        t = ts[len(ts) // 2]
        c = self.dma.probe(self.gb_p + M.C)
        f = self.dma.probe(self.gb_p + M.F)
        if None in (t, c, f):
            return None
        if abs(c - f) < 3:        # 命中带与驱逐带重叠 → 本次不可判
            return None
        return not (abs(t - c) <= abs(t - f))

    # ---- 一轮：淹没后扫描 T 与 subset 每一行，返回各自是否被驱逐 ----
    def scan(self, subset):
        if not self._run(subset):
            return None, None
        time.sleep(0.003)
        c = self.dma.probe(self.gb_p + M.C)
        f = self.dma.probe(self.gb_p + M.F)
        if c is None or f is None or abs(c - f) < 3:
            return None, None

        def miss(off):
            x = self.dma.probe(self.gb_p + off)
            return None if x is None else (not (abs(x - c) <= abs(x - f)))

        t_ev = miss(self.tgt)
        order = list(subset)
        import random
        random.shuffle(order)
        ev = {}
        for o in order:
            ev[o] = miss(o)
        return t_ev, ev

    def close(self):
        self.dma.close()
