#!/usr/bin/env python3.8
"""15 轮 EMPTY 条件: 自适应阈值下探窗口检测率评估
每轮: 基线 = 前500探中位数, 阈值 = 基线-3, 找 ≥10 探的连续窗口
"""
import sys, time, subprocess, statistics
sys.path.insert(0, '/home/riscv/PCIeDMA/scripts/mes')
from mes_dma_mes_stream import run_stream_round, T_PADDR

founds = 0
lens = []
for r in range(15):
    vals = run_stream_round([])
    if not vals:
        print(f"r{r}: 流失败", flush=True)
        continue
    base = statistics.median(vals[:500])
    thr = base - 3
    marks = [1 if v < thr else 0 for v in vals]
    # 最长连续段
    best = 0
    i = 0
    while i < len(marks):
        if marks[i]:
            j = i
            while j < len(marks) and marks[j]:
                j += 1
            best = max(best, j - i)
            i = j
        else:
            i += 1
    if best >= 10:
        founds += 1
        lens.append(best)
        print(f"r{r}: ✓ 下探窗口 {best} 探 ({best*44}µs) 基线={base} 阈值={thr}", flush=True)
    else:
        print(f"r{r}: ✗ 无下探 (最长 {best} 探) 基线={base}", flush=True)
print(f"\n检测率: {founds}/15, 窗口长度: {lens}")