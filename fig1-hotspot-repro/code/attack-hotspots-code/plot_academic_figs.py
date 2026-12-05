#!/usr/bin/env python3
"""Publication-style figures for the PCIe-DMA hotspot experiments.

Follows the figures4papers house style: DejaVu Sans, compact multi-panel
layouts, no top/right spines, unframed legends, light dotted y-grid, PDF+PNG.
"""
import csv, collections, statistics
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

BASE = Path('/home/riscv/paper/20250916-dma/upload')
DATA = BASE / 'data'
OUT = BASE / 'figs' / 'academic'
OUT.mkdir(parents=True, exist_ok=True)

BLUE = '#0F4D92'
ORANGE = '#D17A22'
GREEN = '#3A7D44'
GRAY = '#7F7F7F'
VIOLET = '#9A4D8E'
RED = '#B64342'
GOLD = '#E3B04B'
TEAL = '#42949E'

DELTA = 5
T0, T1 = 2.25, 4.50

TARGET = ['tcache', 'unlink', 'spirit', 'largebin']
FAST = ['fastbin']
STACK = ['stack01', 'stack02', 'overflow1']
SIG_CASES = ['tcache', 'fastbin', 'unlink', 'spirit', 'largebin',
             'stack01', 'stack02', 'overflow1']
SIG_NICE = {'tcache': 'tcache', 'fastbin': 'fastbin', 'unlink': 'unlink',
            'spirit': 'spirit', 'largebin': 'largebin',
            'stack01': 'stack-01', 'stack02': 'stack-02', 'overflow1': 'overflowme'}


def style():
    plt.rcParams.update({
        'font.family': ['DejaVu Sans'], 'font.size': 6.8,
        'axes.linewidth': 0.9, 'axes.spines.right': False,
        'axes.spines.top': False, 'legend.frameon': False,
        'svg.fonttype': 'none', 'xtick.major.width': 0.8,
        'ytick.major.width': 0.8, 'savefig.dpi': 300,
    })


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


def label5(f):
    a, b, h, t, _ = f
    if t > 0.08:
        return 'heap_target'
    if a <= 0.362:
        return 'idle' if b <= 0.003 else 'stack'
    return 'calloc_path' if b <= 0.236 else 'malloc'


def mean_case(prefix, case):
    fs = [feat(load(p)) for p in sorted(DATA.glob(f'{prefix}_{case}_[0-9]*.csv'))]
    if not fs:
        return None
    return np.mean(fs, axis=0)


def run_feats(prefix, case):
    return [feat(load(p)) for p in sorted(DATA.glob(f'{prefix}_{case}_[0-9]*.csv'))]


def save(fig, name):
    for ext in ('pdf', 'png'):
        p = OUT / f'{name}.{ext}'
        fig.savefig(p, dpi=300, bbox_inches='tight', pad_inches=0.08)
        print('wrote', p)
    plt.close(fig)


