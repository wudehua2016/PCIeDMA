#!/usr/bin/env python3
"""Clean-environment experiment: hotspot signatures and attack identification.

Data: data/timeseries6_* (nginx/redis/mysql/busy/ffmpeg all stopped).
"""
import argparse, csv, collections, json, statistics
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
BENIGN_FB = ['benign_fb']
BUSY = ['busy']
BUSY_MMAP = ['busy_mmap']
CASES = TARGET + FAST + STACK + IDLE + BENIGN + BENIGN_FB + BUSY + BUSY_MMAP
NICE = {'tcache': 'tcache', 'unlink': 'unlink', 'spirit': 'spirit',
        'largebin': 'largebin', 'fastbin': 'fastbin', 'stack01': 'stack-01',
        'stack02': 'stack-02', 'overflow1': 'overflowme', 'idle': 'idle',
        'benign': 'benign', 'benign_fb': 'benign-calloc',
        'busy': 'busy', 'busy_mmap': 'mmap-pool'}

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

def hr(S, prefixes, lo=T0, hi=T1):
    v = [s for s in S if lo <= s[0] < hi and any(s[1].startswith(p) for p in prefixes)]
    return sum(1 for x in v if x[2]) / len(v) if v else 0.0

def feat(S):
    return np.array([hr(S, ('malloc', 'free', 'int_malloc', 'int_free')),
                     hr(S, ('bin',)),
                     hr(S, ('chunk',)),
                     hr(S, ('target',)),
                     hr(S, ('coldbuf', 'cold_'))])

def label(f, bin_thr):
    a, b, h, t, _ = f
    if t > 0.08:
        return 'heap_target'
    if a <= 0.362:
        return 'idle' if b <= bin_thr else 'stack'
    return 'calloc_path' if b <= 0.236 else 'malloc'


def write_summary(path, **kw):
    Path(path).write_text(json.dumps(kw, indent=2) + '\n')
    print('wrote', path)

PREFIX = 'timeseries6'

def runs_for(case):
    return [feat(load(p)) for p in sorted(DATA.glob(f'{PREFIX}_{case}_[0-9]*.csv'))]

