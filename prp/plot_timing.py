#!/usr/bin/env python3.8
"""画「候选集大小 vs 剪枝轮数」，对应论文 timing.png。

用法: plot_timing.py results/prp.csv results/timing.png
"""
import csv, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

CSV = sys.argv[1] if len(sys.argv) > 1 else 'results/prp.csv'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'results/timing.png'


def main():
    data = {}
    for row in csv.DictReader(open(CSV)):
        data.setdefault(row['algo'], []).append(
            (int(row['round']), int(row['candidate_size']), row['note']))

    fig, ax = plt.subplots(figsize=(9.0, 5.2))
    colors = {'PRP': '#1f77b4', 'Probe+Prune': '#d62728'}
    for algo, rows in data.items():
        xs = [r for r, s, n in rows]
        ys = [s for r, s, n in rows]
        ax.plot(xs, ys, '-o', ms=2.5, lw=2.0 if algo == 'PRP' else 1.4,
                color=colors.get(algo, 'k'), label='%s (final %d, %d rounds)'
                % (algo, ys[-1], xs[-1]))
        for i in range(1, len(ys)):
            if ys[i] > ys[i - 1]:
                ax.annotate('', xy=(xs[i], ys[i]), xytext=(xs[i - 1], ys[i - 1]),
                            arrowprops=dict(arrowstyle='->', color='0.6', lw=0.8))

    ax.set_xlabel('pruning round', fontsize=11)
    ax.set_ylabel('candidate set size', fontsize=11)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=9, loc='upper right')
    ax.set_title('MES pruning: PRP vs Probe+Prune (Broadwell-EP, PCIe-DMA prober)',
                 fontsize=10.5)
    fig.tight_layout()
    fig.savefig(OUT, dpi=160)
    print('wrote', OUT)


if __name__ == '__main__':
    main()
