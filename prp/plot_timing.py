#!/usr/bin/env python3.8
"""画「候选集大小 vs 剪枝轮数」，对应论文 timing.png。

样式要点：
  · 只画"被接受"的集合大小（阶梯线），被拒绝的尝试用浅灰竖线表示
  · 加 MES 参考线（相联度）
  · 末端标注最终值与所需轮数
"""
import csv, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

CSV = sys.argv[1] if len(sys.argv) > 1 else 'results/prp.csv'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'results/timing.png'
MES_REF = 20


def load(path):
    d = {}
    for row in csv.DictReader(open(path)):
        acc = int(row.get('accepted') or row['candidate_size'])
        d.setdefault(row['algo'], []).append(
            (int(row['round']), int(row['candidate_size']), acc, row['note']))
    return d


def main():
    data = load(CSV)
    style = {
        'PRP':          dict(color='#1f77b4', lw=2.4, label='PRP (batch + rollback)'),
        'Probe+Prune':  dict(color='#d62728', lw=1.8, label='Probe+Prune (baseline)'),
    }

    fig, ax = plt.subplots(figsize=(9.4, 5.4))
    for algo, rows in data.items():
        st = style.get(algo, dict(color='k', lw=2, label=algo))
        xs = [r for r, s, a, n in rows]
        acc = [a for r, s, a, n in rows]
        # 被拒绝的尝试：浅灰竖线（保留"回滚"信息但不抢戏）
        for r, s, a, n in rows:
            if s != a:
                ax.plot([r, r], [min(s, a), max(s, a)], color='0.72', lw=1.0,
                        solid_capstyle='butt', zorder=1)
        ax.plot(xs, acc, drawstyle='steps-post', color=st['color'], lw=st['lw'],
                label=st['label'], zorder=3)

        # 末端标注
        x_end, y_end = xs[-1], acc[-1]
        rounds = max(xs)
        ax.plot([x_end], [y_end], 'o', ms=5, color=st['color'], zorder=4)
        short = {'PRP': 'PRP', 'Probe+Prune': 'baseline'}.get(algo, algo)
        ha = 'right' if x_end > 0.75 * max(r for rows in data.values() for r, _, _, _ in rows) else 'left'
        ax.annotate('%s: %d rounds' % (short, rounds),
                    (x_end, y_end), xytext=(-8 if ha == 'right' else 8, 8),
                    textcoords='offset points', ha=ha,
                    fontsize=9, color=st['color'], fontweight='bold')

    ax.axhline(MES_REF, color='0.35', ls='--', lw=1.0, zorder=0)
    ax.text(0.985, 0.03, 'MES = associativity (%d ways)' % MES_REF,
            transform=ax.transAxes, ha='right', va='bottom',
            fontsize=8.5, color='0.35')

    ax.set_xlabel('pruning round', fontsize=11)
    ax.set_ylabel('candidate set size', fontsize=11)
    ax.set_ylim(0, max(a for rows in data.values() for _, _, a, _ in rows) * 1.08)
    ax.set_xlim(-1, max(r for rows in data.values() for r, _, _, _ in rows) + 10)
    ax.grid(alpha=0.2)
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    ax.legend(loc='upper right', fontsize=9, frameon=False,
              handlelength=1.8, borderaxespad=0.6)

    n0 = max(a for rows in data.values() for _, _, a, _ in rows)
    rnd = {a: max(r for r, _, _, _ in rows) for a, rows in data.items()}
    title = ('MES pruning on Broadwell-EP (%d candidates, PCIe-DMA prober)\n'
             % n0)
    if 'PRP' in rnd and 'Probe+Prune' in rnd:
        title += 'PRP: %d rounds   vs   Probe+Prune: %d rounds  (both reach %d)' % (
            rnd['PRP'], rnd['Probe+Prune'],
            [a for r, s, a, n in data['PRP']][-1])
    ax.set_title(title, fontsize=10.5)
    fig.tight_layout()
    fig.savefig(OUT, dpi=170)
    print('wrote', OUT)


if __name__ == '__main__':
    main()
