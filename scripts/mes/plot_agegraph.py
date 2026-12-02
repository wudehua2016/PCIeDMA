#!/usr/bin/env python3.8
"""把 mes_agegraph.py 的 CSV 画成年龄图（三张：年龄曲线 / 命中提升 / 占用饱和）。"""
import csv, os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

RES = '/home/riscv/PCIeDMA/results'


def load(path):
    if not os.path.exists(path):
        return None
    d = {}
    for row in csv.DictReader(l for l in open(path) if not l.startswith('#')):
        if not row.get('k') or row['hit'] == '':
            continue
        d.setdefault(int(row['k']), []).append(int(row['hit']))
    return {k: (sum(v), len(v)) for k, v in d.items()}


def load_occ(path):
    occ, tmiss = [], []
    for ln in open(path):
        if ln.startswith('#') or ln.startswith('k,'):
            continue
        p = ln.strip().split(',')
        occ.append((int(p[0]), float(p[1])))
        tmiss.append((int(p[0]), int(p[2]) / int(p[3])))
    return occ, tmiss


def wilson(h, n, z=1.96):
    p = h / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return max(0, (c - r) / d), min(1, (c + r) / d)


def draw_curve(ax, d, label, color, marker='o'):
    ks = sorted(d)
    p = [d[k][0] / d[k][1] for k in ks]
    ax.plot(ks, p, marker + '-', color=color, label=label, lw=1.8, ms=4.5)
    ax.fill_between(ks, [wilson(*d[k])[0] for k in ks],
                    [wilson(*d[k])[1] for k in ks], color=color, alpha=0.15, lw=0)
    return ks, p


def crossing(ks, p, level=0.5):
    for i in range(1, len(ks)):
        if p[i - 1] >= level > p[i]:
            return ks[i - 1] + (p[i - 1] - level) / (p[i - 1] - p[i]) * (ks[i] - ks[i - 1])
    return None


def main():
    age = load('%s/agegraph_age.csv' % RES)
    promo = {r: load('%s/agegraph_promo_r%d.csv' % (RES, r)) for r in range(4)}
    promo = {r: d for r, d in promo.items() if d}

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17, 4.9))

    # ---- A: 插入年龄曲线 ----
    if age:
        ks, p = draw_curve(ax1, age, 'T inserted, no prior hit', '#1f77b4')
        x = crossing(ks, p)
        if x:
            ax1.axvline(x, color='crimson', ls=':', lw=1.3)
            ax1.annotate('50%% at k=%.1f' % x, (x + 0.25, 0.52), color='crimson', fontsize=9)
        ax1.set_title('A. Insertion-age curve\n(survival vs subsequent insertions)', fontsize=10)
        ax1.set_xlabel('k = single-pass insertions after T', fontsize=9.5)
        ax1.set_ylabel('P(T still in LLC)', fontsize=9.5)
        ax1.legend(loc='lower left', fontsize=8.5)
        ax1.text(0.97, 0.95, 'per-trial refs: hit 94-96 / miss 98-101 cyc',
                 fontsize=7.5, color='0.4', ha='right', va='top', transform=ax1.transAxes)

    # ---- B: 命中提升 ----
    if promo:
        colors = {0: '#1f77b4', 1: '#2ca02c', 2: '#ff7f0e', 3: '#d62728'}
        ax2.axvline(15.5, color='#1f77b4', ls='--', lw=0.9, alpha=0.5)
        for r in sorted(promo):
            ks, p = draw_curve(ax2, promo[r], 'r = %d' % r, colors[r], 'os^D'[r])
            x = crossing(ks, p)
            if x:
                ax2.axvline(x, color=colors[r], ls=':', lw=1.1, alpha=0.8)
                ax2.text(x, 0.06 + 0.055 * r, '%.1f' % x, color=colors[r],
                         fontsize=8, rotation=90, ha='right')
        ax2.set_title('B. Hit-promotion curves\n(r = hits on T before the flood)', fontsize=10)
        ax2.set_xlabel('k = insertions after the promotion hits', fontsize=9.5)
        ax2.set_ylabel('P(T still in LLC)', fontsize=9.5)
        ax2.legend(title='promotion', loc='lower left', fontsize=8.5, title_fontsize=8)

    # ---- C: 占用饱和 + T 缺失 ----
    occf = '%s/agegraph_occupancy.csv' % RES
    if os.path.exists(occf):
        occ, tmiss = load_occ(occf)
        ax3.plot([x for x, _ in occ], [y for _, y in occ], 'o-', color='#6a3d9a',
                 lw=1.8, ms=4.5, label='lines resident in the set')
        ax3.axhline(20, color='0.5', ls='--', lw=1, label='20 ways (spec)')
        ax3.set_xlabel('k = insertions after T', fontsize=9.5)
        ax3.set_ylabel('resident lines (of 21 candidates)', fontsize=9.5, color='#6a3d9a')
        ax3.set_ylim(0, 21)
        ax3b = ax3.twinx()
        ax3b.bar([x for x, _ in tmiss], [y for _, y in tmiss], width=0.9,
                 color='#d62728', alpha=0.24, label='T missing (fraction)')
        ax3b.set_ylabel('P(T evicted)', fontsize=9.5, color='#d62728')
        ax3b.set_ylim(0, 1.05)
        ax3.set_title('C. Occupancy saturation\n(set holds ~13-15 of 21)', fontsize=10)
        h1, l1 = ax3.get_legend_handles_labels()
        h2, l2 = ax3b.get_legend_handles_labels()
        ax3.legend(h1 + h2, l1 + l2, loc='upper left', fontsize=8)

    for ax in (ax1, ax2):
        ax.set_ylim(-0.03, 1.03)
        ax.grid(alpha=0.3)
    ax3.grid(alpha=0.25)

    fig.suptitle('Broadwell-EP L3 replacement: age graph measured with PCIe DMA (single-shot, per-trial references)',
                 fontsize=12)
    fig.tight_layout(rect=[0, 0, 1, 0.93])
    out = '%s/agegraph.png' % RES
    fig.savefig(out, dpi=150)
    print('wrote', out)


if __name__ == '__main__':
    main()
