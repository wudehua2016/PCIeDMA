#!/usr/bin/env python3
"""Aggregate the repeated before/during/after sweeps (5 reps each)."""
import csv, statistics
from collections import defaultdict
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

BASE = Path('/home/riscv/paper/20250916-dma/upload')
T0, T1 = 2.25, 4.50
PHASES = ['none', 'build', 'attack']
NICE = {'none': 'before (idle)', 'build': 'during reduction', 'attack': 'after (steady state)'}
D = 5


def load(path):
    br, rt = defaultdict(list), {}
    for r in csv.DictReader(open(path)):
        k = int(r['round'])
        rt[k] = float(r['time'])
        br[k].append((r['label'], r['class'], int(r['rtt'])))
    hot = defaultdict(list)
    for k, s in br.items():
        cold = [x[2] for x in s if x[1] == 'cold']
        if not cold:
            continue
        b = statistics.median(cold)
        for lbl, cls, rtt in s:
            if T0 <= rt[k] < T1:
                hot[lbl].append(1 if (b - rtt) >= D else 0)
    return {l: 100 * sum(v) / len(v) for l, v in hot.items()}


def main():
    per_rep = defaultdict(list)          # phase -> [ {label: hot%} ]
    for ph in PHASES:
        for p in sorted(BASE.joinpath('data').glob(f'sc5_{ph}_[0-9]*.csv')):
            per_rep[ph].append(load(p))

    print(f'{"phase":20s}{"reps":>5s}{"grid mean +-sd":>18s}{"set mean +-sd":>18s}{"grid max":>10s}')
    print('-' * 74)
    stats = {}
    for ph in PHASES:
        runs = per_rep[ph]
        if not runs:
            continue
        g = [[v for l, v in r.items() if l.startswith('g')] for r in runs]
        s = [[v for l, v in r.items() if l.startswith('s')] for r in runs]
        gm = [statistics.mean(x) for x in g]
        sm = [statistics.mean(x) for x in s]
        stats[ph] = (gm, sm)
        print(f'{NICE[ph]:20s}{len(runs):5d}'
              f'{statistics.mean(gm):11.2f} ± {statistics.stdev(gm):.2f}'
              f'{statistics.mean(sm):11.2f} ± {statistics.stdev(sm):.2f}'
              f'{max(max(x) for x in g):10.1f}')
    print()
    for ph in PHASES:
        if ph in stats:
            print(f'  {NICE[ph]:20s} per-rep grid means: '
                  + ' '.join(f'{x:.2f}' for x in stats[ph][0]))

    # ---------------- figure ----------------
    plt.rcParams.update({'font.size': 7, 'axes.spines.right': False,
                         'axes.spines.top': False, 'savefig.dpi': 300})
    fig, axes = plt.subplots(1, 4, figsize=(8.4, 2.9),
                             gridspec_kw={'width_ratios': [1, 1, 1, 1.05]})
    im = None
    for ax, ph in zip(axes[:3], PHASES):
        if ph not in per_rep or not per_rep[ph]:
            ax.axis('off'); continue
        keys = sorted(l for l in per_rep[ph][0] if l.startswith('g'))
        vals = [statistics.mean(r[k] for r in per_rep[ph] if k in r) for k in keys]
        side = int(np.ceil(np.sqrt(len(vals))))
        m = np.full(side * side, np.nan)
        m[:len(vals)] = vals
        im = ax.imshow(m.reshape(side, side), cmap='Blues', vmin=0, vmax=6, aspect='equal')
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(NICE[ph], fontsize=7.5)
        ax.text(0.02, -0.10, f'mean {np.nanmean(m):.2f}%  (n={len(per_rep[ph])})',
                transform=ax.transAxes, fontsize=6)

    ax = axes[3]
    names = [NICE[p] for p in PHASES if p in stats]
    means = [statistics.mean(stats[p][0]) for p in PHASES if p in stats]
    errs = [statistics.stdev(stats[p][0]) if len(stats[p][0]) > 1 else 0
            for p in PHASES if p in stats]
    ax.bar(range(len(means)), means, yerr=errs, capsize=3, color=['#9ecae1', '#2c6fbb', '#9ecae1'])
    for i, p in enumerate([p for p in PHASES if p in stats]):
        ax.scatter([i] * len(stats[p][0]), stats[p][0], s=8, color='#b64342', zorder=3)
    ax.set_xticks(range(len(means)))
    ax.set_xticklabels(['before', 'during', 'after'], rotation=20, ha='right', fontsize=6.5)
    ax.set_ylabel('grid hot lines (%)')
    ax.yaxis.grid(True, ls=':', color='0.88'); ax.set_axisbelow(True)
    ax.set_title('(d) 5 reps, mean ± sd', fontsize=7.5)

    cax = fig.add_axes([0.93, 0.22, 0.011, 0.58])
    fig.colorbar(im, cax=cax, label='hot lines (%), scale 0-6')
    fig.suptitle('128 MB scan, 5 repetitions per phase: before / during / after set reduction',
                 fontsize=8.5, y=1.02)
    fig.tight_layout(rect=[0, 0, 0.91, 1])
    out = BASE / 'figs/sc5_sweep_multi_zh.png'
    fig.savefig(out, bbox_inches='tight', pad_inches=0.08)
    fig.savefig(out.with_suffix('.pdf'), bbox_inches='tight', pad_inches=0.08)
    print('\nwrote', out)


if __name__ == '__main__':
    main()
