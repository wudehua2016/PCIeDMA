#!/usr/bin/env python3.8
"""按 Abel & Reineke Fig.3 的版式画本机复现图（单面板，含交点 bootstrap CI）。

用法: plot_fig3.py <csv> <out.png> [hit_idx]
"""
import collections, random, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

CSV = sys.argv[1] if len(sys.argv) > 1 else '/home/riscv/PCIeDMA/results/fig3_settle.csv'
OUT = sys.argv[2] if len(sys.argv) > 2 else '/home/riscv/PCIeDMA/results/fig3_repro.png'
HIT = int(sys.argv[3]) if len(sys.argv) > 3 else 4
BOOT = 300


def load(path):
    per = collections.defaultdict(list)
    ntrial = collections.Counter()
    for ln in open(path):
        if ln.startswith('#'):
            continue
        p = ln.strip().split(',')
        if len(p) < 6 or not p[0].isdigit():
            continue
        N, idx, h = int(p[1]), int(p[2]), int(p[5])
        if idx < 0:
            continue
        per[idx].append((N, h))
        ntrial[N] += 1
    T = (max(ntrial.values()) // len(per)) if ntrial else 1
    return per, T


def crossing(sample, T):
    c = collections.Counter()
    for N, h in sample:
        c[N] += h
    ks = sorted(c)
    if not ks:
        return None
    p = [c[k] / T for k in ks]
    for i in range(1, len(ks)):
        if p[i - 1] >= 0.5 > p[i]:
            return ks[i - 1] + (p[i - 1] - 0.5) / (p[i - 1] - p[i])
    return None


def boot(sample, T):
    m = crossing(sample, T)
    vals = []
    for _ in range(BOOT):
        s = [random.choice(sample) for _ in sample]
        v = crossing(s, T)
        if v is not None:
            vals.append(v)
    if not vals:
        return m, None, None
    vals.sort()
    return m, vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals))]


def main():
    per, T = load(CSV)
    n = len(per)
    NMAX = max(N for i in per for N, _ in per[i])
    cmap = plt.get_cmap('tab20')
    fig, ax = plt.subplots(figsize=(9.6, 5.6))

    stats = {}
    for i in sorted(per):
        c = collections.Counter()
        for N, h in per[i]:
            c[N] += h
        ks = sorted(c)
        is_hit = (i == HIT)
        col = cmap(i % 20)
        ax.plot(ks, [100.0 * c[k] / T for k in ks], '-',
                lw=2.8 if is_hit else 1.3, color=col,
                alpha=1.0 if is_hit else 0.85, zorder=5 if is_hit else 2,
                label=r'$B_{%d}$' % i)
        m, lo, hi = boot(per[i], T)
        stats[i] = (m, lo, hi)
        if m is not None and lo is not None:
            ax.errorbar([m], [50], xerr=[[m - lo], [hi - m]], fmt='o', ms=3.2,
                        color=col, alpha=0.9, capsize=2, lw=1.2, zorder=6)

    ax.set_xlabel('# of fresh blocks', fontsize=11)
    ax.set_ylabel('% resident (L3 hits)', fontsize=11)
    ax.set_ylim(-2, 102)
    ax.set_xlim(-0.5, NMAX + 1)
    ax.set_xticks(range(0, NMAX + 1, 2))
    ax.axhline(50, color='0.6', ls=':', lw=1, zorder=1)
    ax.grid(alpha=0.25)
    ax.legend(ncol=7, fontsize=8, loc='upper right', frameon=False,
              handlelength=1.6, columnspacing=0.9)

    L, H, R = HIT - 1, HIT, HIT + 1

    def fx(v):
        return '>%d' % NMAX if v is None else '%.2f' % v

    bL, bH, bR = stats[L][0], stats[H][0], stats[R][0]
    if bH is None:
        verdict = 'never crosses (promotion > %d positions)' % NMAX
        ci = '(stays above 50%)'
    else:
        ci = '[%.2f, %.2f]' % (stats[H][1], stats[H][2])
        if stats[H][2] < bR:
            verdict = '+1 position EXCLUDED'
        elif bH > bR:
            verdict = 'promotion EXCEEDS +1 position (B%d>B%d)' % (H, R)
        else:
            verdict = 'consistent with +1 position'

    ax.text(0.02, 0.04,
            '50%% crossing (bootstrap 95%% CI, %d trials/point)\n'
            r'$B_%d$=%.2f   $B_%d$(extra hit)=%s %s   $B_%d$=%.2f'
            '\n$B_%d$ (next line) = %.2f  -> %s'
            % (T, L, bL, H, fx(bH), ci, R, bR, R, bR, verdict),
            fontsize=8, transform=ax.transAxes,
            bbox=dict(fc='white', ec='0.8', alpha=0.93, pad=4))

    ax.set_title('Broadwell-EP (E5-2680 v4) age graph for the acc. seq. '
                 r'$\langle$clflush$\rangle\; B_0 \ldots B_{%d}$ then $B_{%d}$' % (n - 1, HIT)
                 + '\nfill %d of 20 ways, up to %d fresh blocks, %d trials/point'
                 % (n, NMAX, T), fontsize=10.5)
    fig.tight_layout()
    fig.savefig(OUT, dpi=160)
    print('wrote', OUT)
    print('crossings: %s' % {i: (round(stats[i][0], 2) if stats[i][0] else '>%d' % NMAX)
                             for i in sorted(stats)})
    print('B%d = %s | neighbours B%d=%.2f B%d=%.2f'
          % (H, fx(bH), L, bL, R, bR))


if __name__ == '__main__':
    main()
