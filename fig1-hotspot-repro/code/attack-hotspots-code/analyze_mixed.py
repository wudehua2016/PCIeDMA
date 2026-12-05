#!/usr/bin/env python3
"""Compare attack hotspot features with clean vs multi-application background."""
import csv, collections, statistics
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
HOP = 0.25
T0, T1 = 2.25, 4.50

CASES = ['idle', 'benign', 'tcache', 'fastbin', 'unlink', 'spirit', 'largebin',
         'stack01', 'stack02', 'overflow1']

def load(path):
    rows = list(csv.DictReader(open(path)))
    br = collections.defaultdict(list); rt = {}
    for r in rows:
        rnd = int(r['round']); rt[rnd] = float(r['time'])
        br[rnd].append((r['label'], r['class'], int(r['rtt'])))
    S = []
    for rnd, s in br.items():
        base = statistics.median([x[2] for x in s if x[1].startswith('cold')])
        for label, cls, rtt in s:
            S.append((rt[rnd], label, (base - rtt) >= DELTA))
    return S

def hr(S, prefixes, lo, hi):
    v = [s for s in S if lo <= s[0] < hi and any(s[1].startswith(p) for p in prefixes)]
    return sum(1 for x in v if x[2]) / len(v) if v else 0.0

def feat(S, lo=T0, hi=T1):
    return np.array([hr(S, ('malloc','free','int_malloc','int_free'), lo, hi),
                     hr(S, ('bin',), lo, hi),
                     hr(S, ('chunk',), lo, hi),
                     hr(S, ('target',), lo, hi),
                     hr(S, ('coldbuf','cold_'), lo, hi)])

def label(f):
    alloc, binc, heap, target, cold = f
    if target > 0.08:
        return 'heap_target'
    if alloc <= 0.362:
        return 'idle' if binc <= 0.003 else 'stack'
    return 'calloc_path' if binc <= 0.236 else 'malloc'

def collect(prefix, case):
    paths = sorted(DATA.glob(f'{prefix}_{case}_[0-9]*.csv'))
    if not paths:
        return None
    fs = [feat(load(p)) for p in paths]
    return np.array(fs)   # runs x 5

data = {}
for case in CASES:
    clean = collect('timeseries3', case)
    mixed = collect('timeseries5', case)
    if clean is not None and mixed is not None:
        data[case] = dict(clean=clean, mixed=mixed)

print('cases', list(data))
for case, d in data.items():
    cm = d['clean'].mean(axis=0); mm = d['mixed'].mean(axis=0)
    print(f'{case:9s} clean {np.round(100*cm[:4]).astype(int)} {label(cm):12s} | '
          f'mixed {np.round(100*mm[:4]).astype(int)} {label(mm):12s}')

# ---------------- figure ----------------
fig = plt.figure(figsize=(13.0, 8.0))
gs = fig.add_gridspec(2, 2, hspace=0.42, wspace=0.28)

# (a) target attacks
ax = fig.add_subplot(gs[0, 0])
cases = ['tcache', 'unlink', 'spirit', 'largebin']
x = np.arange(len(cases)); bw = 0.35
ax.bar(x - bw/2, [100*data[c]['clean'].mean(axis=0)[3] for c in cases], bw, label='clean', color='#1e88e5')
ax.bar(x + bw/2, [100*data[c]['mixed'].mean(axis=0)[3] for c in cases], bw, label='mixed background', color='#e53935')
ax.axhline(8, color='gray', ls=':', lw=0.8)
ax.set_xticks(x); ax.set_xticklabels(cases, rotation=20, ha='right', fontsize=8)
ax.set_ylabel('target hot (%)', fontsize=9)
ax.set_title('(a) 堆外目标页：target-based 攻击', fontproperties=FP, fontsize=10)
ax.grid(True, axis='y', alpha=0.25); ax.legend(prop=FP, fontsize=8)

# (b) code page
ax = fig.add_subplot(gs[0, 1])
cases = ['stack01', 'stack02', 'overflow1', 'benign']
ax.bar(x - bw/2, [100*data[c]['clean'].mean(axis=0)[1] for c in cases], bw, label='clean', color='#1e88e5')
ax.bar(x + bw/2, [100*data[c]['mixed'].mean(axis=0)[1] for c in cases], bw, label='mixed background', color='#e53935')
ax.set_xticks(x); ax.set_xticklabels(cases, rotation=20, ha='right', fontsize=8)
ax.set_ylabel('binary/attack code hot (%)', fontsize=9)
ax.set_title('(b) 代码页：栈攻击与 benign 对照', fontproperties=FP, fontsize=10)
ax.grid(True, axis='y', alpha=0.25); ax.legend(prop=FP, fontsize=8)

