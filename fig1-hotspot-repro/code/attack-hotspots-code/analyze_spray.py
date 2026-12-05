#!/usr/bin/env python3
"""Hotspot signature of heap spraying, and its comparison with an mmap pool."""
import argparse, csv, statistics
from collections import defaultdict
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

BASE = Path('/home/riscv/paper/20250916-dma/upload')
DELTA = 5
T0, T1 = 2.25, 4.50

G = {
    'alloc': ('malloc', 'free', 'int_malloc', 'int_free'),
    'text':  ('bin_text',),
    'heap':  ('chunk',),
    'cold':  ('cold_',),
}
CASES = ['h1k_256', 'h10k_256', 'h100k_32', 'h10k_4k',
         'm1k_256', 'm10k_4k', 'h10k_hold']
NICE = {
    'h1k_256':  'heap 1k x 256B',
    'h10k_256': 'heap 10k x 256B',
    'h100k_32': 'heap 100k x 32B',
    'h10k_4k':  'heap 10k x 4KB',
    'm1k_256':  'mmap 1k x 256B',
    'm10k_4k':  'mmap 10k x 4KB',
    'h10k_hold':'heap 10k, hold',
}


def load(path):
    br, rt = {}, {}
    for r in csv.DictReader(open(path)):
        k = int(r['round'])
        rt[k] = float(r['time'])
        br.setdefault(k, []).append((r['label'], r['class'], int(r['rtt'])))
    S = []
    for k, s in br.items():
        base = statistics.median([x[2] for x in s if x[1].startswith('cold')])
        for label, cls, rtt in s:
            S.append((rt[k], label, (base - rtt) >= DELTA))
    return S


def hr(S, prefixes):
    v = [s for s in S if T0 <= s[0] < T1 and any(s[1].startswith(p) for p in prefixes)]
    return sum(1 for x in v if x[2]) / len(v) if v else 0.0


def feats(path):
    S = load(path)
    f = {g: hr(S, pre) for g, pre in G.items()}
    f['chunks'] = [hr(S, (f'chunk{k}',)) for k in range(8)]
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', default='spray1')
    ap.add_argument('--data-dir', default=str(BASE / 'data'))
    ap.add_argument('--fig-dir', default=str(BASE / 'figs'))
    args = ap.parse_args()
    data_dir = Path(args.data_dir)
    fig_dir = Path(args.fig_dir)
    fig_dir.mkdir(parents=True, exist_ok=True)

    runs = defaultdict(list)
    for c in CASES:
        for p in sorted(data_dir.glob(f'{args.prefix}_{c}_[0-9]*.csv')):
            runs[c].append(feats(p))

    print('per-case mean (%)\n')
    hdr = f"{'case':22s}{'n':>3s}{'alloc':>8s}{'text':>8s}{'heap':>8s}{'cold':>8s}   label(rule)"
    print(hdr); print('-' * len(hdr))
    means = {}
    for c in CASES:
        if not runs[c]:
            continue
        m = {g: 100 * statistics.mean(f[g] for f in runs[c]) for g in G}
        m['chunks'] = [100 * statistics.mean(f['chunks'][k] for f in runs[c]) for k in range(8)]
        means[c] = m
        a, t = m['alloc'] / 100, m['text'] / 100
        lab = 'idle' if a <= 0.362 and t <= 0.01 else ('stack' if a <= 0.362 else
              ('calloc_path' if t <= 0.236 else 'malloc'))
        print(f"{NICE[c]:22s}{len(runs[c]):>3d}{m['alloc']:>8.1f}{m['text']:>8.1f}"
              f"{m['heap']:>8.1f}{m['cold']:>8.1f}   {lab}")

    print('\nper-chunk hot ratio across the spray (%), chunk0..chunk7')
    for c in CASES:
        if c in means:
            print(f"  {NICE[c]:22s}" + ' '.join(f'{v:5.1f}' for v in means[c]['chunks']))

    print('\nreference (clean6): tcache alloc 96 bin 33 heap 37 | benign 98/41/34 | busy_mmap 0/0/0')

    # ---------------- figure ----------------
    plt.rcParams.update({'font.size': 7, 'axes.spines.right': False,
                         'axes.spines.top': False, 'savefig.dpi': 300})
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.0, 2.7),
                                   gridspec_kw={'width_ratios': [1.15, 1]})

    names = [c for c in CASES if c in means]
    x = np.arange(len(names))
    ax1.bar(x - 0.22, [means[c]['heap'] for c in names], 0.42,
            color='#2c6fbb', label='heap chunk lines')
    ax1.bar(x + 0.22, [means[c]['alloc'] for c in names], 0.42,
            color='#d17a22', label='allocator code lines')
    ax1.set_xticks(x)
    ax1.set_xticklabels([NICE[c] for c in names], rotation=35, ha='right', fontsize=6)
    ax1.set_ylabel('hot lines (%)'); ax1.set_ylim(0, 105)
    ax1.yaxis.grid(True, ls=':', color='0.88'); ax1.set_axisbelow(True)
    ax1.legend(fontsize=6, loc='upper right')
    ax1.set_title('(a) spray signature', fontsize=7.5)

    for i, c in enumerate(names):
        ax2.plot(range(8), means[c]['chunks'], marker='o', ms=2.5, lw=1.0,
                 label=NICE[c])
    ax2.set_xticks(range(8)); ax2.set_xlabel('probe index across spray')
    ax2.set_ylabel('hot (%)'); ax2.set_ylim(0, 105)
    ax2.yaxis.grid(True, ls=':', color='0.88'); ax2.set_axisbelow(True)
    ax2.legend(fontsize=5.4, loc='lower left', ncol=2)
    ax2.set_title('(b) spatial uniformity', fontsize=7.5)

    fig.tight_layout()
    out = fig_dir / 'spray_hotspot_zh.png'
    fig.savefig(out, bbox_inches='tight', pad_inches=0.06)
    fig.savefig(out.with_suffix('.pdf'), bbox_inches='tight', pad_inches=0.06)
    print('\nwrote', out)


if __name__ == '__main__':
    main()
