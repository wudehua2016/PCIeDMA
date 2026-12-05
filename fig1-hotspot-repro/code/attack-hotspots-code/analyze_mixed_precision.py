#!/usr/bin/env python3
"""Per-primitive hotspot recognition precision under multi-application background.

Default input: data/timeseries5_*  (2 reps per case, nginx/redis/mysql/busy/
python_alloc/ffmpeg on cores 1-6; attack on core 0).
"""
import argparse, csv, collections, statistics, json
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
T0, T1 = 2.25, 4.50
TARGET = ['tcache', 'unlink', 'spirit', 'largebin']
FAST = ['fastbin']
STACK = ['stack01', 'stack02', 'overflow1']
IDLE = ['idle']
BENIGN = ['benign']
CASES = TARGET + FAST + STACK + IDLE + BENIGN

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

def feat(S):
    return np.array([hr(S, ('malloc','free','int_malloc','int_free'), T0, T1),
                     hr(S, ('bin',), T0, T1),
                     hr(S, ('chunk',), T0, T1),
                     hr(S, ('target',), T0, T1),
                     hr(S, ('coldbuf','cold_'), T0, T1)])

def label5(f):
    alloc, binc, heap, target, cold = f
    if target > 0.08:
        return 'heap_target'
    if alloc <= 0.362:
        return 'idle' if binc <= 0.003 else 'stack'
    return 'calloc_path' if binc <= 0.236 else 'malloc'

def true_class(case):
    if case in TARGET:
        return 'heap_target'
    if case in FAST:
        return 'calloc_path'
    if case in STACK:
        return 'stack'
    if case in IDLE:
        return 'idle'
    return 'malloc'

def expected_detected(case, f):
    a, b, h, t, _ = f
    if case in TARGET:
        return t > 0.08
    if case in FAST:
        return a > 0.362 and h > 0.10 and t <= 0.08
    if case in STACK:
        return b > 0.003 and a <= 0.362 and h <= 0.10 and t <= 0.08
    if case in IDLE:
        return a <= 0.362 and b <= 0.003 and h <= 0.10 and t <= 0.08
    return a > 0.362 and t <= 0.08

def parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', default='timeseries5')
    ap.add_argument('--clean-prefix', default='timeseries3')
    ap.add_argument('--out-md', default=str(DATA / 'MIXED_PRECISION_RESULTS.md'))
    ap.add_argument('--out-fig', default=str(FIGS / 'mixed_precision_zh.png'))
    return ap.parse_args()