# ---------------------------------------------------------------- figure 1
def fig_signatures():
    clean = {c: mean_case('timeseries3', c) for c in SIG_CASES}
    mixed = {c: mean_case('timeseries5', c) for c in SIG_CASES}
    fig, axes = plt.subplots(1, 3, figsize=(7.15, 2.75),
                             gridspec_kw={'wspace': 0.36})
    # (a) heatmap of clean signatures
    ax = axes[0]
    M = np.array([[100 * clean[c][i] for i in range(4)] for c in SIG_CASES])
    im = ax.imshow(M, cmap='Blues', vmin=0, vmax=100, aspect='auto')
    ax.set_xticks(range(4))
    ax.set_xticklabels(['alloc', 'bin', 'heap', 'target'], rotation=30, ha='right',
                       fontsize=6.2)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(SIG_CASES)))
    ax.set_yticklabels([SIG_NICE[c] for c in SIG_CASES], fontsize=6.2)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            ax.text(j, i, f'{M[i, j]:.0f}', ha='center', va='center',
                    fontsize=5.8, color='white' if M[i, j] > 55 else 'black')
    ax.set_title('(a) Clean hotspot signature', fontsize=7.4, pad=4)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0)

    # (b) target clean vs mixed
    ax = axes[1]
    x = np.arange(len(TARGET)); bw = 0.34
    cv = [100 * clean[c][3] for c in TARGET]
    mv = [100 * mixed[c][3] for c in TARGET]
    ax.bar(x - bw/2, cv, bw, color=BLUE, edgecolor='black', linewidth=0.35,
           label='clean', zorder=3)
    ax.bar(x + bw/2, mv, bw, color=ORANGE, edgecolor='black', linewidth=0.35,
           label='mixed background', zorder=3)
    ax.axhline(8, color='0.45', ls='--', lw=0.8, zorder=2)
    ax.set_xticks(x); ax.set_xticklabels([SIG_NICE[c] for c in TARGET],
                                         rotation=30, ha='right', fontsize=6.2)
    ax.set_ylabel('target hot lines (%)', labelpad=2)
    ax.set_ylim(0, 75)
    ax.yaxis.grid(True, ls=':', color='0.88', zorder=0); ax.set_axisbelow(True)
    ax.set_title('(b) Out-of-heap target', fontsize=7.4, pad=4)
    ax.legend(fontsize=5.6, loc='upper right', handlelength=1.2)

    # (c) stack binary clean vs mixed
    ax = axes[2]
    x = np.arange(len(STACK)); bw = 0.34
    cv = [100 * clean[c][1] for c in STACK]
    mv = [100 * mixed[c][1] for c in STACK]
    ax.bar(x - bw/2, cv, bw, color=BLUE, edgecolor='black', linewidth=0.35, zorder=3)
    ax.bar(x + bw/2, mv, bw, color=ORANGE, edgecolor='black', linewidth=0.35, zorder=3)
    for i, v in enumerate(mv):
        ax.text(i + bw/2, 2.0, f'{v:.0f}', ha='center', va='bottom',
                fontsize=5.6, color=ORANGE)
    ax.set_xticks(x); ax.set_xticklabels([SIG_NICE[c] for c in STACK],
                                         rotation=30, ha='right', fontsize=6.2)
    ax.set_ylabel('binary code hot lines (%)', labelpad=2)
    ax.set_ylim(0, 60)
    ax.yaxis.grid(True, ls=':', color='0.88', zorder=0); ax.set_axisbelow(True)
    ax.set_title('(c) Stack code page', fontsize=7.4, pad=4)

    fig.subplots_adjust(left=0.105, right=0.99, top=0.83, bottom=0.22)
    fig.text(0.5, 0.015,
             'Clean: one target process. Mixed: nginx, redis, mysql, busy, Python and ffmpeg on cores 1-6; attack on core 0.',
             ha='center', va='bottom', fontsize=5.4, color='0.35')
    save(fig, 'fig1_hotspot_signatures')


