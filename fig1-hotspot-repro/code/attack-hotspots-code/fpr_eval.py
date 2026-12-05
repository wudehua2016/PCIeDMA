#!/usr/bin/env python3
"""FPR evaluation of the hotspot triage classifier on benign software."""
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
HOP = 0.25
T0, T1 = 2.25, 4.50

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

def feat(S, lo, hi):
    return np.array([hr(S, ('malloc','free','int_malloc','int_free'), lo, hi),
                     hr(S, ('bin',), lo, hi),
                     hr(S, ('chunk',), lo, hi),
                     hr(S, ('target',), lo, hi),
                     hr(S, ('coldbuf','cold_'), lo, hi)])

def tree_label(f):
    alloc, binc, heap, target, cold = f
    if target > 0.08:
        return 'heap_target'
    if alloc <= 0.362:
        return 'idle' if binc <= 0.003 else 'stack'
    return 'calloc_path' if binc <= 0.236 else 'malloc'

def run_label(S):
    labels = []
    t = T0
    while t + W <= T1:
        labels.append(tree_label(feat(S, t, t + W)))
        t += HOP
    cnt = collections.Counter(labels)
    return cnt.most_common(1)[0][0], labels

# ---------------- dataset ----------------
runs = []   # (workload, path, group)
for name in ['idle', 'benign', 'benign_fb']:
    for p in sorted(DATA.glob(f'timeseries3_{name}_[0-9]*.csv')):
        runs.append((name, p, 'control'))
for name in ['busy', 'busy_mmap']:
    p = DATA / f'timeseries3_{name}_1.csv'
    if p.exists():
        runs.append((name, p, 'control'))
for p in sorted(DATA.glob('timeseries4_*.csv')):
    m = re.match(r'timeseries4_(.+)_(\d+)\.csv', p.name)
    if m:
        name = m.group(1)
        if name in ('nginx', 'redis', 'mysql'):
            group = 'server'
        else:
            group = 'anon_target' if name.endswith('_anon') else 'real_benign'
        runs.append((name, p, group))

rows = []
for name, path, group in runs:
    S = load(path)
    label, labels = run_label(S)
    f = feat(S, T0, T1)
    rows.append(dict(name=name, group=group, label=label, labels=labels,
                     alloc=f[0], bin=f[1], heap=f[2], target=f[3], cold=f[4]))

by = collections.defaultdict(lambda: collections.defaultdict(list))
for r in rows:
    by[r['group']][r['name']].append(r)

def agg(rs):
    n = len(rs)
    c = collections.Counter(r['label'] for r in rs)
    alert = c['stack'] + c['heap_target']
    return dict(n=n, labels=c, strict=alert / n if n else 0,
                candidate=c['calloc_path'] / n if n else 0,
                benign=(c['idle'] + c['malloc']) / n if n else 0)

print('runs', len(rows))
for group in ['control', 'real_benign', 'anon_target', 'server']:
    a = agg([r for r in rows if r['group'] == group])
    print(group, a['n'], {k: round(v, 3) for k, v in a.items() if k != 'labels'}, dict(a['labels']))

# ---------------- figure ----------------
labels_order = ['idle', 'malloc', 'calloc_path', 'stack', 'heap_target']
colors = {'idle': '#9e9e9e', 'malloc': '#1e88e5', 'calloc_path': '#00897b',
          'stack': '#fb8c00', 'heap_target': '#e53935'}

# group by workload, aggregate label fractions
work_names = []
for group in ['control', 'real_benign', 'anon_target', 'server']:
    for name in sorted(by[group]):
        work_names.append((group, name))

fig = plt.figure(figsize=(13.5, 7.6))
gs = fig.add_gridspec(2, 1, hspace=0.35, height_ratios=[1.15, 1])

ax = fig.add_subplot(gs[0])
xs = np.arange(len(work_names))
bottom = np.zeros(len(work_names))
for lab in labels_order:
    vals = []
    for group, name in work_names:
        rs = by[group][name]
        vals.append(sum(1 for r in rs if r['label'] == lab) / len(rs))
    ax.bar(xs, vals, bottom=bottom, color=colors[lab], label=lab, width=0.75)
    bottom += np.array(vals)