# (c) mixed labels stacked per case
ax = fig.add_subplot(gs[1, 0])
labels_order = ['idle', 'malloc', 'calloc_path', 'stack', 'heap_target']
colors = {'idle': '#9e9e9e', 'malloc': '#1e88e5', 'calloc_path': '#00897b',
          'stack': '#fb8c00', 'heap_target': '#e53935'}
xs = np.arange(len(CASES)); bottom = np.zeros(len(CASES))
for lab in labels_order:
    vals = []
    for c in CASES:
        labs = [label(f) for f in data[c]['mixed']]
        vals.append(sum(1 for v in labs if v == lab) / len(labs))
    ax.bar(xs, vals, bottom=bottom, color=colors[lab], label=lab, width=0.75)
    bottom += np.array(vals)
ax.set_xticks(xs); ax.set_xticklabels(CASES, rotation=35, ha='right', fontsize=7)
ax.set_ylabel('fraction of runs', fontsize=9)
ax.set_title('(c) 混合背景下的分类结果', fontproperties=FP, fontsize=10)
ax.legend(prop=FP, fontsize=7, ncol=5, loc='upper right'); ax.set_ylim(0, 1)

# (d) identification summary
ax = fig.add_subplot(gs[1, 1])
target_ok = sum(1 for c in ['tcache','unlink','spirit','largebin'] for f in data[c]['mixed'] if label(f) == 'heap_target')
target_n = sum(len(data[c]['mixed']) for c in ['tcache','unlink','spirit','largebin'])
fast_ok = sum(1 for f in data['fastbin']['mixed'] if label(f) == 'calloc_path')
fast_n = len(data['fastbin']['mixed'])
stack_ok = sum(1 for c in ['stack01','stack02','overflow1'] for f in data[c]['mixed'] if label(f) == 'stack')
stack_n = sum(len(data[c]['mixed']) for c in ['stack01','stack02','overflow1'])
benign_false = sum(1 for f in data['benign']['mixed'] if label(f) == 'calloc_path')
benign_n = len(data['benign']['mixed'])
bars = [('target attacks\nidentified', target_ok, target_n, '#e53935'),
        ('fastbin\ncandidate', fast_ok, fast_n, '#00897b'),
        ('stack attacks\nidentified', stack_ok, stack_n, '#fb8c00'),
        ('benign →\nfalse candidate', benign_false, benign_n, '#1e88e5')]
xx = np.arange(len(bars))
ax.bar(xx, [100*a/n for _,a,n,_ in bars], color=[c for _,_,_,c in bars], width=0.6)
for i, (_, a, n, _) in enumerate(bars):
    ax.text(i, 100*a/n + 2, f'{a}/{n}', ha='center', fontsize=9)
ax.set_xticks(xx); ax.set_xticklabels([b[0] for b in bars], fontproperties=FP, fontsize=7.5)
ax.set_ylabel('run 比例 (%)', fontproperties=FP, fontsize=9)
ax.set_ylim(0, 110); ax.grid(True, axis='y', alpha=0.25)
ax.set_title('(d) 攻击识别/候选统计（混合背景）', fontproperties=FP, fontsize=10)

fig.suptitle('多应用混合背景下的攻击热点识别', fontproperties=FP, fontsize=13)
fig.savefig(FIGS / 'mixed_background_zh.png', dpi=300, bbox_inches='tight')
fig.savefig(FIGS / 'mixed_background_zh.pdf', bbox_inches='tight')
print('wrote', FIGS / 'mixed_background_zh.png')