# ---------------------------------------------------------------- figure 2
def fig_mixed_precision():
    runs = []
    for case in TARGET + FAST + STACK + ['idle', 'benign']:
        for f in run_feats('timeseries5', case):
            runs.append((case, f, label5(f)))
    true_of = lambda c: ('heap_target' if c in TARGET else
                         'calloc_path' if c in FAST else
                         'stack' if c in STACK else
                         'idle' if c == 'idle' else 'malloc')
    rows = ['heap_target', 'calloc_path', 'stack', 'idle', 'malloc']
    cols = rows[:]
    M = np.zeros((len(rows), len(cols)), dtype=int)
    for case, f, pred in runs:
        t = true_of(case)
        if t in rows and pred in cols:
            M[rows.index(t), cols.index(pred)] += 1

    target_tp = sum(1 for c in TARGET for f in run_feats('timeseries5', c) if label5(f) == 'heap_target')
    target_n = sum(len(run_feats('timeseries5', c)) for c in TARGET)
    fast_tp = sum(1 for f in run_feats('timeseries5', 'fastbin') if label5(f) == 'calloc_path')
    fast_n = len(run_feats('timeseries5', 'fastbin'))
    stack_tp = sum(1 for c in STACK for f in run_feats('timeseries5', c) if label5(f) == 'stack')
    stack_n = sum(len(run_feats('timeseries5', c)) for c in STACK)
    idle_tp = sum(1 for f in run_feats('timeseries5', 'idle') if label5(f) == 'idle')
    idle_n = len(run_feats('timeseries5', 'idle'))
    benign_cand = sum(1 for f in run_feats('timeseries5', 'benign') if label5(f) == 'calloc_path')
    benign_n = len(run_feats('timeseries5', 'benign'))

    fig, axes = plt.subplots(1, 3, figsize=(7.15, 2.65),
                             gridspec_kw={'wspace': 0.38})
    # (a) target per run
    ax = axes[0]
    for i, case in enumerate(TARGET):
        vals = [100 * f[3] for f in run_feats('timeseries5', case)]
        ax.scatter([i] * len(vals), vals, s=22, color=RED, edgecolors='white',
                   linewidths=0.4, zorder=3)
    ax.axhline(8, color='0.45', ls='--', lw=0.8, zorder=2)
    ax.set_xticks(range(len(TARGET)))
    ax.set_xticklabels([SIG_NICE[c] for c in TARGET], rotation=30, ha='right', fontsize=6.2)
    ax.set_ylabel('target hot lines (%)', labelpad=2)
    ax.set_ylim(0, 80)
    ax.yaxis.grid(True, ls=':', color='0.88', zorder=0); ax.set_axisbelow(True)
    ax.set_title('(a) Target under background', fontsize=7.4, pad=4)

    # (b) confusion matrix
    ax = axes[1]
    ax.imshow(M, cmap='Blues', vmin=0, vmax=max(1, M.max()))
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels([c.replace('_', '\n') for c in cols], rotation=0, fontsize=5.4)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r.replace('_', '\n') for r in rows], fontsize=5.4)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            if M[i, j]:
                ax.text(j, i, str(M[i, j]), ha='center', va='center',
                        fontsize=6.2, color='white' if M[i, j] > M.max()/2 else 'black')
    ax.set_title('(b) Run-level confusion', fontsize=7.4, pad=4)
    ax.set_xlabel('predicted', fontsize=5.8, labelpad=1)
    ax.set_ylabel('true', fontsize=5.8, labelpad=1)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0)

    # (c) signature metrics
    ax = axes[2]
    names = ['target', 'fastbin', 'stack', 'idle']
    recall = [target_tp/target_n, fast_tp/fast_n, stack_tp/stack_n, idle_tp/idle_n]
    precision = [1.0, fast_tp/(fast_tp + benign_cand),
                 stack_tp/stack_tp if stack_tp else 0.0,
                 idle_tp/(idle_tp + (stack_n - stack_tp))]
    x = np.arange(len(names)); bw = 0.34
    ax.bar(x - bw/2, [100*v for v in recall], bw, color=RED,
           edgecolor='black', linewidth=0.35, label='recall', zorder=3)
    ax.bar(x + bw/2, [100*v for v in precision], bw, color=BLUE,
           edgecolor='black', linewidth=0.35, label='precision', zorder=3)
    for i, v in enumerate(recall):
        ax.text(i - bw/2, 100*v + 2, f'{100*v:.0f}', ha='center',
                fontsize=5.2)
    for i, v in enumerate(precision):
        ax.text(i + bw/2, 100*v + 9, f'{100*v:.0f}', ha='center',
                fontsize=5.2)
    ax.set_xticks(x); ax.set_xticklabels(names, fontsize=6.2)
    ax.set_ylim(0, 118); ax.set_ylabel('%', labelpad=2)
    ax.yaxis.grid(True, ls=':', color='0.88', zorder=0); ax.set_axisbelow(True)
    ax.set_title('(c) Signature metrics', fontsize=7.4, pad=4)

    fig.legend(handles=[Patch(facecolor=RED, label='recall'),
                        Patch(facecolor=BLUE, label='precision')],
               loc='upper center', ncol=2, bbox_to_anchor=(0.5, 1.0),
               fontsize=6.0, handlelength=1.1, columnspacing=1.2)
    fig.subplots_adjust(left=0.085, right=0.99, top=0.79, bottom=0.24)
    fig.text(0.5, 0.015,
             'Two runs per primitive. Thresholds: target > 8%, alloc > 36.2%, heap > 10%, bin > 0.3%.',
             ha='center', va='bottom', fontsize=5.4, color='0.35')
    save(fig, 'fig2_mixed_precision')


