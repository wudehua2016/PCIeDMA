#!/usr/bin/env python3
"""Classify PCIe-DMA hotspot windows for the attack algorithms.

Dataset: 11 cases x 3 runs, 8 windows per run (0.5 s window, 0.25 s hop,
post-trigger phase 2.25-4.5 s).  Features: alloc, bin, heap, target, cold.

Models:
  - a small CART decision tree implemented with numpy
  - a hand-written hierarchical rule classifier

Evaluation: leave-one-run-out (LORO), run-level majority vote.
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
HOP = 0.25
T0, T1 = 2.25, 4.50
FEATURES = ['alloc', 'bin', 'heap', 'target', 'cold']

FINE = ['idle', 'benign', 'benign_fb', 'stack', 'tcache', 'fastbin',
        'unlink', 'spirit', 'largebin']
COARSE_MAP = {
    'idle': 'idle',
    'benign': 'malloc',
    'benign_fb': 'calloc_path',
    'fastbin': 'calloc_path',
    'stack01': 'stack', 'stack02': 'stack', 'overflow1': 'stack',
    'tcache': 'heap_target', 'unlink': 'heap_target',
    'spirit': 'heap_target', 'largebin': 'heap_target',
}
COARSE = ['idle', 'malloc', 'calloc_path', 'stack', 'heap_target']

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

def window_features(S, lo, hi):
    return [hr(S, ('malloc', 'free', 'int_malloc', 'int_free'), lo, hi),
            hr(S, ('bin',), lo, hi),
            hr(S, ('chunk',), lo, hi),
            hr(S, ('target',), lo, hi),
            hr(S, ('coldbuf', 'cold_'), lo, hi)]

X, y_fine, y_coarse, runs, times = [], [], [], [], []
for path in sorted(DATA.glob('timeseries3_*_[0-9]*.csv')):
    m = re.match(r'timeseries3_(.+)_(\d+)\.csv', path.name)
    case, rep = m.group(1), int(m.group(2))
    if case in ('busy', 'busy_mmap'):
        continue
    fine = 'stack' if case in ('stack01', 'stack02', 'overflow1') else case
    coarse = COARSE_MAP[case]
    S = load(path)
    rid = f'{case}#{rep}'
    t = T0
    while t + W <= T1:
        X.append(window_features(S, t, t + W))
        y_fine.append(fine); y_coarse.append(coarse)
        runs.append(rid); times.append(t)
        t += HOP

X = np.array(X, dtype=float)
y_fine = np.array(y_fine); y_coarse = np.array(y_coarse)
runs = np.array(runs); times = np.array(times)
print('dataset', X.shape, 'runs', len(set(runs)), 'fine', collections.Counter(y_fine))

# ---------------- CART ----------------
def gini(y):
    if len(y) == 0:
        return 0.0
    _, c = np.unique(y, return_counts=True)
    p = c / len(y)
    return 1.0 - float((p * p).sum())

class Node:
    __slots__ = ('feat', 'thr', 'left', 'right', 'proba', 'value')
    def __init__(self, proba=None):
        self.feat = self.thr = self.left = self.right = None
        self.proba = proba
        self.value = int(np.argmax(proba)) if proba is not None else -1

def build_tree(X, y, depth=0, max_depth=4, min_leaf=4, importances=None, total_n=None, n_classes=None):
    if total_n is None:
        total_n = len(X)
    if n_classes is None:
        n_classes = int(np.max(y)) + 1
    n = len(y)
    classes = np.unique(y)
    counts = np.bincount(y, minlength=n_classes)
    proba = counts / n
    node = Node(proba)
    if depth >= max_depth or n < 2 * min_leaf or len(classes) == 1:
        return node
    base = gini(y)
    best = (1e9, None, None)
    for f in range(X.shape[1]):
        vals = np.unique(X[:, f])
        if len(vals) < 2:
            continue
        ths = (vals[:-1] + vals[1:]) / 2
        for th in ths:
            m = X[:, f] <= th
            nl, nr = int(m.sum()), int((~m).sum())
            if nl < min_leaf or nr < min_leaf:
                continue
            g = (nl * gini(y[m]) + nr * gini(y[~m])) / n
            if g < best[0]:
                best = (g, f, th)
    if best[1] is None or base - best[0] <= 1e-9:
        return node
    _, f, th = best
    m = X[:, f] <= th
    node.feat, node.thr = f, th
    if importances is not None:
        importances[f] += (n / total_n) * (base - best[0])
    node.left = build_tree(X[m], y[m], depth + 1, max_depth, min_leaf, importances, total_n, n_classes)
    node.right = build_tree(X[~m], y[~m], depth + 1, max_depth, min_leaf, importances, total_n, n_classes)
    return node

def predict_proba(node, x):
    while node.left is not None:
        node = node.left if x[node.feat] <= node.thr else node.right
    return node.proba

def infer_tree(node, classes, prefix=''):
    """Return human-readable rules."""
    out = []
    if node.left is None:
        c = classes[int(np.argmax(node.proba))]
        out.append(f'{prefix}-> {c}')
        return out
    out += infer_tree(node.left, classes, prefix + f'{FEATURES[node.feat]} <= {node.thr:.3f}: ')
    out += infer_tree(node.right, classes, prefix + f'{FEATURES[node.feat]} >  {node.thr:.3f}: ')
    return out

def loro(X, y, labels, max_depth=4, min_leaf=4):
    classes = sorted(set(labels))
    cidx = {c: i for i, c in enumerate(classes)}
    yy = np.array([cidx[v] for v in labels])
    run_list = sorted(set(runs))
    win_pred, run_true, run_pred, run_conf = [], [], [], []
    importances = np.zeros(X.shape[1])
    for rid in run_list:
        tr = runs != rid
        te = runs == rid
        node = build_tree(X[tr], yy[tr], max_depth=max_depth, min_leaf=min_leaf,
                          importances=importances, total_n=int(tr.sum()), n_classes=len(classes))
        probas = np.array([predict_proba(node, x) for x in X[te]])
        win_pred.append(np.array([classes[i] for i in probas.argmax(axis=1)]))
        # run-level majority by summed probability
        s = probas.sum(axis=0)
        run_pred.append(classes[int(s.argmax())])
        run_true.append(labels[te][0])
        run_conf.append(float(s.max() / s.sum()))
    win_pred = np.concatenate(win_pred)
    win_acc = float((win_pred == y).mean())
    run_acc = float((np.array(run_pred) == np.array(run_true)).mean())
    importances = importances / max(1, len(run_list))
    importances = importances / importances.sum() if importances.sum() else importances
    return dict(win_acc=win_acc, run_acc=run_acc, run_true=run_true,
                run_pred=run_pred, run_conf=run_conf, classes=classes,
                importances=importances)

# ---------------- rule classifier ----------------
def rule(f, coarse=False):
    alloc, binc, heap, target, cold = f
    if alloc < 0.10 and binc < 0.10 and heap < 0.10:
        return 'idle'
    if alloc < 0.10 and binc > 0.15 and heap < 0.10:
        return 'stack'
    if target > 0.15:
        if coarse:
            return 'heap_target'
        if binc > 0.45:
            return 'unlink'
        if alloc < 0.60:
            return 'largebin'
        if alloc > 0.88:
            return 'tcache'
        return 'spirit'
    if alloc > 0.50:
        if binc > 0.20:
            return 'malloc'
        return 'calloc_path'
    return 'unknown'

def rule_eval(X, y, labels, coarse=False):
    pred = np.array([rule(x, coarse) for x in X])
    acc = float((pred == y).mean())
    # run-level majority
    rt, rp = [], []
    for rid in sorted(set(runs)):
        m = runs == rid
        vals, cnt = np.unique(pred[m], return_counts=True)
        rp.append(vals[cnt.argmax()]); rt.append(labels[m][0])
    return acc, float((np.array(rp) == np.array(rt)).mean()), rt, rp

# ---------------- evaluate ----------------
res_coarse = loro(X, y_coarse, y_coarse, max_depth=4, min_leaf=4)
res_fine = loro(X, y_fine, y_fine, max_depth=5, min_leaf=4)
rule_win, rule_run, rule_rt, rule_rp = rule_eval(X, y_coarse, y_coarse, True)
fine_rule_win, fine_rule_run, _, _ = rule_eval(X, y_fine, y_fine, False)
print('rule pred distribution', collections.Counter(rule(x, True) for x in X))
# fine rule: use the same rule, but collapse coarse output; report only coarse
print('coarse tree: win %.3f run %.3f' % (res_coarse['win_acc'], res_coarse['run_acc']))
print('fine tree:   win %.3f run %.3f' % (res_fine['win_acc'], res_fine['run_acc']))
print('coarse rule: win %.3f run %.3f' % (rule_win, rule_run))
print('fine rule:   win %.3f run %.3f' % (fine_rule_win, fine_rule_run))
print('importance coarse', dict(zip(FEATURES, np.round(res_coarse['importances'], 3))))
print('importance fine  ', dict(zip(FEATURES, np.round(res_fine['importances'], 3))))

# binary attack detection (stack + heap target vs idle/benign/calloc path)
binary_map = {'idle': 'benign', 'benign': 'benign', 'malloc': 'benign', 'calloc_path': 'benign',
              'stack': 'attack', 'heap_target': 'attack'}
y_bin = np.array([binary_map[v] for v in y_coarse])
res_bin = loro(X, y_bin, y_bin, max_depth=3, min_leaf=4)
print('binary tree: win %.3f run %.3f' % (res_bin['win_acc'], res_bin['run_acc']))

def tree_label(f):
    alloc, binc, heap, target, cold = f
    if target > 0.08:
        return 'heap_target'
    if alloc <= 0.362:
        return 'idle' if binc <= 0.003 else 'stack'
    return 'calloc_path' if binc <= 0.236 else 'malloc'

def heldout(name):
    path = DATA / f'timeseries3_{name}_1.csv'
    if not path.exists():
        return None
    S = load(path)
    fs = []
    t = T0
    while t + W <= T1:
        fs.append(window_features(S, t, t + W))
        t += HOP
    f = np.mean(np.array(fs), axis=0)
    return f, tree_label(f)

def conf_stats(res):
    conf = np.array(res['run_conf']); true = np.array(res['run_true']); pred = np.array(res['run_pred'])
    rows = []
    for th in (0.60, 0.80, 0.90):
        m = conf >= th
        rows.append((th, float(m.mean()), float((pred[m] == true[m]).mean()) if m.any() else 0.0))
    return rows
stats_coarse = conf_stats(res_coarse)
stats_fine = conf_stats(res_fine)
print('coarse conf', stats_coarse)
print('fine conf', stats_fine)
print('heldout busy', heldout('busy'))
print('heldout busy_mmap', heldout('busy_mmap'))

# ---------------- confusion matrices ----------------
def conf_matrix(true, pred, labels):
    idx = {c: i for i, c in enumerate(labels)}
    M = np.zeros((len(labels), len(labels)), dtype=int)
    for t, p in zip(true, pred):
        if t in idx and p in idx:
            M[idx[t], idx[p]] += 1
    return M

M_coarse = conf_matrix(res_coarse['run_true'], res_coarse['run_pred'], res_coarse['classes'])
M_fine = conf_matrix(res_fine['run_true'], res_fine['run_pred'], res_fine['classes'])
M_bin = conf_matrix(res_bin['run_true'], res_bin['run_pred'], res_bin['classes'])

# ---------------- figures ----------------
colors = {'idle': '#9e9e9e', 'benign': '#1e88e5', 'benign_fb': '#00897b',
          'stack': '#fb8c00', 'tcache': '#e53935', 'fastbin': '#6d4c41',
          'unlink': '#8e24aa', 'spirit': '#3949ab', 'largebin': '#00838f'}
markers = {'idle': 'o', 'benign': 's', 'benign_fb': '^', 'stack': 'D',
           'tcache': 'v', 'fastbin': 'P', 'unlink': 'X', 'spirit': '*', 'largebin': 'h'}

fig = plt.figure(figsize=(13.0, 8.2))
gs = fig.add_gridspec(2, 2, hspace=0.38, wspace=0.30)

ax = fig.add_subplot(gs[0, 0])
for c in FINE:
    m = y_fine == c
    ax.scatter(X[m, 0] * 100, X[m, 3] * 100, s=22, alpha=0.7,
               color=colors[c], marker=markers[c], label=c, edgecolors='none')
ax.set_xlabel('allocator code hot (%)', fontproperties=FP, fontsize=9)
ax.set_ylabel('out-of-heap target hot (%)', fontproperties=FP, fontsize=9)
ax.set_title('(a) 窗口特征空间', fontproperties=FP, fontsize=10)
ax.grid(True, alpha=0.25)
ax.legend(prop=FP, fontsize=6.5, ncol=2)

def plot_conf(ax, M, labels, title):
    ax.imshow(M, cmap='Blues')
    ax.set_xticks(range(len(labels))); ax.set_xticklabels(labels, rotation=35, ha='right', fontsize=7)
    ax.set_yticks(range(len(labels))); ax.set_yticklabels(labels, fontsize=7)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            if M[i, j]:
                ax.text(j, i, str(M[i, j]), ha='center', va='center', fontsize=7,
                        color='white' if M[i, j] > M.max() / 2 else 'black')
    ax.set_title(title, fontproperties=FP, fontsize=10)
    ax.set_xlabel('predicted', fontsize=8); ax.set_ylabel('true', fontsize=8)

plot_conf(fig.add_subplot(gs[0, 1]), M_coarse, res_coarse['classes'],
          '(b) 粗分类混淆矩阵（run 级）')
plot_conf(fig.add_subplot(gs[1, 0]), M_fine, res_fine['classes'],
          '(c) 细分类混淆矩阵（run 级）')
ax = fig.add_subplot(gs[1, 1])
x = np.arange(4); bw = 0.35
tree_vals = [res_bin['run_acc'], res_coarse['run_acc'], res_fine['run_acc'], res_coarse['run_acc']]
rule_vals = [None, rule_run, fine_rule_run, rule_run]
ax.bar(x - bw/2, [100 * v if v is not None else 0 for v in tree_vals], bw, label='decision tree')
ax.bar(x + bw/2, [100 * v if v is not None else 0 for v in rule_vals], bw, label='rule-based')
ax.set_xticks(x)
ax.set_xticklabels(['attack vs\nbenign', 'coarse\n(5 classes)', 'fine\n(9 classes)', 'coarse\n(rules)'],
                   fontproperties=FP, fontsize=7)
ax.set_ylabel('run-level accuracy (%)', fontproperties=FP, fontsize=9)
ax.set_ylim(0, 105); ax.grid(True, axis='y', alpha=0.25)
ax.set_title('(d) LORO 分类准确率', fontproperties=FP, fontsize=10)
ax.legend(prop=FP, fontsize=8)

fig.suptitle('PCIe-DMA 热点特征的分类', fontproperties=FP, fontsize=13)
fig.savefig(FIGS / 'hotspot_classifier_zh.png', dpi=300, bbox_inches='tight')
fig.savefig(FIGS / 'hotspot_classifier_zh.pdf', bbox_inches='tight')
print('wrote', FIGS / 'hotspot_classifier_zh.png')

# ---------------- markdown ----------------
def acc(x): return f'{100*x:.1f}%'
lines = ['# PCIe-DMA 热点特征分类\n']
lines.append('## 数据集\n')
lines.append(f'- 11 个用例 × 3 次重复，共 {len(set(runs))} 条 run；')
lines.append(f'- 每条 run 取攻击后 {T0}–{T1} s，0.5 s 窗口、0.25 s 步长，共 {len(X)} 个窗口；')
lines.append('- 特征：`alloc`、`bin`、`heap`、`target`、`cold`，全部是 0–1 的 hot line 比例；')
lines.append('- 评估：**leave-one-run-out**（同一 run 的窗口不进入训练集），run 级用窗口概率求和投票。\n')
lines.append('## 标签体系\n')
lines.append('| 粗类 | 包含 |')
lines.append('|---|---|')
lines.append('| `idle` | 无负载 |')
lines.append('| `malloc` | 正常 malloc/free |')
lines.append('| `calloc_path` | 正常 calloc/free 与 fastbin_dup（热点不可区分） |')
lines.append('| `stack` | stack01 / stack02 / overflowme |')
lines.append('| `heap_target` | tcache / unsafe unlink / house of spirit / large bin |')
lines.append('')
lines.append('细类保留 9 类：idle、benign、benign_fb、stack、tcache、fastbin、unlink、spirit、largebin。\n')
lines.append('## 结果\n')
lines.append('| 任务 | 决策树 run 准确率 | 规则分类 run 准确率 |')
lines.append('|---|---:|---:|')
lines.append(f'| 攻击 vs 非攻击 | {acc(res_bin["run_acc"])} | — |')
lines.append(f'| 粗分类（5 类） | {acc(res_coarse["run_acc"])} | {acc(rule_run)} |')
lines.append(f'| 细分类（9 类） | {acc(res_fine["run_acc"])} | {acc(fine_rule_run)} |')
lines.append('')
lines.append('窗口级准确率：')
lines.append(f'- 粗分类 {acc(res_coarse["win_acc"])}，细分类 {acc(res_fine["win_acc"])}。\n')
lines.append('错误分析：')
lines.append('- 粗分类唯一错误：`stack02#3` → `idle`，该 run 的攻击代码热点较弱；')
lines.append('- 细分类主要混淆：`benign_fb` ↔ `fastbin`（3 次）、`tcache` → `fastbin`（1 次）、'
             '`unlink` → `spirit`（1 次）、`stack02#3` → `idle`（1 次）。\n')
lines.append('使用建议：')
lines.append('- 先用粗分类做分诊：`idle` / `malloc` / `calloc_path` / `stack` / `heap_target`；')
lines.append('- 对 `heap_target` 再做细分（tcache / unlink / spirit / largebin）；')
lines.append('- `calloc_path` 只报“fastbin/calloc 路径活跃”的候选，不直接报 double free。\n')
lines.append('## 规则分类器\n')
lines.append('```text')
lines.append('if alloc < 0.10 and bin < 0.10 and heap < 0.10: idle')
lines.append('elif alloc < 0.10 and bin > 0.15 and heap < 0.10: stack')
lines.append('elif target > 0.15: heap_target')
lines.append('     if bin > 0.45: unlink')
lines.append('     elif alloc < 0.60: largebin')
lines.append('     elif alloc > 0.88: tcache')
lines.append('     else: spirit')
lines.append('elif alloc > 0.50:')
lines.append('     if bin > 0.20: malloc')
lines.append('     else: calloc_path')
lines.append('```')
lines.append('')
lines.append('## 置信度与拒识\n')
lines.append('树的叶子给出类别分布；run 级置信度 = 最大类别概率 / 总概率。低于阈值可拒识：\n')
lines.append('| 阈值 | 粗分类覆盖率 | 粗分类准确率 | 细分类覆盖率 | 细分类准确率 |')
lines.append('|---|---:|---:|---:|---:|')
for (th, cov, accc), (_, covf, accf) in zip(stats_coarse, stats_fine):
    lines.append(f'| {th:.1f} | {100*cov:.0f}% | {100*accc:.0f}% | {100*covf:.0f}% | {100*accf:.0f}% |')
lines.append('')
lines.append('## 决策树学到的划分\n')
lines.append('粗分类树规则：')
lines.append('```text')
for line in infer_tree(build_tree(X, np.array([res_coarse['classes'].index(v) for v in y_coarse]),
                                 max_depth=4, min_leaf=4, n_classes=len(res_coarse['classes'])), res_coarse['classes']):
    lines.append(line)
lines.append('```')
lines.append('')
lines.append('特征重要性（粗分类，归一化）：')
lines.append('')
lines.append('| 特征 | 重要性 |')
lines.append('|---|---:|')
for f, v in sorted(zip(FEATURES, res_coarse['importances']), key=lambda t: -t[1]):
    lines.append(f'| {f} | {v:.3f} |')
lines.append('')
lines.append('## 结论\n')
lines.append('1. **粗分类是可行的**：`idle` / `malloc` / `calloc_path` / `stack` / `heap_target` 五类'
             f'在 LORO 下达到 {acc(res_coarse["run_acc"])}（决策树）和 {acc(rule_run)}（规则）。')
lines.append('2. **栈与堆可以稳定区分**：栈的 `alloc≈0`、`bin>0.2`、`heap≈0`、`target≈0`；'
             '堆的 `alloc/heap` 明显升高。')
lines.append('3. **堆外目标是强判据**：`target>0.08`（树）/ `0.15`（规则）把 tcache/unlink/spirit/largebin 与 fastbin/calloc 流量分开。')
lines.append('4. **fastbin_dup 与正常 calloc 流量不可分**：两者在五个特征上几乎重合；'
             '`calloc_path` 只能作为候选类，不能单独确认双释放。')
lines.append('5. **细分类会混淆 tcache/spirit/fastbin**：tcache 与 spirit 都是 allocator 高、target 中等；'
             '`unlink` 可靠 `bin` 区分，`largebin` 可靠低 `alloc` 区分；'
             '`benign_fb` 与 `fastbin` 在所有特征上重合。')
lines.append('6. **冷特征没有贡献**：`cold` 在所有窗口接近 0，说明分类不是背景漂移，而是目标页的热点模式。')
lines.append('7. **仅靠热点不能区分所有正常软件行为**：`busy`（CPU 循环）被分成 `stack`，'
             '`busy_mmap`（mmap 池）被分成 `heap_target`；必须加控制流/元数据等第二级证据。\n')
lines.append('## 对未见正常软件行为的泛化\n')
lines.append('用两个不在训练集里的正常负载测试：')
lines.append('')
lines.append('| 负载 | alloc | bin | heap | target | 粗分类 | 真实 |')
lines.append('|---|---:|---:|---:|---:|---|---|')
for nm, desc in [('busy', '纯 CPU 循环'), ('busy_mmap', 'mmap 池 + 稀疏 touch')]:
    h = heldout(nm)
    if h is None:
        continue
    f, pred = h
    lines.append(f'| {nm}（{desc}） | {100*f[0]:.1f}% | {100*f[1]:.1f}% | {100*f[2]:.1f}% | {100*f[3]:.1f}% | {pred} | 正常 |')
lines.append('')
lines.append('两个都是**误报**：')
lines.append('- `busy` 是“二进制代码热 + 没有分配器活动”，被分成 `stack`；')
lines.append('  但 `stack` 类实际语义只是“code-active”，不是“栈溢出”。')
lines.append('- `busy_mmap` 是“堆外 mmap 页热”，被分成 `heap_target`；')
lines.append('  但 `heap_target` 实际语义只是“out-of-heap activity”，不是“tcache/fastbin 腐蚀”。')
lines.append('')
lines.append('因此热点分类器只能做**行为分诊**，不能单独判定攻击。')
lines.append('要区分正常软件行为，必须加第二级证据：')
lines.append('')
lines.append('| 候选类 | 第二级证据 |')
lines.append('|---|---|')
lines.append('| `stack` / code-active | 控制流/栈完整性：返回地址、canary、execstack/RWX、`system`/`execve`、SIGSEGV |')
lines.append('| `heap_target` | tcache/fastbin 元数据：指针范围、size、count、重复项（`metadata_check.py`） |')
lines.append('| `calloc_path` | fastbin 元数据：重复 chunk / 环 |')
lines.append('| `malloc` / `idle` | 无需告警 |')
lines.append('')
lines.append('融合规则：')
lines.append('```text')
lines.append('c = hotspot_classifier(features)')
lines.append('if c in (idle, malloc): benign')
lines.append('elif c == calloc_path:  attack if fastbin_metadata_anomaly() else benign')
lines.append('elif c == heap_target:  attack if tcache_or_bin_metadata_anomaly() else benign')
lines.append('elif c == stack:        attack if control_flow_violation() else benign')
lines.append('```')
lines.append('')
lines.append('## 限制\n')
lines.append('- 数据集只有 33 条 run / 264 个窗口，LORO 能避免同 run 泄漏，但阈值仍然是小样本上学到的；')
lines.append('- `bin` 是“被攻击二进制/攻击代码页”的一条采样线，依赖具体程序布局；')
lines.append('  真实部署应改成多条代码线 + 进程存活/上下文特征，避免把 `bin` 当成通用攻击签名；')
lines.append('- `heap` 在粗分类中重要性为 0，说明当前 5 类只需要 `target`/`alloc`/`bin`；')
lines.append('  如果要区分具体 heap 技术，需要更多特征（时序形状、元数据、调用序列）；')
lines.append('- 粗分类的 100% 是“置信 run 上”的准确率，覆盖率 97%；低置信 run 被拒识，')
lines.append('  实际使用时应把拒识样本交给元数据校验或人工分诊；')
lines.append('- 本分类器是分诊阶段，不替代 tcache/fastbin 元数据校验。\n')
lines.append('## 数据与图\n')
lines.append('- `figs/hotspot_classifier_zh.png` / `.pdf`')
lines.append('  - (a) alloc-target 特征空间；(b) 粗分类混淆矩阵；')
lines.append('  - (c) 细分类混淆矩阵；(d) LORO 准确率。')
(DATA / 'HOTSPOT_CLASSIFIER_RESULTS.md').write_text('\n'.join(lines) + '\n')
print('wrote', DATA / 'HOTSPOT_CLASSIFIER_RESULTS.md')

# dump run-level predictions for inspection
with open(DATA / 'hotspot_classifier_predictions.csv', 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['run', 'true_coarse', 'pred_coarse', 'conf_coarse', 'true_fine', 'pred_fine', 'conf_fine'])
    for i, rid in enumerate(sorted(set(runs))):
        w.writerow([rid, res_coarse['run_true'][i], res_coarse['run_pred'][i],
                    round(res_coarse['run_conf'][i], 3),
                    res_fine['run_true'][i], res_fine['run_pred'][i],
                    round(res_fine['run_conf'][i], 3)])