# ---------------- markdown ----------------
lines = ['# 多应用混合背景下的攻击热点识别\n']
lines.append('## 背景负载\n')
lines.append('在 socket 0 的 1–6 号核上同时运行：')
lines.append('- nginx（18082，curl 拉 50 MB 文件）')
lines.append('- redis（16379，redis-benchmark）')
lines.append('- mysql（13306，mysqlslap 自动 SQL）')
lines.append('- CPU 循环（busy）、Python 分配循环、ffmpeg 转码')
lines.append('')
lines.append('攻击进程固定在 0 号核；每个攻击 2 次重复。\n')
lines.append('## clean vs mixed\n')
lines.append('| 用例 | clean alloc/bin/heap/target | clean 标签 | mixed alloc/bin/heap/target | mixed 标签 |')
lines.append('|---|---:|---|---:|---|')
for c in CASES:
    cm = data[c]['clean'].mean(axis=0); mm = data[c]['mixed'].mean(axis=0)
    lines.append(f'| {c} | ' + '/'.join(f'{100*v:.0f}' for v in cm[:4]) +
                 f' | {label(cm)} | ' + '/'.join(f'{100*v:.0f}' for v in mm[:4]) +
                 f' | {label(mm)} |')
lines.append('')
lines.append('## 关键结果\n')
lines.append(f'1. **target-based 堆攻击仍可识别**：tcache/unlink/spirit/largebin 在混合背景下 '
             f'{target_ok}/{target_n} 仍被判为 `heap_target`；')
lines.append('   target 热比例：tcache 40→14%，unlink 44→65%，spirit 42→30%，largebin 49→50%。')
lines.append('2. **fastbin 仍是候选**：alloc 84→71%，heap 31→24%，target=0，'
             f'{fast_ok}/{fast_n} 判为 `calloc_path`；与正常 calloc 流量不可区分。')
lines.append(f'3. **栈攻击完全丢失**：stack01/02/overflowme 的 `bin` 从 49/55/46% 降到 0，'
             f'{stack_ok}/{stack_n} 被判为 `idle`。')
lines.append('4. **benign 也丢失代码页**：正常 malloc/free 的 `bin` 从 49% 降到 0，'
             '被判为 `calloc_path`（candidate，非 strict alert）。')
lines.append('5. **allocator 代码页也不稳**：unlink/spirit/largebin 的 alloc 从 69/75/45% 降到 ~0；'
             '唯一稳定的是 out-of-heap target。')
lines.append('')
lines.append('## 解释\n')
lines.append('- 背景应用在 1–6 号核持续产生 LLC 压力，**一次性**的代码页热点（栈攻击、分配器入口）很快被驱逐；')
lines.append('- target 页在攻击的 “use” 阶段被稀疏 touch，持续刷新，所以能留在 LLC；')
lines.append('- 栈攻击是一次性控制流劫持，执行完就进入 shell/循环，不再刷新被采样的代码行；'
             '多应用压力下 0.5 s 窗口内看不到热点；')
lines.append('- 因此：**热点监控对 “目标页持续被使用” 的堆攻击更稳，对一次性栈攻击/一次性分配器路径不稳。**')
lines.append('')
lines.append('补充检查：把 stack01 的二进制文本页每隔 0x80 取 8 条线（`data/timeseries5b_stack01_1.csv`），'
             '混合背景下 8 条线的 hot 比例都只有 0.0–0.5%，不是“采样线选错”；'
             '栈攻击的代码页在 LLC 中确实不可见。')
lines.append('')
lines.append('## 改进方向\n')
lines.append('1. 栈攻击：必须加控制流/栈完整性证据（返回地址、canary、execstack/RWX、system/execve、SIGSEGV），'
             '不能依赖代码页热点；')
lines.append('2. 一次性堆攻击：在攻击的 use 阶段保持 target 访问（真实 exploit 通常会写目标），'
             '或提高采样率/缩短窗口；')
lines.append('3. fastbin/calloc：继续用元数据确认；')
lines.append('4. 背景自适应：按背景负载校准阈值，或使用 target/cold 的相对信号而不是绝对 hot 比例。')
lines.append('')
lines.append('## 数据与图\n')
lines.append('- `data/timeseries5_*_*.csv`（混合背景）')
lines.append('- `figs/mixed_background_zh.png` / `.pdf`')
lines.append('  - (a) target 页 clean vs mixed；(b) 代码页 clean vs mixed；')
lines.append('  - (c) 混合背景分类结果；(d) 识别/候选统计。')
(DATA / 'MIXED_BACKGROUND_RESULTS.md').write_text('\n'.join(lines) + '\n')
print('wrote', DATA / 'MIXED_BACKGROUND_RESULTS.md')
