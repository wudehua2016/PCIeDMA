#!/usr/bin/env python3.8
"""分析 pressure test：DMA 读是否会导致同 set 其它行被驱逐。

输入：results/pressure.csv（run_pressure.py 产出）
输出：results/pressure_summary.txt、results/pressure.png
"""
import argparse, random, statistics, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def load(path):
    rows = []
    for ln in open(path):
        if ln.startswith('#') or not ln[0].isdigit():
            continue
        p = ln.strip().split(',')
        if len(p) < 9:
            continue
        t, arm, nb, na = int(p[0]), p[1], int(p[2]), int(p[3])
        note = p[8]
        rows.append(dict(trial=t, arm=arm, before=nb, after=na, note=note,
                         evicted=nb - na))
    return rows


def boot_ci(vals, n=5000):
    if len(vals) < 3:
        return None, None
    meds = []
    for _ in range(n):
        s = [random.choice(vals) for _ in vals]
        meds.append(statistics.median(s))
    meds.sort()
    return meds[int(0.025 * n)], meds[int(0.975 * n)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default='results/pressure.csv')
    ap.add_argument('--out', default='results')
    a = ap.parse_args()

    rows = load(a.csv)
    # 有效性由驱动判定（note==''），这里不再额外过滤
    valid = [r for r in rows if r['note'] == '']
    nfill = max((r['before'] for r in valid), default=0)

    by = {}
    for r in valid:
        by.setdefault(r['arm'], []).append(r)

    lines = []
    lines.append('pressure test: DMA 读是否会驱逐同 set 的其它行')
    lines.append('before 阶段驻留中位 = %d 条（过填 24 条以保证 set 满）'
                 % statistics.median([r['before'] for r in valid] if valid else [0]))
    lines.append('')
    lines.append('%-4s %5s %8s %8s %8s %10s' % ('arm', 'n', '中位', '均值', '范围', '解释'))
    expl = {'A': 'DMA 读同 set', 'B': 'DMA 读异 set', 'C': 'CPU 访问同 set'}
    stats = {}
    for arm in ('A', 'B', 'C'):
        v = sorted(r['evicted'] for r in by.get(arm, []))
        if not v:
            continue
        stats[arm] = v
        lines.append('%-4s %5d %8d %8.2f %8s  %s'
                     % (arm, len(v), v[len(v) // 2], sum(v) / len(v),
                        '%d-%d' % (v[0], v[-1]), expl.get(arm, '')))

    # 配对差 A-B、C-B
    lines.append('')
    lines.append('配对差（同一 trial 内相减）')
    for arm in ('A', 'C'):
        pairs = []
        tb = {r['trial']: r['evicted'] for r in by.get('B', [])}
        for r in by.get(arm, []):
            if r['trial'] in tb:
                pairs.append(r['evicted'] - tb[r['trial']])
        if len(pairs) < 3:
            lines.append('  %s-B: 样本不足' % arm)
            continue
        lo, hi = boot_ci(pairs)
        lines.append('  %s-B: n=%d  中位=%d  均值=%.2f  95%%CI=[%s, %s]'
                     % (arm, len(pairs), statistics.median(pairs),
                        sum(pairs) / len(pairs), lo, hi))
        if arm == 'A':
            # 若 DMA 每次都分配，A-B 应接近 16
            lines.append('      → 若 DMA 每次读都分配，A-B 应 ≈ 16；实测 %.2f'
                         % (sum(pairs) / len(pairs)))
            lines.append('      → 等价于每次 DMA 读造成 %.3f 次驱逐（≤%.1f%%）'
                         % (sum(pairs) / len(pairs) / 16,
                            100 * (sum(pairs) / len(pairs)) / 16))

    txt = '\n'.join(lines)
    print(txt)
    with open('%s/pressure_summary.txt' % a.out, 'w') as f:
        f.write(txt + '\n')

    # 图
    fig, ax = plt.subplots(figsize=(7.4, 4.8))
    order = [x for x in ('A', 'B', 'C') if x in stats]
    colors = {'A': '#1f77b4', 'B': '#7f7f7f', 'C': '#d62728'}
    for i, arm in enumerate(order):
        v = stats[arm]
        ax.bar(i, statistics.median(v), color=colors[arm], alpha=0.85, width=0.6)
        lo, hi = boot_ci(v)
        if lo is not None:
            ax.errorbar(i, statistics.median(v), yerr=[[statistics.median(v) - lo],
                                                       [hi - statistics.median(v)]],
                        color='k', capsize=6, lw=1.4)
        ax.text(i, statistics.median(v) + 0.4, '%d' % statistics.median(v),
                ha='center', fontsize=10, fontweight='bold')
        ax.text(i, -1.2, ['A: DMA\nsame set', 'B: DMA\nother set',
                          'C: CPU\nsame set'][i], ha='center', va='top', fontsize=9)
    ax.set_xticks([])
    ax.set_ylabel('evicted lines (of %d)' % nfill, fontsize=11)
    ax.set_ylim(-3, nfill + 1)
    ax.grid(alpha=0.2, axis='y')
    for sp in ('top', 'right'):
        ax.spines[sp].set_visible(False)
    ax.set_title('Does a DMA read allocate?  (victim-count test)\n'
                 'A≈B ≪ C  →  no allocation', fontsize=10.5)
    fig.tight_layout()
    fig.savefig('%s/pressure.png' % a.out, dpi=170)
    print('\nwrote %s/pressure.png' % a.out)


if __name__ == '__main__':
    main()
