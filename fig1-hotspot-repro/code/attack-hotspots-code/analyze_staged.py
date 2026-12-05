#!/usr/bin/env python3
"""Hotspot-feature comparison for attack algorithms from the three repos.

Cases:
  idle, benign, benign_fb          (timeseries2, controls)
  stack01, stack02                 (easy-linux-pwn x86-64)
  tcache, fastbin, unlink, spirit, largebin
                                   (CTF-All-In-One heap algorithms, glibc 2.31)
"""
import csv, collections, statistics, re
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties

BASE = Path('/home/riscv/paper/20250916-dma/upload')
DATA = BASE / 'data'
FIGS = BASE / 'figs'
FP = FontProperties(fname='/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc')

DELTA = 5
W = 0.5
CASES = ['idle', 'benign', 'benign_fb', 'stack01', 'stack02', 'overflow1',
         'tcache', 'fastbin', 'unlink', 'spirit', 'largebin']
# phase windows (seconds in sampler time)
PHASE = {
    'idle':      (1.50, 2.05, 2.25, 4.50),
    'benign':    (1.50, 2.05, 2.25, 4.50),
    'benign_fb': (1.50, 2.05, 2.25, 4.50),
    'stack01':   (1.50, 2.05, 2.25, 3.60),
    'stack02':   (1.50, 2.05, 2.25, 3.60),
    'overflow1': (1.50, 2.05, 2.25, 3.60),
    'tcache':    (1.50, 2.05, 2.25, 4.50),
    'fastbin':   (1.50, 2.05, 2.25, 4.50),
    'unlink':    (1.50, 2.05, 2.25, 4.50),
    'spirit':    (1.50, 2.05, 2.25, 4.50),
    'largebin':  (1.50, 2.05, 2.25, 4.50),
}

def load(path):
    rows = list(csv.DictReader(open(path)))
    br = collections.defaultdict(list); rt = {}
    for r in rows:
        rnd = int(r['round']); rt[rnd] = float(r['time'])
        br[rnd].append((r['label'], r['class'], int(r['rtt'])))
    samples = []
    for rnd, s in br.items():
        base = statistics.median([x[2] for x in s if x[1].startswith('cold')])
        for label, cls, rtt in s:
            samples.append((rt[rnd], label, (base - rtt) >= DELTA))
    return samples

def hot(samples, prefixes, lo, hi):
    vals = [s for s in samples if lo <= s[0] < hi and any(s[1].startswith(p) for p in prefixes)]
    return sum(1 for s in vals if s[2]) / len(vals) if vals else 0.0

def feats(samples, lo, hi):
    return {
        'alloc': hot(samples, ('malloc', 'free', 'int_malloc', 'int_free'), lo, hi),
        'bin':   hot(samples, ('bin',), lo, hi),
        'heap':  hot(samples, ('chunk',), lo, hi),
        'target':hot(samples, ('target',), lo, hi),
        'cold':  hot(samples, ('coldbuf', 'cold_'), lo, hi),
    }

runs = collections.defaultdict(list)
for label in CASES:
    for path in sorted(DATA.glob(f'timeseries3_{label}_[0-9]*.csv')):
        samples = load(path)
        pre_lo, pre_hi, post_lo, post_hi = PHASE[label]
        pre = feats(samples, pre_lo, pre_hi)
        post = feats(samples, post_lo, post_hi)
        peak = {k: 0.0 for k in ('alloc', 'bin', 'heap', 'target')}
        t = post_lo
        while t + W <= post_hi:
            f = feats(samples, t, t + W)
            for k in peak:
                peak[k] = max(peak[k], f[k])
            t += 0.25
        runs[label].append({'pre': pre, 'post': post, 'peak': peak, 'samples': samples})
print({k: len(v) for k, v in runs.items()})

