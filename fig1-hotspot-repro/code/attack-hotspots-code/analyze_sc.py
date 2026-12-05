#!/usr/bin/env python3
"""Hotspot features of the reload_refresh side-channel attacks."""
import argparse, csv, statistics
from collections import defaultdict
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

BASE = Path('/home/riscv/paper/20250916-dma/upload')
D = 5
T0, T1 = 2.25, 4.50
CASES = ['benign', 'none', 'fr', 'pp', 'rr']
NICE = {'benign': 'benign access', 'none': 'victim idle', 'fr': 'Flush+Reload',
        'pp': 'Prime+Probe', 'rr': 'Reload+Refresh'}


def group_of(label):
    if label.startswith('cold'):
        return 'cold'
    if label == 'target':
        return 'target'
    if label.startswith('atk'):
        return 'atk'
    if label.startswith('ev'):
        return 'ev'
    return None


def series(path):
    br, rt = {}, {}
    for r in csv.DictReader(open(path)):
        k = int(r['round'])
        rt[k] = float(r['time'])
        br.setdefault(k, []).append((r['label'], r['class'], int(r['rtt'])))
    out = defaultdict(list)
    for k, s in br.items():
        base = statistics.median([x[2] for x in s if x[1].startswith('cold')])
        for label, cls, rtt in s:
            g = group_of(label)
            if g and T0 <= rt[k] < T1:
                out[g].append((rt[k], (base - rtt) >= D))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', default='sc1')
    args = ap.parse_args()

    data = {}
    for c in CASES:
        ps = sorted(BASE.joinpath('data').glob(f'{args.prefix}_{c}_[0-9]*.csv'))
        if ps:
            agg = defaultdict(list)
            for pth in ps:
                for g, v in series(pth).items():
                    agg[g].extend(v)
            data[c] = agg

    print(f'{"case":18s}{"target":>9s}{"atk":>9s}{"evset":>9s}{"cold":>9s}')
    print('-' * 54)
    means = {}
    for c, g in data.items():
        row = {}
        for k in ('target', 'atk', 'ev', 'cold'):
            v = g.get(k, [])
            row[k] = 100 * sum(x[1] for x in v) / len(v) if v else float('nan')
        means[c] = row
        f = lambda k: '   --  ' if np.isnan(row[k]) else f'{row[k]:7.1f}'
        print(f'{NICE[c]:18s}{f("target"):>9s}{f("atk"):>9s}{f("ev"):>9s}{f("cold"):>9s}')

    # timeline of the target line: fraction hot per 0.25 s bucket
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.2, 2.6),
                                   gridspec_kw={'width_ratios': [1, 1.1]})
    names = [c for c in CASES if c in means]
    x = np.arange(len(names))
    ax1.bar(x - 0.2, [means[c]['target'] for c in names], 0.38,
            color='#2c6fbb', label='target line')
    ax1.bar(x + 0.2, [means[c]['ev'] if not np.isnan(means[c]['ev']) else 0 for c in names],
            0.38, color='#d17a22', label='eviction set')
    ax1.set_xticks(x)
    ax1.set_xticklabels([NICE[c] for c in names], rotation=25, ha='right', fontsize=6.5)
    ax1.set_ylabel('hot (%)'); ax1.set_ylim(0, 105)
    ax1.yaxis.grid(True, ls=':', color='0.88'); ax1.set_axisbelow(True)
    ax1.legend(fontsize=6.5, loc='upper right')
    ax1.set_title('(a) line-level occupancy', fontsize=7.5)

    for c in names:
        v = data[c].get('target', [])
        if not v:
            continue
        t = np.array([x[0] for x in v]); h = np.array([x[1] for x in v], float)
        edges = np.arange(2.0, 4.75, 0.25)
        frac = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            m = (t >= lo) & (t < hi)
            frac.append(100 * h[m].mean() if m.any() else np.nan)
        ax2.plot(edges[:-1] + 0.125, frac, marker='o', ms=2.5, lw=1.1, label=NICE[c])
    ax2.set_xlabel('time (s)'); ax2.set_ylabel('target hot (%)')
    ax2.set_ylim(-5, 105)
    ax2.yaxis.grid(True, ls=':', color='0.88'); ax2.set_axisbelow(True)
    ax2.legend(fontsize=6, loc='upper right')
    ax2.set_title('(b) target line over time', fontsize=7.5)

    fig.tight_layout()
    out = BASE / 'figs/sc_hotspot_zh.png'
    fig.savefig(out, bbox_inches='tight', pad_inches=0.06)
    fig.savefig(out.with_suffix('.pdf'), bbox_inches='tight', pad_inches=0.06)
    print('\nwrote', out)


if __name__ == '__main__':
    main()
