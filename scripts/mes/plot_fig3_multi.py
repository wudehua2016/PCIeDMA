#!/usr/bin/env python3.8
"""多命中版 Fig.3 图：左=全部曲线（命中行加粗），右=各行 50% 交点（>20 用箭头标出）。"""
import collections, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

CSV = sys.argv[1]
OUT = sys.argv[2]
HITS = [int(x) for x in sys.argv[3].split(',')] if len(sys.argv) > 3 else [4]


def load(path):
    per = collections.defaultdict(list)
    n = collections.Counter()
    for ln in open(path):
        if ln.startswith('#'):
            continue
        p = ln.strip().split(',')
        if len(p) != 6 or int(p[2]) < 0:
            continue
        per[int(p[2])].append((int(p[1]), int(p[5])))
        n[int(p[1])] += 1
    T = max(n.values()) // len(per) if per else 1
    return per, T


def cross(sample, T):
    c = collections.Counter()
    for N, h in sample:
        c[N] += h
    ks = sorted(c)
    p = [c[k] / T for k in ks]
    for i in range(1, len(ks)):
        if p[i - 1] >= 0.5 > p[i]:
            return ks[i - 1] + (p[i - 1] - 0.5) / (p[i - 1] - p[i])
    return None


def main():
    per, T = load(CSV)
    nmax = max(N for i in per for N, _ in per[i])
    cmap = plt.get_cmap('tab20')
    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(13.8, 5.2),
                                  gridspec_kw=dict(width_ratios=[1.45, 1]))

    cross_val = {}
    for i in sorted(per):
        c = collections.Counter()
        for N, h in per[i]:
            c[N] += h
        ks = sorted(c)
        y = [100.0 * c[k] / T for k in ks]
        is_hit = i in HITS
        ax.plot(ks, y, '-o' if is_hit else '-', ms=3 if is_hit else 0,
                lw=2.8 if is_hit else 1.2, color=cmap(i % 20),
                alpha=1.0 if is_hit else 0.8, zorder=5 if is_hit else 2,
                label=r'$B_{%d}$%s' % (i, '*' if is_hit else ''))
        cross_val[i] = cross(per[i], T)

    ax.set_xlabel('# of fresh blocks', fontsize=11)
    ax.set_ylabel('% resident (L3 hits)', fontsize=11)
    ax.set_ylim(-2, 102)
    ax.set_xticks(range(0, nmax + 1, 2))
    ax.axhline(50, color='0.6', ls=':', lw=1)
    ax.grid(alpha=0.25)
    ax.legend(ncol=7, fontsize=8, loc='upper right', frameon=False, handlelength=1.5)
    ax.set_title('fill 14 ways, extra hit on %s, %d trials/point'
                 % (', '.join('B%d' % h for h in HITS), T), fontsize=10)

    # 右图：每行的 50% 交点
    order = sorted(per)
    for i in order:
        v = cross_val[i]
        is_hit = i in HITS
        x = nmax + 0.6 if v is None else v
        ax2.plot([x], [i], 'o', ms=8 if is_hit else 5,
                 color=cmap(i % 20), zorder=4 if is_hit else 2)
        if v is None:
            ax2.annotate('> %d' % nmax, (x, i), xytext=(6, 0), textcoords='offset points',
                         fontsize=7.5, color=cmap(i % 20), va='center')
    ax2.axvline(nmax, color='0.75', ls=':', lw=1)
    ax2.set_yticks(order)
    ax2.set_yticklabels([r'$B_{%d}$' % i for i in order], fontsize=9)
    ax2.invert_yaxis()
    ax2.set_xlim(0, nmax + 2.2)
    ax2.set_xlabel('50% crossing (# fresh blocks)', fontsize=10)
    ax2.grid(alpha=0.25, axis='x')
    ax2.set_title('crossing per line (hit lines marked *)', fontsize=10)

    fig.suptitle('Broadwell-EP L3 age graph, 3 hits at once: '
                 r'$\langle$clflush$\rangle$ $B_0 \ldots B_{13}$ then %s'
                 % ', '.join('$B_{%d}$' % h for h in HITS) + '\n'
                 'settle %s cycles between fill and hits' % sys.argv[4] if len(sys.argv) > 4 else '',
                 fontsize=10.5)
    fig.tight_layout(rect=[0, 0, 1, 0.9])
    fig.savefig(OUT, dpi=160)
    print('wrote', OUT)
    print('crossings:', {i: (round(cross_val[i], 2) if cross_val[i] else '>%d' % nmax) for i in order})


if __name__ == '__main__':
    main()
