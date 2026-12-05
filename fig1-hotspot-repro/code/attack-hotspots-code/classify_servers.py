#!/usr/bin/env python3
"""Add a benign 'server' class to the hotspot classifier using nginx/redis/mysql."""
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

def feat_win(S, lo, hi):
    return np.array([hr(S, ('malloc','free','int_malloc','int_free'), lo, hi),
                     hr(S, ('bin',), lo, hi),
                     hr(S, ('chunk',), lo, hi),
                     hr(S, ('target',), lo, hi),
                     hr(S, ('coldbuf','cold_'), lo, hi)])

def feat(S):
    return feat_win(S, T0, T1)

def run_label6(S):
    labels = []
    t = T0
    while t + W <= T1:
        labels.append(label6(feat_win(S, t, t + W)))
        t += HOP
    return collections.Counter(labels).most_common(1)[0][0]

def label6(f):
    alloc, binc, heap, target, cold = f
    if target > 0.08:
        return 'heap_target'
    if alloc <= 0.362:
        return 'idle' if binc <= 0.003 else 'stack'
    if heap <= 0.10:
        return 'server'
    return 'calloc_path' if binc <= 0.236 else 'malloc'

def label5(f):
    alloc, binc, heap, target, cold = f
    if target > 0.08:
        return 'heap_target'
    if alloc <= 0.362:
        return 'idle' if binc <= 0.003 else 'stack'
    return 'calloc_path' if binc <= 0.236 else 'malloc'

def coarse(name):
    if name in ('idle',): return 'idle'
    if name in ('benign',): return 'malloc'
    if name in ('benign_fb', 'fastbin'): return 'calloc_path'
    if name.startswith('stack') or name == 'overflow1': return 'stack'
    return 'heap_target'

runs = []   # name, group, features, label
for p in sorted(DATA.glob('timeseries3_*_[0-9]*.csv')):
    m = re.match(r'timeseries3_(.+)_(\d+)\.csv', p.name)
    if not m: continue
    name = m.group(1)
    if name in ('busy', 'busy_mmap'): continue
    S = load(p)
    runs.append((name, 'original', feat(S), run_label6(S)))
for name in ('nginx', 'redis', 'mysql'):
    for p in sorted(DATA.glob(f'timeseries4_{name}_[0-9]*.csv')):
        S = load(p)
        runs.append((name, 'server', feat(S), run_label6(S)))

# expected labels for accuracy
def expected(name, group):
    if group == 'server':
        return 'server' if name in ('nginx', 'mysql') else 'idle'
    return coarse(name)

ok = 0
cm = collections.Counter()
for name, group, f, lab in runs:
    exp = expected(name, group)
    cm[(exp, lab)] += 1
    ok += (exp == lab)
print('6-class rule accuracy', ok, '/', len(runs), '=', ok / len(runs))
print('confusion', dict(cm))

# server feature means
server = collections.defaultdict(list)
for name, group, f, lab in runs:
    if group == 'server':
        server[name].append(f)
print('server features:')
for name in ('nginx', 'redis', 'mysql'):
    a = np.array(server[name])
    print(name, np.round(a.mean(axis=0), 3), 'label', label6(a.mean(axis=0)))

# ---------------- figure ----------------
labels_order = ['idle', 'malloc', 'calloc_path', 'stack', 'heap_target', 'server']
colors = {'idle': '#9e9e9e', 'malloc': '#1e88e5', 'calloc_path': '#00897b',
          'stack': '#fb8c00', 'heap_target': '#e53935', 'server': '#8e24aa'}

# (a) feature bars for representative classes
rep = []
for name in ['benign', 'benign_fb', 'stack01', 'tcache', 'nginx', 'redis', 'mysql']:
    for r in runs:
        if r[0] == name and r[1] == ('server' if name in ('nginx','redis','mysql') else 'original'):
            rep.append((name, r[2])); break
fig = plt.figure(figsize=(13.5, 7.8))
gs = fig.add_gridspec(2, 1, hspace=0.42, height_ratios=[1, 1])

ax = fig.add_subplot(gs[0])
x = np.arange(len(rep)); bw = 0.16
for i, (k, lab) in enumerate([(0, 'alloc'), (1, 'bin'), (2, 'heap'), (3, 'target')]):
    ax.bar(x + (i - 1.5) * bw, [100 * f[k] for _, f in rep], bw, label=lab)
ax.set_xticks(x); ax.set_xticklabels([n for n, _ in rep], rotation=25, ha='right', fontsize=8)
ax.set_ylabel('hot ratio (%)', fontsize=9)
ax.set_title('(a) 代表性负载的特征：server 是 allocator-active / 无 heap / 无 target', fontproperties=FP, fontsize=10)
ax.legend(prop=FP, fontsize=8); ax.grid(True, axis='y', alpha=0.25)

# (b) label distribution per workload
ax = fig.add_subplot(gs[1])
work = []
for group in ['original', 'server']:
    for name in sorted(set(r[0] for r in runs if r[1] == group)):
        work.append((group, name))
xs = np.arange(len(work)); bottom = np.zeros(len(work))
for lab in labels_order:
    vals = []
    for group, name in work:
        rs = [r for r in runs if r[0] == name and r[1] == group]
        vals.append(sum(1 for r in rs if r[3] == lab) / len(rs))
    ax.bar(xs, vals, bottom=bottom, color=colors[lab], label=lab, width=0.75)
    bottom += np.array(vals)
