#!/usr/bin/env python3
"""Before / during / after the set-reduction step: 128 MB hotspot maps."""
import argparse, csv, statistics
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
    delta = defaultdict(list)
    for k, s in br.items():
        cold = [x[2] for x in s if x[1] == 'cold']
        if not cold:
            continue
        b = statistics.median(cold)
        for lbl, cls, rtt in s:
            if T0 <= rt[k] < T1:
                hot[lbl].append(1 if (b - rtt) >= D else 0)
                delta[lbl].append(rtt - b)
    return hot, delta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', default='sc5')
    a = ap.parse_args()

    data = {}
    for ph in PHASES:
        p = BASE / 'data' / f'{a.prefix}_{ph}_1.csv'
        if p.exists():
            data[ph] = load(p)

    print(f'{"phase":20s}{"grid hot%":>10s}{"set hot%":>10s}{"cold hot%":>10s}{"grid med":>9s}{"set med":>8s}')
    print('-' * 70)
    for ph in PHASES:
        if ph not in data:
            continue
        hot, dl = data[ph]
        def g(pref):
            v = [x for l, xs in hot.items() if l.startswith(pref) for x in xs]
            return 100 * sum(v) / len(v) if v else float('nan')
        def gm(pref):
            v = [x for l, xs in dl.items() if l.startswith(pref) for x in xs]
            return statistics.median(v) if v else float('nan')
        print(f'{NICE[ph]:20s}{g("g"):9.1f}%{g("s"):9.1f}%{g("cold"):9.1f}%{gm("g"):+9.1f}{gm("s"):+8.1f}')

    # ---------------- figure ----------------
    plt.rcParams.update({'font.size': 7, 'axes.spines.right': False,
                         'axes.spines.top': False, 'savefig.dpi': 300})
    fig, axes = plt.subplots(1, 3, figsize=(7.4, 2.9))
    for ax, ph in zip(axes, PHASES):
        if ph not in data:
            ax.axis('off'); continue
        hot, _ = data[ph]
        grid = sorted(l for l in hot if l.startswith('g'))
        vals = [100 * sum(hot[l]) / len(hot[l]) for l in grid]
        n = len(vals)
        side = int(np.ceil(np.sqrt(n)))
        m = np.full(side * side, np.nan)
        m[:n] = vals
        im = ax.imshow(m.reshape(side, side), cmap='Blues', vmin=0, vmax=6, aspect='equal')
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_title(NICE[ph], fontsize=7.5)
        ax.text(0.02, -0.10, f'grid mean {np.nanmean(m):.2f}%   max {np.nanmax(m):.1f}%', transform=ax.transAxes, fontsize=6)

    cax = fig.add_axes([0.92, 0.2, 0.012, 0.6])
    fig.colorbar(im, cax=cax, label='hot lines (%), scale 0-6')
    fig.suptitle('128 MB image: 256-point grid scanned before / during / after set reduction',
                 fontsize=8.5, y=1.02)
    fig.tight_layout(rect=[0, 0, 0.9, 1])
    out = BASE / 'figs/sc5_sweep_zh.png'
    fig.savefig(out, bbox_inches='tight', pad_inches=0.08)
    fig.savefig(out.with_suffix('.pdf'), bbox_inches='tight', pad_inches=0.08)
    print('\nwrote', out)


if __name__ == '__main__':
    main()