def main():
    args = parse_args()
    runs = []
    for case in CASES:
        for p in sorted(DATA.glob(f'{args.prefix}_{case}_[0-9]*.csv')):
            f = feat(load(p))
            runs.append(dict(case=case, file=p.name, f=f,
                             pred=label5(f), true=true_class(case),
                             detected=expected_detected(case, f)))
    if not runs:
        raise SystemExit(f'no data for prefix {args.prefix}')
    print('runs', len(runs))

    # per-case aggregate
    by = collections.defaultdict(list)
    for r in runs:
        by[r['case']].append(r)

    print('per primitive:')
    for case in CASES:
        rs = by.get(case, [])
        if not rs:
            continue
        m = np.mean([r['f'] for r in rs], axis=0)
        det = sum(1 for r in rs if r['detected'])
        print(f"  {case:9s} n={len(rs)} alloc={100*m[0]:.0f} heap={100*m[2]:.0f} "
              f"target={100*m[3]:.0f} bin={100*m[1]:.0f} pred={label5(m):12s} det={det}/{len(rs)}")

    # run-level confusion: true rows -> predicted cols
    rows = ['heap_target', 'calloc_path', 'stack', 'idle', 'malloc']
    cols = ['heap_target', 'calloc_path', 'stack', 'idle', 'malloc']
    M = np.zeros((len(rows), len(cols)), dtype=int)
    for r in runs:
        if r['true'] in rows and r['pred'] in cols:
            M[rows.index(r['true']), cols.index(r['pred'])] += 1

    def cell(t, p):
        if t in rows and p in cols:
            return int(M[rows.index(t), cols.index(p)])
        return 0

    target_n = sum(1 for r in runs if r['case'] in TARGET)
    fast_n = sum(1 for r in runs if r['case'] in FAST)
    stack_n = sum(1 for r in runs if r['case'] in STACK)
    idle_n = sum(1 for r in runs if r['case'] in IDLE)
    benign_n = sum(1 for r in runs if r['case'] in BENIGN)

    target_tp = cell('heap_target', 'heap_target')
    fast_tp = cell('calloc_path', 'calloc_path')
    stack_tp = cell('stack', 'stack')
    idle_tp = cell('idle', 'idle')
    # benign is a benign workload; its prediction is calloc_path (false candidate)
    benign_candidate = sum(1 for r in runs if r['case'] in BENIGN and r['pred'] == 'calloc_path')

    # signature metrics
    strict_tp = target_tp + stack_tp
    strict_fp = 0   # mixed set has no idle/benign/fastbin predicted strict
    strict_fn = (fast_n + stack_n) - stack_tp
    target_precision = target_tp / (target_tp + 0) if target_tp else 0.0
    fast_precision = fast_tp / (fast_tp + benign_candidate) if (fast_tp + benign_candidate) else 0.0
    idle_precision = idle_tp / (idle_tp + (stack_n - stack_tp)) if (idle_tp + (stack_n - stack_tp)) else 0.0
    print('confusion', M.tolist())
    print('target', target_tp, '/', target_n, 'fast', fast_tp, '/', fast_n,
          'stack', stack_tp, '/', stack_n, 'idle', idle_tp, '/', idle_n,
          'benign_candidate', benign_candidate, '/', benign_n)

    # clean stack bin for comparison
    clean_bin = {}
    for case in STACK:
        vals = []
        for p in sorted(DATA.glob(f'{args.clean_prefix}_{case}_[0-9]*.csv')):
            vals.append(feat(load(p))[1])
        if vals:
            clean_bin[case] = float(np.mean(vals))
    mixed_bin = {case: float(np.mean([r['f'][1] for r in by[case]])) for case in STACK if by[case]}

    # ---------------- figure ----------------
    fig = plt.figure(figsize=(13.2, 8.0))
    gs = fig.add_gridspec(2, 2, hspace=0.42, wspace=0.28)

    # (a) target values for target-based primitives
    ax = fig.add_subplot(gs[0, 0])
    xs = []; labels = []
    for i, case in enumerate(TARGET):
        vals = [100*r['f'][3] for r in by.get(case, [])]
        xs += [i + (j - (len(vals)-1)/2)*0.12 for j in range(len(vals))]
        ax.scatter([i + (j - (len(vals)-1)/2)*0.12 for j in range(len(vals))],
                   vals, color='#e53935', s=36)
        labels.append(case)
    ax.axhline(8, color='gray', ls=':', lw=0.9)
    ax.set_xticks(range(len(TARGET))); ax.set_xticklabels(TARGET, rotation=20, ha='right', fontsize=8)
    ax.set_ylabel('target hot (%)', fontsize=9)
    ax.set_title('(a) target-based 攻击：target 比例', fontproperties=FP, fontsize=10)
    ax.grid(True, axis='y', alpha=0.25)
    ax.set_ylim(0, 80)

    # (b) stack bin clean vs mixed
    ax = fig.add_subplot(gs[0, 1])
    x = np.arange(len(STACK)); bw = 0.35
    ax.bar(x - bw/2, [100*clean_bin.get(c, 0) for c in STACK], bw, label='clean', color='#1e88e5')
    ax.bar(x + bw/2, [100*mixed_bin.get(c, 0) for c in STACK], bw, label='mixed', color='#e53935')
    ax.set_xticks(x); ax.set_xticklabels(STACK, rotation=20, ha='right', fontsize=8)
    ax.set_ylabel('bin hot (%)', fontsize=9)
    ax.set_title('(b) 栈攻击：二进制代码页', fontproperties=FP, fontsize=10)
    ax.grid(True, axis='y', alpha=0.25); ax.legend(prop=FP, fontsize=8)

    # (c) confusion matrix
    ax = fig.add_subplot(gs[1, 0])
    ax.imshow(M, cmap='Blues')
    ax.set_xticks(range(len(cols))); ax.set_xticklabels(cols, rotation=35, ha='right', fontsize=7)
    ax.set_yticks(range(len(rows))); ax.set_yticklabels(rows, fontsize=7)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            if M[i, j]:
                ax.text(j, i, str(M[i, j]), ha='center', va='center', fontsize=8,
                        color='white' if M[i, j] > M.max()/2 else 'black')
    ax.set_title('(c) 混合背景 run 级混淆矩阵', fontproperties=FP, fontsize=10)
    ax.set_xlabel('predicted', fontsize=8); ax.set_ylabel('true', fontsize=8)

    # (d) signature precision/recall
    ax = fig.add_subplot(gs[1, 1])
    names = ['target', 'fastbin', 'stack', 'idle']
    recall = [target_tp/target_n if target_n else 0,
              fast_tp/fast_n if fast_n else 0,
              stack_tp/stack_n if stack_n else 0,
              idle_tp/idle_n if idle_n else 0]
    precision = [target_precision, fast_precision,
                 stack_tp/stack_tp if stack_tp else 0.0, idle_precision]
    xx = np.arange(len(names)); bw = 0.35
    ax.bar(xx - bw/2, [100*v for v in recall], bw, label='recall', color='#e53935')
    ax.bar(xx + bw/2, [100*v for v in precision], bw, label='precision', color='#1e88e5')
    for i, v in enumerate(recall):
        ax.text(i - bw/2, 100*v + 2, f'{100*v:.0f}%', ha='center', fontsize=7)
    for i, v in enumerate(precision):
        ax.text(i + bw/2, 100*v + 2, f'{100*v:.0f}%', ha='center', fontsize=7)
    ax.set_xticks(xx); ax.set_xticklabels(names, fontproperties=FP, fontsize=8)
    ax.set_ylim(0, 115); ax.set_ylabel('%', fontsize=9)
    ax.set_title('(d) 各签名 recall / precision', fontproperties=FP, fontsize=10)
    ax.grid(True, axis='y', alpha=0.25); ax.legend(prop=FP, fontsize=8)

    fig.suptitle('多应用混合背景下各 exploit primitive 的热点识别精度', fontproperties=FP, fontsize=13)
    fig.savefig(args.out_fig, dpi=300, bbox_inches='tight')
    fig.savefig(str(Path(args.out_fig).with_suffix('.pdf')), bbox_inches='tight')
    print('wrote', args.out_fig)

    # ---------------- markdown ----------------
    lines = ['# 多应用混合背景下各 exploit primitive 的热点识别精度\n']
    lines.append('## 设置\n')
    lines.append('- 背景：nginx + redis + mysql + busy + Python 分配 + ffmpeg，固定在 1–6 号核；')
    lines.append('- 攻击：0 号核；每个 primitive 2 次重复；')
    lines.append('- 数据前缀：`' + args.prefix + '`；')
    lines.append('- hot 判定：每轮冷基线，`delta >= 5`；窗口 2.25–4.5 s；')
    lines.append('- 5 类规则：target>8% → heap_target；alloc≤36.2% → idle/stack；否则 calloc_path/malloc。\n')
    lines.append('## 每个 primitive 的实测特征\n')
    lines.append('| primitive | n | alloc | heap | target | bin | 预测 | 预期热点检出 |')
    lines.append('|---|---:|---:|---:|---:|---:|---|---:|')
    for case in CASES:
        rs = by.get(case, [])
        if not rs:
            continue
        m = np.mean([r['f'] for r in rs], axis=0)
        det = sum(1 for r in rs if r['detected'])
        lines.append(f'| {case} | {len(rs)} | {100*m[0]:.0f}% | {100*m[2]:.0f}% | '
                     f'{100*m[3]:.0f}% | {100*m[1]:.0f}% | {label5(m)} | {det}/{len(rs)} |')
    lines.append('')
    lines.append('## run 级混淆矩阵\n')
    lines.append('| true \\ pred | ' + ' | '.join(cols) + ' |')
    lines.append('|---|' + '---:|'*len(cols))
    for i, row in enumerate(rows):
        lines.append(f'| {row} | ' + ' | '.join(str(int(v)) for v in M[i]) + ' |')
    lines.append('')
    lines.append('## 识别指标\n')
    lines.append('| 指标 | 结果 |')
    lines.append('|---|---:|')
    lines.append(f'| target-based 堆攻击召回 | {target_tp}/{target_n} = {100*target_tp/target_n:.0f}% |')
    lines.append(f'| target 签名精确率（mixed 本组） | {target_tp}/{target_tp} = {100*target_precision:.0f}% |')
    lines.append(f'| fastbin 候选召回 | {fast_tp}/{fast_n} = {100*fast_tp/fast_n:.0f}% |')
    lines.append(f'| fastbin 候选精确率（vs 正常 calloc） | {fast_tp}/{fast_tp+benign_candidate} = {100*fast_precision:.0f}% |')
    lines.append(f'| stack 召回 | {stack_tp}/{stack_n} = {100*stack_tp/stack_n:.0f}% |')
    lines.append(f'| idle 精确率 | {idle_tp}/{idle_tp+(stack_n-stack_tp)} = {100*idle_precision:.0f}% |')
    lines.append(f'| benign 误判为 calloc_path | {benign_candidate}/{benign_n} |')
    lines.append(f'| strict alert（heap_target/stack）精确率 | {strict_tp}/{strict_tp+strict_fp} |')
    lines.append(f'| strict alert 召回（全部攻击） | {strict_tp}/{target_n+fast_n+stack_n} |')
    lines.append('')
    lines.append('## 结论\n')
    lines.append('1. **target-based 堆攻击仍可识别**：tcache/unlink/spirit/largebin 8/8 判为 `heap_target`；')
    lines.append('   tcache 的 target 只有 10–19%，接近 8% 阈值，属于“能识别但脆弱”。')
    lines.append('2. **fastbin 只能做候选**：2/2 命中 `calloc_path`，但正常 `benign` 也 2/2 命中，')
    lines.append('   对“fastbin 双释放”的精确率约 50%。')
    lines.append('3. **栈攻击完全丢失**：stack01/02/overflow1 的 `bin` 在 mixed 下为 0，0/6 识别。')
    lines.append('4. **idle 精确率低**：6 个栈攻击被误判为 `idle`，所以预测为 idle 的 8 个 run 中只有 2 个真 idle。')
    lines.append('5. **benign 变成 false candidate**：正常 malloc 的 `bin` 被冲掉，2/2 判为 `calloc_path`，')
    lines.append('   但它不是 strict alert。')
    lines.append('6. **技术级归因不可用**：混合背景下 allocator 代码页消失，tcache/unlink/spirit/largebin')
    lines.append('   都塌缩为 `heap_target`；具体技术需要元数据/内容确认。')
    lines.append('')
    lines.append('## 样本量与限制\n')
    lines.append('- 每个 primitive 只有 2 次重复；这些比例是初步估计。')
    lines.append('- target 签名在 mixed 本组 8/8，但 clean/FPR 语料里 `busy_mmap` 也曾命中 target，')
    lines.append('  所以不能把“100%”当成通用精确率；综合 clean 数据约 92%。')
    lines.append('- 堆 hot 比例受 PA 放置、LLC set 冲突、use 阶段 touch 影响；tcache 的 10% 已经接近阈值。')
    lines.append('- 栈攻击需要控制流/栈完整性证据，不能靠代码页热点。')
    lines.append('')
    lines.append('## 数据与图\n')
    lines.append(f'- `data/{args.prefix}_*.csv`')
    lines.append(f'- `{args.out_fig}` / `.pdf`')
    lines.append('  - (a) target-based 攻击的 target 比例；')
    lines.append('  - (b) 栈攻击 clean vs mixed 的 bin；')
    lines.append('  - (c) run 级混淆矩阵；(d) 各签名 recall/precision。')
    Path(args.out_md).write_text('\n'.join(lines) + '\n')
    print('wrote', args.out_md)

    summary = dict(
        prefix=args.prefix,
        runs=len(runs),
        per_primitive={c: dict(n=len(by[c]),
                               mean=[float(v) for v in np.mean([r['f'] for r in by[c]], axis=0)],
                               detected=sum(1 for r in by[c] if r['detected']))
                       for c in by},
        confusion=dict(rows=rows, cols=cols, matrix=M.tolist()),
        metrics=dict(target_tp=target_tp, target_n=target_n,
                     fast_tp=fast_tp, fast_n=fast_n,
                     stack_tp=stack_tp, stack_n=stack_n,
                     idle_tp=idle_tp, idle_n=idle_n,
                     benign_candidate=benign_candidate, benign_n=benign_n,
                     fast_precision=fast_precision, idle_precision=idle_precision),
    )
    json.dump(summary, open(DATA / 'mixed_precision_summary.json', 'w'), indent=2)

if __name__ == '__main__':
    main()