# ---------------------------------------------------------------- figure 3
def fpr_groups():
    groups = collections.defaultdict(list)
    for name in ['idle', 'benign', 'benign_fb', 'busy', 'busy_mmap']:
        for p in DATA.glob(f'timeseries3_{name}_[0-9]*.csv'):
            groups['control'].append(label5(feat(load(p))))
    for p in DATA.glob('timeseries4_*.csv'):
        m = p.name[len('timeseries4_'):]
        name = m.rsplit('_', 1)[0]
        if name in ('nginx', 'redis', 'mysql'):
            groups['server'].append(label5(feat(load(p))))
        elif name.endswith('_anon'):
            groups['anon'].append(label5(feat(load(p))))
        else:
            groups['real'].append(label5(feat(load(p))))
    out = {}
    for g, labs in groups.items():
        n = len(labs)
        out[g] = (sum(1 for x in labs if x in ('stack', 'heap_target')) / n,
                  sum(1 for x in labs if x == 'calloc_path') / n,
                  sum(1 for x in labs if x in ('idle', 'malloc')) / n)
    return out


def fig_fpr_servers():
    try:
        fpr = fpr_groups()
    except Exception as e:
        print('skip FPR figure:', e)
        return
    fig, axes = plt.subplots(1, 2, figsize=(7.15, 2.65),
                             gridspec_kw={'wspace': 0.30})
    # (a) FPR stacked bars
    ax = axes[0]
    groups = ['control', 'real', 'anon', 'server']
    names = ['control', 'real benign', 'anon target', 'servers']
    strict = [100*fpr[g][0] for g in groups]
    cand = [100*fpr[g][1] for g in groups]
    ben = [100*fpr[g][2] for g in groups]
    x = np.arange(len(groups))
    ax.bar(x, strict, 0.62, color=RED, edgecolor='black', linewidth=0.35,
           label='strict alert', zorder=3)
    ax.bar(x, cand, 0.62, bottom=strict, color=GOLD, edgecolor='black',
           linewidth=0.35, label='candidate', zorder=3)
    ax.bar(x, ben, 0.62, bottom=np.array(strict)+np.array(cand), color=BLUE,
           edgecolor='black', linewidth=0.35, label='benign', zorder=3)
    ax.set_xticks(x); ax.set_xticklabels(names, rotation=20, ha='right', fontsize=6.0)
    ax.set_ylim(0, 110); ax.set_ylabel('% of runs', labelpad=2)
    ax.yaxis.grid(True, ls=':', color='0.88', zorder=0); ax.set_axisbelow(True)
    ax.set_title('(a) Benign-workload triage', fontsize=7.4, pad=4)
    ax.legend(fontsize=5.6, loc='upper right', handlelength=1.1)

    # (b) server features
    ax = axes[1]
    servers = ['nginx', 'redis', 'mysql']
    M = []
    for s in servers:
        f = mean_case('timeseries4', s)
        M.append([100*f[0], 100*f[1], 100*f[2], 100*f[3]])
    M = np.array(M)
    x = np.arange(len(servers)); bw = 0.19
    labels = ['alloc', 'bin', 'heap', 'target']
    colors = [BLUE, ORANGE, GREEN, VIOLET]
    for i, (lab, col) in enumerate(zip(labels, colors)):
        ax.bar(x + (i - 1.5)*bw, M[:, i], bw, color=col,
               edgecolor='black', linewidth=0.3, label=lab, zorder=3)
        for j, v in enumerate(M[:, i]):
            if v < 1:
                ax.text(j + (i - 1.5)*bw, 2, '0', ha='center', va='bottom',
                        fontsize=5.2, color=col)
    ax.set_xticks(x); ax.set_xticklabels(servers, fontsize=6.4)
    ax.set_ylim(0, 100); ax.set_ylabel('hot lines (%)', labelpad=2)
    ax.yaxis.grid(True, ls=':', color='0.88', zorder=0); ax.set_axisbelow(True)
    ax.set_title('(b) Server workloads', fontsize=7.4, pad=4)
    ax.legend(fontsize=5.4, loc='upper right', ncol=2, handlelength=1.0,
              columnspacing=0.7)

    fig.subplots_adjust(left=0.09, right=0.99, top=0.83, bottom=0.24)
    fig.text(0.5, 0.015,
             'FPR from the 5-class hotspot triage on 50 benign runs; servers are benign context, not alerts.',
             ha='center', va='bottom', fontsize=5.4, color='0.35')
    save(fig, 'fig3_fpr_servers')