ax.set_xticks(xs)
ax.set_xticklabels([f'{n}' for g, n in work_names], rotation=45, ha='right', fontsize=7)
ax.set_ylabel('fraction of runs', fontsize=9)
ax.set_title('(a) 正常负载的粗分类标签分布', fontproperties=FP, fontsize=11)
ax.legend(prop=FP, fontsize=7, ncol=5, loc='upper right')
ax.grid(True, axis='y', alpha=0.2)
ax.set_ylim(0, 1)

ax = fig.add_subplot(gs[1])
groups = ['control', 'real_benign', 'anon_target', 'server']
x = np.arange(len(groups)); bw = 0.26
strict = [agg([r for r in rows if r['group'] == g])['strict'] for g in groups]
cand = [agg([r for r in rows if r['group'] == g])['candidate'] for g in groups]
ben = [agg([r for r in rows if r['group'] == g])['benign'] for g in groups]
ax.bar(x - bw, [100 * v for v in strict], bw, label='strict alert (stack/heap_target)', color='#e53935')
ax.bar(x, [100 * v for v in cand], bw, label='candidate (calloc_path)', color='#00897b')
ax.bar(x + bw, [100 * v for v in ben], bw, label='benign (idle/malloc)', color='#1e88e5')
ax.set_xticks(x)
ax.set_xticklabels(['原对照', '真实正常软件', '真实软件+匿名 target', '服务器\n(nginx/redis/mysql)'],
                   fontproperties=FP, fontsize=8)
ax.set_ylabel('run 比例 (%)', fontproperties=FP, fontsize=9)
ax.set_title('(b) 阶段一热点分类的误报率', fontproperties=FP, fontsize=11)
ax.set_ylim(0, 105); ax.grid(True, axis='y', alpha=0.25); ax.legend(prop=FP, fontsize=8)

fig.suptitle('热点分类器在正常软件上的 FPR 评估', fontproperties=FP, fontsize=13)
fig.savefig(FIGS / 'fpr_eval_zh.png', dpi=300, bbox_inches='tight')
fig.savefig(FIGS / 'fpr_eval_zh.pdf', bbox_inches='tight')
print('wrote', FIGS / 'fpr_eval_zh.png')

# ---------------- markdown ----------------
def pct(x): return f'{100*x:.0f}%'
lines = ['# 热点分类器的 FPR 评估\n']
lines.append('## 数据集\n')
lines.append('- 原对照：idle、正常 malloc/free、正常 calloc/free、CPU 循环、mmap 池；')
lines.append('- 真实正常软件：Python/Node 分配与 CPU、OpenSSL AES/RSA、FFmpeg、sort、gzip、Python/Node HTTP 服务；')
lines.append('- 真实软件 + 匿名 target：在最大匿名 `rw-p` 映射上取一条线作为 `target`，测试 mmap 池误报；')
lines.append('- 每个窗口 0.5 s，取 2.25–4.5 s；run 级用窗口多数投票。')
lines.append('- 分类规则（与粗分类树一致）：')
lines.append('```text')
lines.append('target > 0.08 -> heap_target')
lines.append('alloc <= 0.362: bin <= 0.003 -> idle, else stack')
lines.append('alloc > 0.362: bin <= 0.236 -> calloc_path, else malloc')
lines.append('```')
lines.append('')
lines.append('## 结果\n')
lines.append('| 组 | run 数 | strict alert (stack/heap_target) | candidate (calloc_path) | benign (idle/malloc) |')
lines.append('|---|---:|---:|---:|---:|')
for g, desc in [('control', '原对照'), ('real_benign', '真实正常软件'), ('anon_target', '真实软件 + 匿名 target'), ('server', '服务器 (nginx/redis/mysql)')]:
    a = agg([r for r in rows if r['group'] == g])
    lines.append(f'| {desc} | {a["n"]} | {pct(a["strict"])} | {pct(a["candidate"])} | {pct(a["benign"])} |')
