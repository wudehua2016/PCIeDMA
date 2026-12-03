#!/usr/bin/env python3.8
"""对比"命中发生在填充的不同阶段"对 B4 生存曲线的影响。"""
import collections, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

RES = '/home/riscv/PCIeDMA/results'
SERIES = [
    ('no hit',            '%s/hit_after_none.csv' % RES,        '#7f7f7f', '-'),
    ('hit at occupancy 6', '%s/hit_after6.csv' % RES,           '#2ca02c', '-'),
    ('hit at occupancy 8', '%s/hit_after8.csv' % RES,           '#ff7f0e', '-'),
    ('hit at occupancy 14 (after fill)', '%s/fig3_settle.csv' % RES, '#d62728', '-'),
]


def curve(path, idx):
    c = collections.Counter(); n = collections.Counter()
    for ln in open(path):
        if ln.startswith('#'):
            continue
        p = ln.strip().split(',')
        if len(p) == 6 and int(p[2]) == idx:
            c[int(p[1])] += int(p[5]); n[int(p[1])] += 1
    ks = sorted(c)
    return ks, [c[k] / n[k] for k in ks]


def main():
    fig, ax = plt.subplots(figsize=(8.6, 5.0))
    for label, path, col, mk in SERIES:
        try:
            ks, ys = curve(path, 4)
        except FileNotFoundError:
            continue
        ax.plot(ks, [100 * y for y in ys], mk, color=col, lw=2.2, ms=4, label=label)

    # 同批对照（hit@6 那批的邻居）
    for idx, col, lab in ((3, '#8c564b', 'B3 / B5 (no extra hit)'), (5, '#8c564b', None)):
        ks, ys = curve('%s/hit_after6.csv' % RES, idx)
        ax.plot(ks, [100 * y for y in ys], '--', color=col, lw=1.1, alpha=0.7,
                label=lab)

    ax.axhline(50, color='0.6', ls=':', lw=1)
    ax.set_xlabel('# of fresh blocks after the fill', fontsize=11)
    ax.set_ylabel('% resident (B4)', fontsize=11)
    ax.set_ylim(-2, 102)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=8.5, loc='lower left')
    ax.set_title('Effect of *when* the extra hit happens\n'
                 '(fill 14 ways; B4 is the 5th line; 200 trials/point)', fontsize=10.5)
    fig.tight_layout()
    out = '%s/hit_positions.png' % RES
    fig.savefig(out, dpi=160)
    print('wrote', out)


if __name__ == '__main__':
    main()