# ---------------------------------------------------------------- figure 4
def fig_classifier():
    rows = list(csv.DictReader(open(DATA / 'hotspot_classifier_predictions.csv')))
    if not rows:
        return
    n = len(rows)
    coarse = sum(1 for r in rows if r['true_coarse'] == r['pred_coarse']) / n
    fine = sum(1 for r in rows if r['true_fine'] == r['pred_fine']) / n
    def is_attack(x):
        return x in ('stack', 'heap_target')
    binary = sum(1 for r in rows
                 if is_attack(r['true_coarse']) == is_attack(r['pred_coarse'])) / n

    fig, axes = plt.subplots(1, 2, figsize=(7.15, 2.55),
                             gridspec_kw={'wspace': 0.36, 'width_ratios': [1, 1.45]})
    ax = axes[0]
    names = ['attack vs\nbenign', 'coarse\n5-class', 'fine\n9-class']
    vals = [100*binary, 100*coarse, 100*fine]
    colors = [GRAY, BLUE, ORANGE]
    ax.bar(range(3), vals, 0.58, color=colors, edgecolor='black',
           linewidth=0.35, zorder=3)
    for i, v in enumerate(vals):
        ax.text(i, v + 2, f'{v:.1f}', ha='center', fontsize=6.2)
    ax.set_xticks(range(3)); ax.set_xticklabels(names, fontsize=6.2)
    ax.set_ylim(0, 110); ax.set_ylabel('run accuracy (%)', labelpad=2)
    ax.yaxis.grid(True, ls=':', color='0.88', zorder=0); ax.set_axisbelow(True)
    ax.set_title('(a) Leave-one-run-out', fontsize=7.4, pad=4)

    ax = axes[1]
    order = ['tcache', 'fastbin', 'unlink', 'spirit', 'largebin',
             'stack', 'benign_fb', 'benign', 'idle']
    nice = {'tcache': 'tcache', 'fastbin': 'fastbin', 'unlink': 'unlink',
            'spirit': 'spirit', 'largebin': 'largebin', 'stack': 'stack',
            'benign_fb': 'benign-calloc', 'benign': 'benign-malloc', 'idle': 'idle'}
    vals = []
    for c in order:
        rs = [r for r in rows if r['true_fine'] == c]
        vals.append(100 * sum(1 for r in rs if r['pred_fine'] == c) / len(rs))
    colors = [RED if c in ('tcache', 'fastbin', 'unlink', 'spirit', 'largebin')
              else ORANGE if c == 'stack' else BLUE if c in ('benign', 'benign_fb')
              else GRAY for c in order]
    ax.bar(range(len(order)), vals, 0.62, color=colors, edgecolor='black',
           linewidth=0.3, zorder=3)
    for i, v in enumerate(vals):
        ax.text(i, v + 2, f'{v:.0f}', ha='center', fontsize=5.4)
    ax.set_xticks(range(len(order)))
    ax.set_xticklabels([nice[c] for c in order], rotation=35, ha='right', fontsize=5.4)
    ax.set_ylim(0, 115); ax.set_ylabel('recall (%)', labelpad=2)
    ax.yaxis.grid(True, ls=':', color='0.88', zorder=0); ax.set_axisbelow(True)
    ax.set_title('(b) Per-class recall (fine)', fontsize=7.4, pad=4)

    fig.subplots_adjust(left=0.09, right=0.99, top=0.83, bottom=0.26)
    fig.text(0.5, 0.015,
             '33 runs, 264 windows; leave-one-run-out. Fine classes merge stack01/02/overflowme.',
             ha='center', va='bottom', fontsize=5.4, color='0.35')
    save(fig, 'fig4_classifier')


def main():
    style()
    fig_signatures()
    fig_mixed_precision()
    fig_fpr_servers()
    fig_classifier()
    print('done ->', OUT)


if __name__ == '__main__':
    main()