summary = {}
for label in CASES:
    rs = runs[label]
    def mean(d, k): return statistics.mean(r[d][k] for r in rs)
    def sd(d, k):   return statistics.pstdev(r[d][k] for r in rs) if len(rs) > 1 else 0.0
    summary[label] = {
        'n': len(rs),
        'pre': {k: mean('pre', k) for k in ('alloc', 'bin', 'heap', 'target', 'cold')},
        'post': {k: mean('post', k) for k in ('alloc', 'bin', 'heap', 'target', 'cold')},
        'post_sd': {k: sd('post', k) for k in ('alloc', 'bin', 'heap', 'target', 'cold')},
        'peak': {k: mean('peak', k) for k in ('alloc', 'bin', 'heap', 'target')},
    }
    s = summary[label]
    print(f"{label:10s} n={s['n']} pre=" +
          ' '.join(f'{k}:{100*s["pre"][k]:.0f}' for k in ('alloc','bin','heap','target')) +
          ' post=' + ' '.join(f'{k}:{100*s["post"][k]:.0f}' for k in ('alloc','bin','heap','target','cold')) +
          ' peak=' + ' '.join(f'{k}:{100*s["peak"][k]:.0f}' for k in ('alloc','bin','heap','target')))

# ------------------------- figure -------------------------
colors = {'idle': '#9e9e9e', 'benign': '#1e88e5', 'benign_fb': '#00897b',
          'stack01': '#fb8c00', 'stack02': '#f4511e', 'overflow1': '#ffb300',
          'tcache': '#e53935', 'fastbin': '#6d4c41',
          'unlink': '#8e24aa', 'spirit': '#3949ab', 'largebin': '#00838f'}
names = {'idle': 'idle', 'benign': 'benign', 'benign_fb': 'calloc\\nctrl',
         'stack01': 'stack\\n01', 'stack02': 'stack\\n02', 'overflow1': 'overflow\\nme',
         'tcache': 'tcache', 'fastbin': 'fastbin',
         'unlink': 'unlink', 'spirit': 'spirit', 'largebin': 'largebin'}

fig = plt.figure(figsize=(13.2, 7.8))
gs = fig.add_gridspec(2, 2, hspace=0.45, wspace=0.28)

# (a) post mean grouped bars
ax = fig.add_subplot(gs[0, 0])
x = np.arange(len(CASES)); bw = 0.2
for i, (k, lab) in enumerate([('alloc', 'allocator code'), ('bin', 'binary/attack code'),
                              ('heap', 'heap data'), ('target', 'out-of-heap target')]):
    vals = [100 * summary[c]['post'][k] for c in CASES]
    ax.bar(x + (i - 1.5) * bw, vals, bw, label=lab)
ax.set_xticks(x); ax.set_xticklabels([names[c] for c in CASES], fontproperties=FP, fontsize=7, rotation=30, ha='right')
ax.set_ylabel('post-phase hot ratio (%)', fontproperties=FP, fontsize=9)
ax.set_title('(a) 攻击后稳态热点', fontproperties=FP, fontsize=10)
ax.grid(True, axis='y', alpha=0.25); ax.legend(prop=FP, fontsize=7, ncol=2)

# (b) peak grouped bars
ax = fig.add_subplot(gs[0, 1])
for i, (k, lab) in enumerate([('alloc', 'allocator code'), ('bin', 'binary/attack code'),
                              ('heap', 'heap data'), ('target', 'out-of-heap target')]):
    vals = [100 * summary[c]['peak'][k] for c in CASES]
    ax.bar(x + (i - 1.5) * bw, vals, bw, label=lab)
ax.set_xticks(x); ax.set_xticklabels([names[c] for c in CASES], fontproperties=FP, fontsize=7, rotation=30, ha='right')
ax.set_ylabel('peak 0.5 s hot ratio (%)', fontproperties=FP, fontsize=9)
ax.set_title('(b) 峰值热点（0.5 s 窗口）', fontproperties=FP, fontsize=10)
ax.grid(True, axis='y', alpha=0.25); ax.legend(prop=FP, fontsize=7, ncol=2)