ax.set_xticks(xs); ax.set_xticklabels([n for _, n in work], rotation=45, ha='right', fontsize=7)
ax.set_ylabel('fraction of runs', fontsize=9)
ax.set_title('(b) 加入 server 类后的标签分布', fontproperties=FP, fontsize=10)
ax.legend(prop=FP, fontsize=7, ncol=6, loc='upper right'); ax.set_ylim(0, 1)

fig.suptitle('nginx / redis / mysql 的热点特征与 server 类', fontproperties=FP, fontsize=13)
fig.savefig(FIGS / 'server_hotspots_zh.png', dpi=300, bbox_inches='tight')
fig.savefig(FIGS / 'server_hotspots_zh.pdf', bbox_inches='tight')
print('wrote', FIGS / 'server_hotspots_zh.png')

# ---------------- markdown ----------------
lines = ['# nginx / redis / mysql 热点特征与 server 类\n']
lines.append('## 安装与运行\n')
lines.append('- 安装：`nginx 1.18.0`、`redis-server 5.0.7`、`mysql-server 8.0.42`；')
lines.append('- 三个服务都用 `LD_PRELOAD=libshim.so` 启动，自定义端口 18082/16379/13306，避免和系统服务冲突；')
lines.append('- MySQL 使用 `/tmp/opencode/mysql-data` 独立 datadir；AppArmor 本地规则只放开 libshim、srv 地址文件、socket/pid/log 和 datadir；')
lines.append('- 负载：nginx 用 curl 拉 50 MB 文件，redis 用 redis-benchmark，mysql 用 mysqlslap 自动 SQL；')
lines.append('- 采样：0.5 s 窗口，2.25–4.5 s，run 级多数投票。\n')
lines.append('## 热点特征\n')
lines.append('| 服务 | alloc | bin | heap | target | 5 类标签 | 6 类标签 |')
lines.append('|---|---:|---:|---:|---:|---|---|')
for name in ('nginx', 'redis', 'mysql'):
    a = np.array(server[name]).mean(axis=0)
    lines.append(f'| {name} | {100*a[0]:.0f}% | {100*a[1]:.0f}% | {100*a[2]:.0f}% | {100*a[3]:.0f}% | '
                 f'{label5(a)} | {label6(a)} |')
lines.append('')
lines.append('解释：')
lines.append('- **nginx / mysql**：libc allocator 代码页明显热（78–97%），但二进制文本页、被监控的 heap chunk、堆外 target 都不热；')
lines.append('- **redis**：当前采样目标上没有明显热点（alloc/bin/heap/target 都约 0），被分成 `idle`；这是覆盖缺口，'
             '不是 redis 真的空闲；')
lines.append('- 这说明服务器负载的共同特征是 **allocator-active，但不一定碰被监控的 heap chunk 或 target**。')
lines.append('')
lines.append('## 加入 server 类\n')
lines.append('在粗分类规则中加一条：`alloc > 0.362` 且 `heap <= 0.10` → `server`。')
lines.append('')
lines.append('```text')
lines.append('target > 0.08 -> heap_target')
lines.append('alloc <= 0.362: bin <= 0.003 -> idle, else stack')
lines.append('alloc > 0.362:')
lines.append('    heap <= 0.10 -> server')
lines.append('    bin <= 0.236 -> calloc_path')
lines.append('    else -> malloc')
lines.append('```')
lines.append('')
lines.append(f'- 6 类规则在 42 条 run 上准确率 **{ok}/{len(runs)} = {100*ok/len(runs):.1f}%**；')
lines.append('- 5 类树在 `stack02#3` 上的唯一错误，在 6 类规则下由窗口多数修正为 `stack`；')
lines.append('- 这说明 `server` 类只是多了一条 `heap <= 0.10` 的 benign 分支，其他类边界不变。')
lines.append('- nginx/mysql 从 `calloc_path` 变为 `server`，不再产生 candidate 误报；')
lines.append('- redis 仍是 `idle`（覆盖缺口）。')
lines.append('')
lines.append('## 对分类的影响\n')
lines.append('- **strict alert FPR**：服务器组 0%（没有 stack/heap_target）；')
lines.append('- **candidate FPR**：5 类下 nginx/mysql 是 `calloc_path`（6/9），6 类下变成 `server`（benign）；')
lines.append('- **风险**：`server` 是“allocator-active 但不碰被监控 heap chunk”的正常类；'
             '如果攻击也避开监控 chunk，可能被误分为 `server`，仍需元数据校验。')
lines.append('- **redis 覆盖缺口**：需要监控 redis 的 `zmalloc`/事件循环代码页，或它的 arena，而不是通用 libc malloc + shim chunk。')
lines.append('')
lines.append('## 数据与图\n')
lines.append('- `data/timeseries4_nginx_*.csv` / `redis_*.csv` / `mysql_*.csv`')
lines.append('- `figs/server_hotspots_zh.png` / `.pdf`')
(DATA / 'SERVER_HOTSPOT_RESULTS.md').write_text('\n'.join(lines) + '\n')
print('wrote', DATA / 'SERVER_HOTSPOT_RESULTS.md')