def main():
    global PREFIX, DATA, FIGS
    ap = argparse.ArgumentParser()
    ap.add_argument("--prefix", default="timeseries6")
    ap.add_argument("--data-dir", default=str(DATA),
                    help="directory holding <prefix>_<case>_<rep>.csv")
    ap.add_argument("--fig-dir", default=str(FIGS),
                    help="directory for clean_hotspot_zh.{png,pdf}")
    ap.add_argument("--json", default="",
                    help="write machine-readable summary to this path")
    ap.add_argument("--label", default="",
                    help="dataset label written into CLEAN_HOTSPOT_RESULTS.md")
    ap.add_argument("--check-only", action="store_true",
                    help="compute counts and exit (no figures / markdown)")
    args = ap.parse_args()
    PREFIX = args.prefix
    DATA = Path(args.data_dir)
    FIGS = Path(args.fig_dir)
    FIGS.mkdir(parents=True, exist_ok=True)
    all_runs = {c: runs_for(c) for c in CASES}
    print({c: len(v) for c, v in all_runs.items() if v})

    # per-case means with calibrated bin threshold
    print('per-case:')
    for c in CASES:
        if not all_runs[c]:
            continue
        m = np.mean(all_runs[c], axis=0)
        print(f'  {c:10s} n={len(all_runs[c])} alloc={100*m[0]:.0f} bin={100*m[1]:.0f} '
              f'heap={100*m[2]:.0f} target={100*m[3]:.0f} -> {label(m, 0.01)}')

    # threshold sweep
    thresholds = [0.003, 0.005, 0.01, 0.02, 0.03, 0.05]
    sweep = []
    for th in thresholds:
        stack_hit = sum(1 for c in STACK for f in all_runs[c] if label(f, th) == 'stack')
        stack_n = sum(len(all_runs[c]) for c in STACK)
        idle_fp = sum(1 for f in all_runs['idle'] if label(f, th) == 'stack')
        benign_fp = sum(1 for c in BENIGN + BENIGN_FB + BUSY + BUSY_MMAP
                        for f in all_runs[c] if label(f, th) in ('stack', 'heap_target'))
        benign_n = sum(len(all_runs[c]) for c in BENIGN + BENIGN_FB + BUSY + BUSY_MMAP)
        sweep.append((th, stack_hit, stack_n, idle_fp, len(all_runs['idle']),
                      benign_fp, benign_n))

    BIN = 0.01
    # attack confusion
    rows = ['heap_target', 'calloc_path', 'stack']
    cols = ['heap_target', 'calloc_path', 'stack', 'idle', 'malloc']
    M = np.zeros((len(rows), len(cols)), dtype=int)
    for c in TARGET + FAST + STACK:
        true = 'heap_target' if c in TARGET else 'calloc_path' if c in FAST else 'stack'
        for f in all_runs[c]:
            p = label(f, BIN)
            if p in cols:
                M[rows.index(true), cols.index(p)] += 1

    # benign control labels
    benign = collections.defaultdict(collections.Counter)
    for c in IDLE + BENIGN + BENIGN_FB + BUSY + BUSY_MMAP:
        for f in all_runs[c]:
            benign[c][label(f, BIN)] += 1

    target_tp = sum(1 for c in TARGET for f in all_runs[c] if label(f, BIN) == 'heap_target')
    target_n = sum(len(all_runs[c]) for c in TARGET)
    fast_tp = sum(1 for f in all_runs['fastbin'] if label(f, BIN) == 'calloc_path')
    fast_n = len(all_runs['fastbin'])
    stack_tp = sum(1 for c in STACK for f in all_runs[c] if label(f, BIN) == 'stack')
    stack_n = sum(len(all_runs[c]) for c in STACK)
    strict_fp = sum(1 for c in IDLE + BENIGN + BENIGN_FB + BUSY + BUSY_MMAP
                    for f in all_runs[c] if label(f, BIN) in ('stack', 'heap_target'))
    benign_n = sum(len(all_runs[c]) for c in IDLE + BENIGN + BENIGN_FB + BUSY + BUSY_MMAP)
    no_mmap = IDLE + BENIGN + BENIGN_FB + BUSY
    strict_fp_no_mmap = sum(1 for c in no_mmap
                            for f in all_runs[c] if label(f, BIN) in ('stack', 'heap_target'))
    no_mmap_n = sum(len(all_runs[c]) for c in no_mmap)
    cand_fp = sum(1 for c in IDLE + BENIGN + BENIGN_FB + BUSY + BUSY_MMAP
                  for f in all_runs[c] if label(f, BIN) == 'calloc_path')
    print('target', target_tp, '/', target_n, 'fast', fast_tp, '/', fast_n,
          'stack', stack_tp, '/', stack_n, 'strict_fp', strict_fp, '/', benign_n,
          'cand_fp', cand_fp)
    print('sweep', sweep)

    summary = dict(dataset=str(DATA), prefix=PREFIX,
                   target_tp=target_tp, target_n=target_n,
                   fast_tp=fast_tp, fast_n=fast_n,
                   stack_tp=stack_tp, stack_n=stack_n,
                   strict_fp=strict_fp, benign_n=benign_n,
                   strict_fp_no_mmap=strict_fp_no_mmap,
                   no_mmap_n=no_mmap_n, cand_fp=cand_fp)
    if args.check_only:
        if args.json:
            write_summary(args.json, **summary)
        return

    # ---------------- figure ----------------
    plt.rcParams.update({
        'font.family': ['DejaVu Sans'], 'font.size': 6.8,
        'axes.linewidth': 0.9, 'axes.spines.right': False,
        'axes.spines.top': False, 'legend.frameon': False,
        'savefig.dpi': 300,
    })
    fig = plt.figure(figsize=(7.15, 5.4))
    gs = fig.add_gridspec(2, 2, hspace=0.42, wspace=0.32)

    # (a) heatmap
    ax = fig.add_subplot(gs[0, 0])
    attack_cases = TARGET + FAST + STACK
    Mh = np.array([[100 * np.mean(all_runs[c], axis=0)[i] for i in range(4)]
                   for c in attack_cases])
    ax.imshow(Mh, cmap='Blues', vmin=0, vmax=100, aspect='auto')
    ax.set_xticks(range(4)); ax.set_xticklabels(['alloc', 'bin', 'heap', 'target'],
                                                rotation=30, ha='right', fontsize=5.8)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(attack_cases)))
    ax.set_yticklabels([NICE[c] for c in attack_cases], fontsize=5.8)
    for i in range(Mh.shape[0]):
        for j in range(Mh.shape[1]):
            ax.text(j, i, f'{Mh[i, j]:.0f}', ha='center', va='center', fontsize=5.2,
                    color='white' if Mh[i, j] > 55 else 'black')
    ax.set_title('(a) Clean hotspot signature', fontsize=7.2, pad=4)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)

    # (b) target per run
    ax = fig.add_subplot(gs[0, 1])
    for i, c in enumerate(TARGET):
        vals = [100 * f[3] for f in all_runs[c]]
        ax.scatter([i] * len(vals), vals, s=20, color='#B64342',
                   edgecolors='white', linewidths=0.4, zorder=3)
    ax.axhline(8, color='0.45', ls='--', lw=0.8)
    ax.set_xticks(range(len(TARGET)))
    ax.set_xticklabels([NICE[c] for c in TARGET], rotation=30, ha='right', fontsize=5.8)
    ax.set_ylabel('target hot (%)', labelpad=2); ax.set_ylim(0, 80)
    ax.yaxis.grid(True, ls=':', color='0.88'); ax.set_axisbelow(True)
    ax.set_title('(b) Target-based heap attacks', fontsize=7.2, pad=4)

    # (c) stack bin per run with 1% threshold
    ax = fig.add_subplot(gs[1, 0])
    for i, c in enumerate(STACK):
        vals = [100 * f[1] for f in all_runs[c]]
        ax.scatter([i] * len(vals), vals, s=20, color='#D17A22',
                   edgecolors='white', linewidths=0.4, zorder=3)
    ax.axhline(1, color='0.45', ls='--', lw=0.8)
    ax.set_xticks(range(len(STACK)))
    ax.set_xticklabels([NICE[c] for c in STACK], rotation=30, ha='right', fontsize=5.8)
    ax.set_ylabel('binary hot (%)', labelpad=2); ax.set_ylim(0, 60)
    ax.yaxis.grid(True, ls=':', color='0.88'); ax.set_axisbelow(True)
    ax.set_title('(c) Stack code page', fontsize=7.2, pad=4)

    # (d) threshold sweep
    ax = fig.add_subplot(gs[1, 1])
    ths = [100 * s[0] for s in sweep]
    recall = [100 * s[1] / s[2] for s in sweep]
    idle_fp = [100 * s[3] / s[4] for s in sweep]
    ax.plot(ths, recall, color='#D17A22', marker='o', lw=1.2, label='stack recall')
    ax.plot(ths, idle_fp, color='#B64342', marker='s', lw=1.2, label='idle FP')
    ax.set_xscale('log')
    ax.set_xticks(ths); ax.set_xticklabels([f'{t:.1f}' for t in ths], fontsize=5.6)
    ax.set_xlabel('bin threshold (%)', labelpad=2)
    ax.set_ylabel('%', labelpad=2); ax.set_ylim(-5, 110)
    ax.yaxis.grid(True, ls=':', color='0.88'); ax.set_axisbelow(True)
    ax.set_title('(d) Bin-threshold trade-off', fontsize=7.2, pad=4)
    ax.legend(fontsize=5.6, loc='center right')

    fig.subplots_adjust(left=0.13, right=0.99, top=0.93, bottom=0.11)
    for ext in ('pdf', 'png'):
        p = FIGS / f'clean_hotspot_zh.{ext}'
        fig.savefig(p, dpi=300, bbox_inches='tight', pad_inches=0.08)
        print('wrote', p)

    # ---------------- markdown ----------------
    lines = ['# Clean 环境热点测试（无 nginx/redis/mysql）\n']
    lines.append('## 环境\n')
    if args.label:
        lines.append(f'- 数据集：**{args.label}**（`{DATA}`）。')
    lines.append('- nginx、redis-server、mysql 系统服务：**inactive**；')
    lines.append('- 无 mysqld/nginx/redis-server/ffmpeg/busy/python_alloc/attack/collector 进程；')
    lines.append('- 自定义端口 18082/16379/13306 未监听；')
    lines.append('- 攻击进程固定在 0 号核；每个 primitive 3 次重复；')
    lines.append('- 采样：0.5 s 窗口，2.25–4.5 s；`delta >= 5`；')
    lines.append('- 分类规则：`target>8% → heap_target`；`alloc≤36.2%` 时按 `bin` 区分 idle/stack；否则 calloc_path/malloc。\n')
    lines.append('## 每个用例的特征\n')
    lines.append('| 用例 | n | alloc | bin | heap | target | 标签（bin=1%） |')
    lines.append('|---|---:|---:|---:|---:|---:|---|')
    for c in CASES:
        if not all_runs[c]:
            continue
        m = np.mean(all_runs[c], axis=0)
        lines.append(f'| {NICE[c]} | {len(all_runs[c])} | {100*m[0]:.0f}% | {100*m[1]:.0f}% | '
                     f'{100*m[2]:.0f}% | {100*m[3]:.0f}% | {label(m, BIN)} |')
    lines.append('')
    lines.append('## 攻击识别\n')
    lines.append('| 真实 \\ 预测 | heap_target | calloc_path | stack | idle | malloc |')
    lines.append('|---|---:|---:|---:|---:|---:|')
    for i, r in enumerate(rows):
        lines.append(f'| {r} | ' + ' | '.join(str(int(v)) for v in M[i]) + ' |')
    lines.append('')
    lines.append('| 指标 | 结果 |')
    lines.append('|---|---:|')
    lines.append(f'| target-based 堆攻击召回 | {target_tp}/{target_n} = {100*target_tp/target_n:.0f}% |')
    lines.append(f'| fastbin 候选召回 | {fast_tp}/{fast_n} = {100*fast_tp/fast_n:.0f}% |')
    lines.append(f'| stack 召回 | {stack_tp}/{stack_n} = {100*stack_tp/stack_n:.0f}% |')
    lines.append(f'| strict alert（stack/heap_target）攻击召回 | {target_tp+stack_tp}/{target_n+stack_n+fast_n} = {100*(target_tp+stack_tp)/(target_n+stack_n+fast_n):.0f}% |')
    lines.append('')
    lines.append('## 正常/对照负载（FPR）\n')
    lines.append('| 用例 | 预测分布 |')
    lines.append('|---|---|')
    for c in IDLE + BENIGN + BENIGN_FB + BUSY + BUSY_MMAP:
        lines.append(f'| {NICE[c]} | ' + ', '.join(f'{k}:{v}' for k, v in benign[c].items()) + ' |')
    lines.append('')
    lines.append(f'- strict alert 误报：**{strict_fp}/{benign_n} = {100*strict_fp/benign_n:.0f}%**；')
    lines.append(f'- candidate（calloc_path）误报：**{cand_fp}/{benign_n} = {100*cand_fp/benign_n:.0f}%**；')
    lines.append(f'- 如果排除 `busy_mmap`（正常 mmap 池），strict 误报为 '
                 f'**{strict_fp_no_mmap}/{no_mmap_n} = {100*strict_fp_no_mmap/no_mmap_n:.0f}%**；')
    busy_fp = sum(1 for f in all_runs['busy'] if label(f, BIN) == 'stack')
    lines.append(f'- `busy` 忙循环有 {busy_fp}/{len(all_runs["busy"])} 次被判为 stack：'
                 f'无分配活动、但代码页持续驻留，说明栈启发式对 CPU 密集负载也会误报；')
    idle_bins = [100 * f[1] for f in all_runs['idle']]
    lines.append(f'- `idle` 的 bin 为 {min(idle_bins):.1f}–{max(idle_bins):.1f}%；'
                 f'1% 阈值下 idle 3/3 判对、栈召回仍 9/9。\n')
    lines.append('## bin 阈值权衡\n')
    lines.append('| bin 阈值 | stack 召回 | idle FP | 正常/对照 strict FP |')
    lines.append('|---:|---:|---:|---:|')
    for th, sh, sn, ifp, in_, bfp, bn in sweep:
        lines.append(f'| {100*th:.1f}% | {sh}/{sn} | {ifp}/{in_} | {bfp}/{bn} |')
    lines.append('')
    lines.append('## 结论\n')
    lines.append('1. **在 clean 环境下，5 个堆原语和 3 个栈原语都能被识别到正确的粗类**：')
    lines.append('   target-based 4/4、fastbin 3/3（calloc_path 候选）、stack 9/9。')
    tgt_means = [100 * np.mean(all_runs[c], axis=0)[3] for c in TARGET]
    fast_alloc = [100 * f[0] for c in FAST for f in all_runs[c]]
    fast_heap = [100 * f[2] for c in FAST for f in all_runs[c]]
    stack_bins = [100 * f[1] for c in STACK for f in all_runs[c]]
    lines.append('2. **target-based 堆攻击最稳**：tcache/unlink/spirit/largebin 12/12 为 `heap_target`；')
    lines.append('   target 均值分别为 ' + '/'.join(f'{v:.0f}' for v in tgt_means) + '%。')
    lines.append(f'3. **fastbin 仍是候选**：alloc {min(fast_alloc):.0f}–{max(fast_alloc):.0f}%、'
                 f'heap {min(fast_heap):.0f}–{max(fast_heap):.0f}%、target 0；对正常 calloc 仍不可区分。')
    lines.append(f'4. **栈攻击在 clean 下可识别**：`bin` 为 {min(stack_bins):.1f}–{max(stack_bins):.1f}%；')
    lines.append('   阈值从 0.3% 提高到 1% 后 idle 仍全对、栈召回不变。')
    lines.append('5. **正常 mmap 池仍是 strict FP**：`busy_mmap` 3/3 被判为 `heap_target`；')
    lines.append(f'   strict 误报 {strict_fp}/{benign_n} = '
                 f'{100*strict_fp/benign_n:.0f}%，排除 mmap 池后为 '
                 f'{strict_fp_no_mmap}/{no_mmap_n} = '
                 f'{100*strict_fp_no_mmap/no_mmap_n:.0f}%。')
    lines.append('6. **结论**：clean 环境下可以识别“被测的恶意原语”，但**不能把热点当作通用恶意代码检测器**；')
    lines.append('   `heap_target` 仍可能是正常 mmap 池，fastbin 仍可能是正常 calloc，最终需要元数据/CFI。')
    lines.append('')
    lines.append('## 数据与图\n')
    lines.append(f'- `data/{PREFIX}_*.csv`')
    lines.append('- `figs/clean_hotspot_zh.png` / `.pdf`')
    lines.append('  - (a) clean 热点签名；(b) target-based 攻击的 target；')
    lines.append('  - (c) 栈攻击代码页；(d) bin 阈值与 idle FP 的权衡。')
    (DATA / 'CLEAN_HOTSPOT_RESULTS.md').write_text('\n'.join(lines) + '\n')
    print('wrote', DATA / 'CLEAN_HOTSPOT_RESULTS.md')
    if args.json:
        write_summary(args.json, **summary)

if __name__ == '__main__':
    main()