# (c) timeline: binary code
ax = fig.add_subplot(gs[1, 0])
for label in ['stack01', 'stack02', 'tcache', 'fastbin']:
    rs = runs[label]
    maxlen = max(len(r['samples']) for r in rs)
    # aggregate by 0.25 s
    grid = {}
    for r in rs:
        for t, l, h in r['samples']:
            if l.startswith('bin'):
                b = round(t * 4) / 4
                grid.setdefault(b, []).append(1 if h else 0)
    xs = sorted(grid)
    ax.plot(xs, [100 * statistics.mean(grid[b]) for b in xs], color=colors[label],
            label=names[label].replace('\\n', ' '), lw=1.4)
ax.axvline(2.8, color='gray', ls=':', lw=0.8)
ax.set_xlim(1.5, 6.0); ax.set_xlabel('time (s)', fontsize=9)
ax.set_ylabel('binary code hot (%)', fontproperties=FP, fontsize=9)
ax.set_title('(c) 二进制/攻击代码页时间序列', fontproperties=FP, fontsize=10)
ax.grid(True, alpha=0.25); ax.legend(prop=FP, fontsize=7)

# (d) timeline: heap + target
ax = fig.add_subplot(gs[1, 1])
for label in ['tcache', 'fastbin', 'unlink', 'spirit', 'largebin']:
    grid = {}
    for r in runs[label]:
        for t, l, h in r['samples']:
            if l.startswith('target'):
                b = round(t * 4) / 4
                grid.setdefault(b, []).append(1 if h else 0)
    if not grid:
        continue
    xs = sorted(grid)
    ax.plot(xs, [100 * statistics.mean(grid[b]) for b in xs], color=colors[label],
            label=names[label].replace('\\n', ' '), lw=1.4)
ax.axvline(2.8, color='gray', ls=':', lw=0.8)
ax.set_xlim(1.5, 6.0); ax.set_xlabel('time (s)', fontsize=9)
ax.set_ylabel('out-of-heap target hot (%)', fontproperties=FP, fontsize=9)
ax.set_title('(d) 堆外目标页时间序列', fontproperties=FP, fontsize=10)
ax.grid(True, alpha=0.25); ax.legend(prop=FP, fontsize=7)

fig.suptitle('三类攻击算法的 PCIe-DMA LLC 热点特征', fontproperties=FP, fontsize=13)
fig.savefig(FIGS / 'attack_hotspots_zh.png', dpi=300, bbox_inches='tight')
fig.savefig(FIGS / 'attack_hotspots_zh.pdf', bbox_inches='tight')
print('wrote', FIGS / 'attack_hotspots_zh.png')

