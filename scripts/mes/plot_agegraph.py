#!/usr/bin/env python3.8
"""把 mes_agegraph.py 的 CSV 画成年龄图（三张：年龄曲线 / 命中提升 / 占用饱和）。

数据来源：
  A  results/agegraph_age.csv          --phase age   (每试验一行: k,rttT,rttC,rttF,hit)
  B  results/sharp24/agegraph_sharp_r*.csv  --phase sharp (同批次交错: k,hits,n)
  C  results/agegraph_occupancy.csv    --phase occ   (k,resident_median,T_missing,N)
"""
import csv, os
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

RES = '/home/riscv/PCIeDMA/results'


def load_trials(path):
    """每试验一行的 CSV → {k: (hits, n)}"""
    if not os.path.exists(path):
        return None
    d = {}
    for row in csv.DictReader(l for l in open(path) if not l.startswith('#')):
        if not row.get('k') or row['hit'] == '':
            continue
        d.setdefault(int(row['k']), []).append(int(row['hit']))
    return {k: (sum(v), len(v)) for k, v in d.items()}


def load_hits(path):
    """聚合好的 CSV（k,hits,n）→ {k: (hits, n)}"""
    if not os.path.exists(path):
        return None
    d = {}
    for ln in open(path):
        if ln.startswith('#') or ln.startswith('k,'):
            continue
        p = ln.strip().split(',')
        if len(p) == 3:
            d[int(p[0])] = (int(p[1]), int(p[2]))
    return d or None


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
    age = load_trials('%s/agegraph_age.csv' % RES)
    sharp = {r: load_hits('%s/sharp40/agegraph_sharp_r%d.csv' % (RES, r)) for r in range(4)}
    sharp = {r: d for r, d in sharp.items() if d}
    if not sharp:  # 回退到旧的 promo CSV
        sharp = {r: load_trials('%s/agegraph_promo_r%d.csv' % (RES, r)) for r in range(4)}
        sharp = {r: d for r, d in sharp.items() if d}
        sharp_src = 'promo, older batch'
    else:
        sharp_src = 'same batch, interleaved'

    fig, (ax1, ax2, ax3) = plt.subplots(1, 3, figsize=(17.5, 5.0))

    # ---- A: 插入年龄曲线（k 到 40）----
    if age:
        ks, p = draw_curve(ax1, age, 'T inserted, no prior hit', '#1f77b4')
        x = crossing(ks, p)
        if x:
            ax1.axvline(x, color='crimson', ls=':', lw=1.3)
            ax1.annotate('50%% at k=%.1f' % x, (x + 0.6, 0.55), color='crimson', fontsize=9)
        ax1.axvline(20, color='0.45', ls='--', lw=1.0, alpha=0.8)
        ax1.annotate('k=20: pool wraps\n(insertions reuse lines)', (20.6, 0.62),
                     color='0.35', fontsize=7.5, va='bottom')
        ax1.set_xlim(-0.5, max(ks) + 1)
        ax1.set_title('A. Insertion-age curve, k up to %d\n(survival vs subsequent insertions)' % max(ks),
                      fontsize=10)
        ax1.set_xlabel('k = insertion events after T', fontsize=9.5)
        ax1.set_ylabel('P(T still in LLC)', fontsize=9.5)
        ax1.legend(loc='lower left', fontsize=8.5)
        ax1.text(0.97, 0.95, 'per-trial refs: hit 94-96 / miss 98-101 cyc',
                 fontsize=7.5, color='0.4', ha='right', va='top', transform=ax1.transAxes)

    # ---- B: 命中提升（同批次）----
    if sharp:
        colors = {0: '#1f77b4', 1: '#2ca02c', 2: '#ff7f0e', 3: '#d62728'}
        xs = {}
        for r in sorted(sharp):
            ks, p = draw_curve(ax2, sharp[r], 'r = %d' % r, colors[r], 'os^D'[r])
            x = crossing(ks, p)
            xs[r] = x
            if x:
                ax2.axvline(x, color=colors[r], ls=':', lw=1.0, alpha=0.75)
        if all(v is not None for v in xs.values()):
            txt = '50%% crossings: ' + ' / '.join('%.1f' % xs[r] for r in sorted(xs))
            txt += '\n(shift vs r=0: %s)' % ', '.join(
                '%+.2f' % (xs[r] - xs[0]) for r in (1, 2, 3))
            ax2.text(0.97, 0.62, txt, fontsize=8, ha='right', va='top',
                     transform=ax2.transAxes,
                     bbox=dict(fc='white', ec='0.8', alpha=0.9, pad=3))
        allk = sorted(sharp[0])
        ax2.set_xlim(-0.5, max(allk) + 1)
        ax2.set_title('B. Hit-promotion curves\n(r = hits on T before the flood; %s)' % sharp_src,
                      fontsize=10)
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
        ax3.set_xlim(-0.5, max(x for x, _ in occ) + 1)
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
    fig.tight_layout(rect=[0, 0, 1, 0.92])
    out = '%s/agegraph.png' % RES
    fig.savefig(out, dpi=150)
    print('wrote', out)
    if age:
        print('A: k=%d..%d, 50%% at %s' % (min(age), max(age),
                                          ('%.2f' % crossing(sorted(age), [age[k][0] / age[k][1] for k in sorted(age)]))))


if __name__ == '__main__':
    main()
