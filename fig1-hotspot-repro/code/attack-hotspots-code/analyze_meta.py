#!/usr/bin/env python3
"""Analyse the oracle-free metadata-probe experiment (data/meta1_*)."""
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

GROUPS = {
    'alloc':      ('malloc', 'free', 'int_malloc', 'int_free'),
    'text':       ('bin_text',),
    'arena_fast': ('afast',),
    'arena_top':  ('atop',),
    'arena_lrem': ('alastrem',),
    'arena_bin':  ('abin',),
    'tc_cnt':     ('tccnt',),
    'tc_ent':     ('tcent',),
    'heaptop':    ('htop',),
    'cold':       ('cold_',),
}
CASES = ['tcache', 'fastbin', 'unlink', 'spirit', 'largebin',
         'benign', 'benign_fb', 'idle', 'stack01', 'stack02']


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
    return {g: hr(S, pre) for g, pre in GROUPS.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--prefix', default='meta1')
    args = ap.parse_args()

    runs = defaultdict(list)
    for c in CASES:
        for p in sorted(BASE.joinpath('data').glob(f'{args.prefix}_{c}_[0-9]*.csv')):
            runs[c].append(feats(p))

    gs = list(GROUPS)
    print(f'per-case mean hot ratio (%), window {T0}-{T1}s, delta>={DELTA}\n')
    head = 'case'.ljust(11) + ''.join(f'{g:>11s}' for g in gs)
    print(head)
    print('-' * len(head))
    means = {}
    for c in CASES:
        if not runs[c]:
            continue
        m = {g: 100 * statistics.mean(f[g] for f in runs[c]) for g in gs}
        means[c] = m
        print(c.ljust(11) + ''.join(f'{m[g]:11.1f}' for g in gs))

    def pair(a, b, g):
        if a in means and b in means:
            return f'{g}: {a} {means[a][g]:.1f}%  vs  {b} {means[b][g]:.1f}%  (delta {means[a][g]-means[b][g]:+.1f})'
        return ''

    print('\nkey contrasts')
    for g in ('arena_fast', 'tc_cnt', 'tc_ent', 'alloc', 'heaptop'):
        print(' ', pair('fastbin', 'benign_fb', g))
    for g in ('arena_fast', 'tc_cnt', 'tc_ent', 'alloc'):
        print(' ', pair('tcache', 'benign', g))
    print(' ', pair('stack01', 'idle', 'alloc'))

    # per-run spread for the most interesting groups
    print('\nper-run spread (min..max %)')
    for c in CASES:
        if not runs[c]:
            continue
        for g in ('alloc', 'tc_cnt', 'tc_ent', 'arena_fast'):
            v = [100 * f[g] for f in runs[c]]
            print(f'  {c:10s} {g:11s} {min(v):5.1f} .. {max(v):5.1f}')

    # ---------------- figure ----------------
    plt.rcParams.update({'font.size': 7, 'axes.spines.right': False,
                         'axes.spines.top': False, 'savefig.dpi': 300})
    show = [g for g in gs if g != 'cold']
    M = np.array([[means.get(c, {}).get(g, 0) for g in show] for c in CASES if c in means])
    names = [c for c in CASES if c in means]
    fig, ax = plt.subplots(figsize=(7.0, 3.4))
    im = ax.imshow(M, cmap='Blues', vmin=0, vmax=100, aspect='auto')
    ax.set_xticks(range(len(show)))
    ax.set_xticklabels(show, rotation=35, ha='right', fontsize=6.5)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=6.8)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            ax.text(j, i, f'{M[i, j]:.0f}', ha='center', va='center', fontsize=5.4,
                    color='white' if M[i, j] > 55 else 'black')
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    fig.colorbar(im, ax=ax, fraction=0.025, pad=0.01, label='hot lines (%)')
    fig.tight_layout()
    out = BASE / 'figs/meta_probe_zh.png'
    fig.savefig(out, bbox_inches='tight', pad_inches=0.06)
    fig.savefig(out.with_suffix('.pdf'), bbox_inches='tight', pad_inches=0.06)
    print('\nwrote', out)


if __name__ == '__main__':
    main()
