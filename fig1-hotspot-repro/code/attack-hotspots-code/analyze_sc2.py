#!/usr/bin/env python3
"""Signed, per-group hotspot features for the verified side-channel attacks."""
import argparse, csv, statistics
from collections import defaultdict
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

BASE = Path('/home/riscv/paper/20250916-dma/upload')
T0, T1 = 2.25, 4.50
CASES = ['none', 'benign', 'fr', 'pph', 'rr']
NICE = {'none': 'victim idle', 'benign': 'benign access', 'fr': 'Flush+Reload',
        'pph': 'Prime+Probe', 'rr': 'Reload+Refresh'}
GROUPS = ['target', 'ev', 'fl', 'cold']


def group_of(label):
    if label == 'target':
        return 'target'
    if label.startswith('ev_'):
        return 'ev'
    if label.startswith('fl_'):
        return 'fl'
    if label.startswith('cold'):
        return 'cold'
    return None


def load(path):
    br, rt = defaultdict(list), {}
    for r in csv.DictReader(open(path)):
        k = int(r['round'])
        rt[k] = float(r['time'])
        br[k].append((r['label'], r['class'], int(r['rtt'])))
    out = defaultdict(list)
    for k, s in br.items():
        cold = [x[2] for x in s if x[1].startswith('cold')]
        if not cold:
            continue
        base = statistics.median(cold)
        for lbl, cls, rtt in s:
            g = group_of(lbl)
            if g and T0 <= rt[k] < T1:
                out[g].append(int(rtt - base))       # +ve = slower than baseline
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', default='sc2')
    args = ap.parse_args()

    agg = {}
    for c in CASES:
        ps = sorted(BASE.joinpath('data').glob(f'{args.prefix}_{c}_[0-9]*.csv'))
        if not ps:
            continue
        d = defaultdict(list)
        for p in ps:
            for g, v in load(p).items():
                d[g].extend(v)
        agg[c] = d

    print(f'{"case":18s}{"group":7s}{"n":>8s}{"med":>7s}{"slow>=5":>9s}{"fast<=-3":>10s}')
    print('-' * 60)
    for c in CASES:
        if c not in agg:
            continue
        for g in GROUPS:
            v = agg[c].get(g, [])
            if not v:
                continue
            v = sorted(v)
            n = len(v)
            slow = 100 * sum(1 for x in v if x >= 5) / n
            fast = 100 * sum(1 for x in v if x <= -3) / n
            print(f'{NICE[c]:18s}{g:7s}{n:8d}{statistics.median(v):+7.1f}{slow:8.1f}%{fast:9.1f}%')
        print()

    # ---------------- figure ----------------
    plt.rcParams.update({'font.size': 7, 'axes.spines.right': False,
                         'axes.spines.top': False, 'savefig.dpi': 300})
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.2, 2.7),
                                   gridspec_kw={'width_ratios': [1.1, 1]})
    names = [c for c in CASES if c in agg]
    x = np.arange(len(names))
    w = 0.26
    for i, g in enumerate(('target', 'ev', 'fl')):
        vals = [statistics.median(agg[c][g]) if agg[c].get(g) else 0 for c in names]
        ax1.bar(x + (i - 1) * w, vals, w, label=g)
    ax1.axhline(0, color='0.4', lw=0.8)
    ax1.set_xticks(x)
    ax1.set_xticklabels([NICE[c] for c in names], rotation=20, ha='right', fontsize=6.5)
    ax1.set_ylabel('median RTT - baseline (cycles)')
    ax1.yaxis.grid(True, ls=':', color='0.88'); ax1.set_axisbelow(True)
    ax1.legend(fontsize=6, loc='best')
    ax1.set_title('(a) signed shift by group', fontsize=7.5)

    for c in names:
        v = agg[c].get('ev', [])
        if not v:
            continue
        v = np.array(sorted(v))
        ax2.hist(np.clip(v, -20, 20), bins=40, histtype='step', lw=1.0, label=NICE[c])
    ax2.axvline(0, color='0.4', lw=0.8)
    ax2.set_xlabel('eviction-set line: RTT - baseline (cycles, clipped)')
    ax2.set_ylabel('samples')
    ax2.legend(fontsize=6)
    ax2.set_title('(b) eviction-set distribution', fontsize=7.5)

    fig.tight_layout()
    out = BASE / 'figs/sc2_hotspot_zh.png'
    fig.savefig(out, bbox_inches='tight', pad_inches=0.06)
    fig.savefig(out.with_suffix('.pdf'), bbox_inches='tight', pad_inches=0.06)
    print('wrote', out)


if __name__ == '__main__':
    main()