# ------------------------- markdown -------------------------
def pct(x): return f'{100*x:.1f}%'
lines = ['# 三类攻击算法的热点特征（PCIe-DMA）\n']
lines.append('## 测试对象\n')
lines.append('| 类别 | 用例 | 来源 |')
lines.append('|---|---|---|')
lines.append('| 栈溢出 | `stack01` | `easy-linux-pwn/bin/x86-64/01-local-overflow`，覆盖结构体变量并 `system("/bin/sh")` |')
lines.append('| 栈溢出 | `stack02` | `easy-linux-pwn/bin/x86-64/02-overwrite-ret`，覆盖返回地址 + `ret` 对齐 |')
lines.append('| 栈溢出 | `overflow1` | `overflowme/level_1/overflowme.s`，覆盖返回地址跳 `hidden_print`（加 hold 循环） |')
lines.append('| 堆 | `tcache` | `CTF-All-In-One/4.14_glibc_tcache/tcache_poisoning`（2.31 适配） |')
lines.append('| 堆 | `fastbin` | `CTF-All-In-One/3.1.6_heap_exploit/fastbin_dup`（2.31 适配，先填 tcache） |')
lines.append('| 堆 | `unlink` | `CTF-All-In-One/3.1.6_heap_exploit/unsafe_unlink`（2.31 适配） |')
lines.append('| 堆 | `spirit` | `CTF-All-In-One/3.1.6_heap_exploit/house_of_spirit`（2.31 适配） |')
lines.append('| 堆 | `largebin` | `CTF-All-In-One/3.1.6_heap_exploit/large_bin_attack`（2.31 适配） |')
lines.append('| 对照 | `idle` / `benign` / `benign_fb` | 之前的无攻击、malloc/free、正常 calloc/free |')
lines.append('')
lines.append('## 方法\n')
lines.append('- 每轮用冷代码/冷数据行 RTT 中位数做基线，`delta >= 5` 记为 hot；')
lines.append('- 攻击前用 96 MB 顺序写清空 LLC，避免启动页的“陈旧热”；')
lines.append('- `alloc` = malloc/free/_int_malloc/_int_free；`bin` = 被攻击二进制代码页；')
lines.append('  `heap` = heap chunk 页；`target` = 堆外目标页；`cold` = 冷基线与冷数据；')
lines.append('- 栈用例：`easy-linux-pwn` 二进制 + LD_PRELOAD shim（COW libc 代码页 + 冷页）；')
lines.append('- 堆用例：2.31 适配版，触发后进入 3 s 的稀疏 touch “use” 阶段。\n')
lines.append('## 结果（后段均值 / 0.5 s 峰值）\n')
lines.append('| 用例 | alloc | bin | heap | target | cold |')
lines.append('|---|---:|---:|---:|---:|---:|')
for c in CASES:
    s = summary[c]
    lines.append(f"| {c} | {pct(s['post']['alloc'])} / {pct(s['peak']['alloc'])} | "
                 f"{pct(s['post']['bin'])} / {pct(s['peak']['bin'])} | "
                 f"{pct(s['post']['heap'])} / {pct(s['peak']['heap'])} | "
                 f"{pct(s['post']['target'])} / {pct(s['peak']['target'])} | "
                 f"{pct(s['post']['cold'])} |")
lines.append('')
lines.append('（每格为“后段均值 / 峰值”；峰值是攻击后 0.5 s 窗口的最大 hot 比例。）\n')
lines.append('## 结论\n')
lines.append('1. **栈溢出有“代码页热点”，没有堆热点**：三个栈用例的 `bin` 均值 49–64%、峰值 50–73%，'
             '而 `alloc`、`heap`、`target` 都接近 0。')
lines.append('2. **tcache poisoning 特征最完整**：`alloc` 约 97%，`heap` 约 41%，'
             '`target` 约 40%；三者同时出现。')
lines.append('3. **fastbin dup 没有堆外目标信号**：`alloc` 约 84%，`heap` 约 31%，'
             '`target` 为 0；只能靠 allocator/heap 组合做候选。')
lines.append('4. **unsafe unlink / house of spirit / large bin attack 都会出现目标页热点**：'
             '`target` 均值 42–49%、峰值 48–56%，`heap` 也升高到 38–42%；'
             '其中 large bin attack 的 allocator 代码热点很短，稳态主要剩 `heap` + `target`。')
lines.append('5. **冷代码/冷数据在所有用例中接近 0**：说明热点不是全局漂移，'
             '而是目标页自身的 LLC 驻留。')
lines.append('6. **堆用例的 `bin` 是程序自身文本页，等待循环也会使它变热**，不作为攻击判据；'
             '栈用例的 `bin` 在攻击前为 0、攻击后升高，才是栈攻击信号。')
lines.append('')
lines.append('## 数据与图\n')
lines.append('- `data/timeseries3_<case>_<rep>.csv`：原始 RTT')
lines.append('- `figs/attack_hotspots_zh.png` / `.pdf`')
lines.append('  - (a) 后段均值；(b) 0.5 s 峰值；(c) 二进制代码页时间序列；')
lines.append('  - (d) 堆外目标页时间序列。')
(DATA / 'ATTACK_HOTSPOT_RESULTS.md').write_text('\n'.join(lines) + '\n')
print('wrote', DATA / 'ATTACK_HOTSPOT_RESULTS.md')
