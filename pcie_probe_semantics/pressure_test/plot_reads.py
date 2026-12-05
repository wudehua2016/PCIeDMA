#!/usr/bin/env python3.8
"""把 A 臂的 16 次入侵读画成「RTT vs 读序号」——样式对齐
out_run30/repeat_rtt.png 的左图：细灰线 = 每次 trial，粗线 = 均值/中位，虚线 = 命中阈值。"""
import argparse, statistics, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

THRESH = 97.0     # 本机命中带 92-96 / 驱逐带 98-101 的分界


def load(path):
    trials = []
    for ln in open(path):
        if ln.startswith('#') or not ln[0].isdigit():
            continue
        p = ln.strip().split(',')
        if len(p) < 10 or p[8] != '':
            continue
        rtts = [int(x) for x in p[9].split('|') if x.strip().isdigit()]
        if len(rtts) >= 8:
            trials.append(rtts)
    return trials


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default='results/onlyA.csv')
    ap.add_argument('--out', default='results/onlyA_reads.png')
    a = ap.parse_args()

    trials = load(a.csv)
    if not trials:
        sys.exit('没有可用 trial')
    nmax = min(len(t) for t in trials)
    trials = [t[:nmax] for t in trials]
    xs = list(range(1, nmax + 1))

    mean = [statistics.mean(t[i] for t in trials) for i in range(nmax)]
    med = [statistics.median(t[i] for t in trials) for i in range(nmax)]
    below = sum(1 for t in trials for v in t if v < THRESH)
    total = len(trials) * nmax

    fig, ax = plt.subplots(figsize=(9.2, 5.0))
    for t in trials:
        ax.plot(xs, t, '-', color='0.75', lw=0.6, alpha=0.5, zorder=1)
    ax.plot(xs, mean, '-o', color='#1f77b4', lw=2.0, ms=5, label='read mean', zorder=3)
    ax.plot(xs, med, '--s', color='#ff7f0e', lw=1.8, ms=4.5, label='read median', zorder=4)
    ax.axhline(THRESH, color='#2ca02c', ls=':', lw=1.2,
               label='hit threshold %.0f' % THRESH)

    ax.set_xlabel('DMA read index (intruder line #)', fontsize=11)
    ax.set_ylabel('RTT (board cycles)', fontsize=11)
    ax.grid(alpha=0.25)
    ax.legend(fontsize=9, loc='upper right')
    ax.set_title('A arm: %d DMA reads of same-set intruders, %d valid trials\n'
                 '%d/%d reads below the hit threshold (%.1f%%)'
                 % (nmax, len(trials), below, total, 100.0 * below / total),
                 fontsize=10.5)
    fig.tight_layout()
    fig.savefig(a.out, dpi=170)
    print('wrote', a.out)
    print('trials=%d  reads/trial=%d  低于阈值 %d/%d'
          % (len(trials), nmax, below, total))


if __name__ == '__main__':
    main()