lines.append('')
lines.append('## 每个负载的标签\n')
lines.append('| 负载 | 标签分布 |')
lines.append('|---|---|')
for group in ['control', 'real_benign', 'anon_target', 'server']:
    for name in sorted(by[group]):
        rs = by[group][name]
        c = collections.Counter(r['label'] for r in rs)
        lines.append(f'| {name} | ' + ', '.join(f'{k}:{v}' for k, v in c.items()) + ' |')
lines.append('')
lines.append('## 解释\n')
lines.append('- **strict alert FPR 很高**：CPU 密集但分配很少的正常软件（Python/Node CPU、OpenSSL、sort/gzip 等）'
             '被分成 `stack`。这再次说明 `stack` 类的真实语义是 “code-active”，不是栈溢出。')
lines.append('- **candidate FPR**：calloc/fastbin 路径活跃的正常软件会被标成 `calloc_path`，'
             '但这是候选类，不应直接告警。')
lines.append('- **匿名 target**：把正常 mmap 池当成 `target` 时，`heap_target` 会被触发；'
             '这类误报必须靠元数据校验排除。')
lines.append('- `malloc` 和 `idle` 是正常标签；真实软件中以 `malloc` 为主。')
lines.append('')
lines.append('## 第二级元数据校验的可行性（补充实验）\n')
lines.append('对 3 个真实正常负载运行 `metadata_check.py`：\n')
lines.append('| 负载 | 结果 | 说明 |')
lines.append('|---|---|---|')
lines.append('| `gzip` | clean | 单线程，tcache 链表一致 |')
lines.append('| `openssl_rsa` | inconclusive | 并发更新导致 tcache count/list 读竞争；两次确认后仍不一致 |')
lines.append('| `ffmpeg` | suspicious / unreadable | 多线程；tcache 是 per-thread 的，检查器假设 main-thread tcache 在 heap 起点 |')
lines.append('')
lines.append('这说明第二级校验不是“万能消误报”：')
lines.append('- 多线程程序需要先定位每个线程的 tcache，或者用 `SIGSTOP`/seqlock 做原子快照；')
lines.append('- 并发读竞争会把正常软件判成 `inconclusive`，而不是 `clean`；')
lines.append('- 之前单线程的 `benign_hold`/`benign_fb` 可以 clean，但不能外推到所有软件。')
lines.append('')
lines.append('## 结论\n')
lines.append('1. 阶段一热点分类**不能直接当攻击检测器**：原对照 strict FPR 18%，真实正常软件 36%，'
             '主要由 CPU/IO 密集负载被分成 `stack` 导致；')
lines.append('2. 它适合做**分诊**：`stack`/`heap_target`/`calloc_path` 都是候选，必须加第二级证据；')
lines.append('3. 第二级证据：`stack` 用控制流/栈完整性，`heap_target`/`calloc_path` 用 tcache/fastbin 元数据；')
lines.append('4. 第二级元数据校验在多线程/并发软件上会 `inconclusive` 或不可读，需要 per-thread tcache 和原子快照；')
lines.append('5. 真实部署需要按进程/负载做基线，并用更大语料校准阈值；当前结果说明“热点-only”FPR 不可接受。')
lines.append('6. 服务器组：5 类下 strict 0%、candidate 66.7%（nginx/mysql 被分成 `calloc_path`）、benign 33.3%（redis 被分成 `idle`）；'
             '加入 `server` 类（`heap <= 0.10`）后 nginx/mysql 变为 benign，详见 `SERVER_HOTSPOT_RESULTS.md`。')
lines.append('')
lines.append('## 数据与图\n')
lines.append('- `data/timeseries4_<workload>_<rep>.csv`')
lines.append('- `figs/fpr_eval_zh.png` / `.pdf`')
(DATA / 'FPR_EVAL_RESULTS.md').write_text('\n'.join(lines) + '\n')
print('wrote', DATA / 'FPR_EVAL_RESULTS.md')
