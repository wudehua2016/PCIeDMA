#!/usr/bin/env python3.8
"""对照组图：同一批里"命中 B4"与"不命中 B4"的曲线对比。

用法: plot_fig3_control.py <csv> <out.png> [hit_idx]
CSV 需含第 7 列 cond（1=命中，0=对照）；由 mes_repro_fig3.py --control 2 产生。
"""
import collections, random, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

CSV = sys.argv[1] if len(sys.argv) > 1 else '/home/riscv/PCIeDMA/results/fig3_control.csv'
OUT = sys.argv[2] if len(sys.argv) > 2 else '/home/riscv/PCIeDMA/results/fig3_control.png'
HIT = int(sys.argv[3]) if len(sys.argv) > 3 else 4
BOOT = 300


def load(path):
    per = collections.defaultdict(list)          # (idx, cond) -> [(N, hit)]
    ntr = collections.Counter()                  # (N, cond) -> 试验数
    for ln in open(path):
        if ln.startswith('#'):
            continue
        p = ln.strip().split(',')
        if len(p) < 7 or not p[0].isdigit():
            continue
        N, idx, h, cond = int(p[1]), int(p[2]), int(p[5]), int(p[6])
        if idx < 0:
            continue
        per[(idx, cond)].append((N, h))
        ntr[(N, cond)] += 1
    T = {}
    for cond in (0, 1):
        v = [n for (N, c), n in ntr.items() if c == cond]   # n = 该 (N,cond) 的行数
        T[cond] = (max(v) // len({i for (i, c) in per if c == cond})) if v else 1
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
    NMAX = max(N for k in per for N, _ in per[k])
    fig, ax = plt.subplots(figsize=(9.6, 5.6))

    # 全部 14 条：对照组（不命中）用细线，命中组只有 B4 一条用粗线
    cmap = plt.get_cmap('tab20')
    stats = {}
    for i in range(max(k for k, _ in per) + 1):
        key = (i, 0)
        if key not in per:
            continue
        c = collections.Counter()
        for N, h in per[key]:
            c[N] += h
        ks = sorted(c)
        is_tgt = (i == HIT)
        ax.plot(ks, [100.0 * c[k] / T[0] for k in ks], '-',
                lw=2.4 if is_tgt else 1.2,
                color='#7f7f7f' if is_tgt else cmap(i % 20),
                alpha=0.95 if is_tgt else 0.85,
                zorder=4 if is_tgt else 2,
                label=(r'$B_{%d}$ (control)' % i) if is_tgt else (r'$B_{%d}$' % i))
        m, lo, hi = boot(per[key], T[0])
        stats[key] = (m, lo, hi)
        if m is not None and lo is not None:
            ax.errorbar([m], [50], xerr=[[m - lo], [hi - m]], fmt='o', ms=3,
                        color='#7f7f7f' if is_tgt else cmap(i % 20),
                        alpha=0.9, capsize=2, lw=1.0)

    key_hit = (HIT, 1)
    if key_hit in per:
        c = collections.Counter()
        for N, h in per[key_hit]:
            c[N] += h
        ks = sorted(c)
        ax.plot(ks, [100.0 * c[k] / T[1] for k in ks], '-', color='#d62728',
                lw=3.0, zorder=6, label=r'$B_{%d}$ + 1 extra hit' % HIT)
        m, lo, hi = boot(per[key_hit], T[1])
        stats[key_hit] = (m, lo, hi)
        if m is not None and lo is not None:
            ax.errorbar([m], [50], xerr=[[m - lo], [hi - m]], fmt='o', ms=4.5,
                        color='#d62728', capsize=3, lw=1.6, zorder=7)

    ax.axhline(50, color='0.6', ls=':', lw=1)
    ax.set_xlabel('# of fresh blocks', fontsize=11)
    ax.set_ylabel('% resident', fontsize=11)
    ax.set_ylim(-2, 102)
    ax.set_xlim(-0.5, NMAX + 1)
    ax.set_xticks(range(0, NMAX + 1, 2))
    ax.grid(alpha=0.25)
    ax.legend(ncol=7, fontsize=7.5, loc='upper right', frameon=False,
              handlelength=1.5, columnspacing=0.8)

    def fx(v):
        return '>%d' % NMAX if v is None else '%.2f' % v

    m0 = stats.get((HIT, 0), (None,))[0]
    m1 = stats.get((HIT, 1), (None,))[0]
    d = (m1 - m0) if (m0 is not None and m1 is not None) else None
    ax.text(0.02, 0.55,
            '50%% crossing (bootstrap 95%% CI)\n'
            'no hit : %s\none hit: %s %s\nshift  : %s'
            % (fx(m0),
               fx(m1),
               ('[%.2f, %.2f]' % (stats[(HIT, 1)][1], stats[(HIT, 1)][2]))
               if stats.get((HIT, 1), (None, None, None))[1] is not None else '',
               ('%+.2f' % d) if d is not None else 'n/a'),
            fontsize=8.5, transform=ax.transAxes,
            bbox=dict(fc='white', ec='0.8', alpha=0.93, pad=4))

    ax.set_title('Control experiment: same batch, with and without one extra hit on $B_{%d}$\n'
                 'fill %d ways, up to %d fresh blocks, interleaved per trial'
                 % (HIT, max(i for (i, _) in per) + 1 if per else 0, NMAX), fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT, dpi=160)
    print('wrote', OUT)
    print('crossings: %s' % {k: (round(v[0], 2) if v[0] else '>%d' % NMAX) for k, v in stats.items()})


if __name__ == '__main__':
    main()
