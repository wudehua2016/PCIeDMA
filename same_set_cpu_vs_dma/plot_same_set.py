#!/usr/bin/env python3
"""Analyse and plot the same-set CPU rdtscp vs PCIe DMA experiment.

Data
----
data/cpu_vs_dma_sameset_cpuonly*.csv   CPU-only trials (no DMA before CPU)
data/cpu_vs_dma_sameset_dmaonly*.csv   DMA-before-CPU trials (K=8)
data/cpu_vs_dma_sameset_K1/K4/K8.csv   same-trial cross-checks with post-CPU DMA

Ground truth
------------
target T=0x21a0180, set 6, CBox slice 8.
hot  : wbinvd -> load T -> load 16/17 same-set lines (T + 16/17 <= 20)
cold : wbinvd -> load 20 same-set lines (T not resident)
CPU  : one rdtscp load of T after setup (threshold 200 cycles)
DMA  : median of K PCIe-DMA reads of T before the CPU load (threshold 98 ticks)
"""
import csv
import json
import math
import statistics
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT_PNG = HERE / "fig_same_set_cpu_vs_dma.png"
OUT_PDF = HERE / "fig_same_set_cpu_vs_dma.pdf"
OUT_MD = HERE / "summary.md"

BLUE = "#0F4D92"
LIGHT = "#9EC1DE"
ORANGE = "#D17A22"
GRAY = "#7F7F7F"

plt.rcParams.update({
    "font.family": ["Noto Sans CJK JP", "DejaVu Sans", "sans-serif"],
    "font.size": 7.2,
    "axes.linewidth": 1.0,
    "axes.spines.right": False,
    "axes.spines.top": False,
    "legend.frameon": False,
    "axes.unicode_minus": False,
    "xtick.major.width": 0.9,
    "ytick.major.width": 0.9,
})


def load(path):
    rows = list(csv.DictReader(open(path)))
    out = []
    for r in rows:
        pre = [int(x) for x in r.get("pre", "").split("|") if x]
        post = [int(x) for x in r.get("post", "").split("|") if x]
        out.append(dict(state=int(r["state"]), cpu=int(r["cpu"]),
                        pre=pre, post=post))
    return out


def wilson(k, n):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    z = 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (100 * (c - h), 100 * (c + h))


def cpu_errors(rows, thr=200):
    ok = sum(1 for r in rows if ((r["cpu"] < thr) == (r["state"] == 1)))
    return len(rows) - ok, len(rows)


def dma_errors(rows, k, thr=98):
    ok = n = 0
    for r in rows:
        if len(r["pre"]) < k:
            continue
        v = statistics.median(r["pre"][:k])
        ok += ((v < thr) == (r["state"] == 1))
        n += 1
    return n - ok, n


def main():
    cpu_files = [
        "cpu_vs_dma_sameset_cpuonly.csv",
        "cpu_vs_dma_sameset_cpuonly_r2.csv",
        "cpu_vs_dma_sameset_cpuonly_h16.csv",
    ]
    dma_files = [
        "cpu_vs_dma_sameset_dmaonly.csv",
        "cpu_vs_dma_sameset_dmaonly_r2.csv",
        "cpu_vs_dma_sameset_dmaonly_h16.csv",
    ]
    cpu = [r for f in cpu_files for r in load(DATA / f)]
    dma = [r for f in dma_files for r in load(DATA / f)]

    # distributions
    cpu_hot = [r["cpu"] for r in cpu if r["state"] == 1]
    cpu_cold = [r["cpu"] for r in cpu if r["state"] == 0]
    dma_hot = [statistics.median(r["pre"][:8]) for r in dma
               if r["state"] == 1 and len(r["pre"]) >= 8]
    dma_cold = [statistics.median(r["pre"][:8]) for r in dma
                if r["state"] == 0 and len(r["pre"]) >= 8]

    # errors
    cpu_err, cpu_n = cpu_errors(cpu)
    dma_stats = {}
    for k in (1, 2, 4, 8):
        e, n = dma_errors(dma, k)
        dma_stats[k] = (e, n, 100 * e / n, *wilson(e, n))
    cpu_pct = 100 * cpu_err / cpu_n
    cpu_ci = wilson(cpu_err, cpu_n)

    # self-pollution / perturbation
    k4 = load(DATA / "cpu_vs_dma_sameset_K4.csv")
    cold_k4 = [r for r in k4 if r["state"] == 0]
    hot_k4 = [r for r in k4 if r["state"] == 1]
    cpu_flip_cold = sum(1 for r in cold_k4 if r["post"] and statistics.median(r["post"]) < 98)
    cpu_flip_hot = sum(1 for r in hot_k4 if r["post"] and statistics.median(r["post"]) < 98)
    dma_cold_still_cold = sum(1 for r in dma
                              if r["state"] == 0 and r["cpu"] >= 200)
    dma_cold_n = sum(1 for r in dma if r["state"] == 0)

    # ------------------------------------------------------------ figure --
    ks = [1, 2, 4, 8]
    fig, axes = plt.subplots(1, 2, figsize=(8.0, 3.2),
                             gridspec_kw={"wspace": 0.30})
    ax = axes[0]
    bins = np.linspace(0, 600, 61)
    ax.hist(cpu_hot, bins=bins, color=BLUE, alpha=0.75,
            label="hot (target + subset)")
    ax.hist(cpu_cold, bins=bins, color=ORANGE, alpha=0.60,
            label="cold (subset only)")
    ax.axvline(200, color="0.3", ls="--", lw=1.0)
    ax.text(205, ax.get_ylim()[1] * 0.75, "threshold 200",
            fontsize=6.2, color="0.3", ha="left")
    ax.set_yscale("log")
    ax.set_xlabel("CPU rdtscp load latency (cycles)")
    ax.set_ylabel("trials (log)")
    ax.set_title(f"(a) Same-set CPU timing (err {cpu_pct:.2f}%)",
                 fontsize=7.8, pad=4)
    ax.legend(fontsize=5.8, loc="upper right")
    ax.grid(alpha=0.2, axis="y")

    ax = axes[1]
    bins = np.arange(92, 106, 0.5)
    ax.hist(dma_hot, bins=bins, color=BLUE, alpha=0.75, label="hot")
    ax.hist(dma_cold, bins=bins, color=ORANGE, alpha=0.60, label="cold")
    ax.axvline(98, color="0.3", ls="--", lw=1.0)
    ax.text(98.2, ax.get_ylim()[1] * 0.75, "threshold 98",
            fontsize=6.2, color="0.3", ha="left")
    ax.set_xlabel("PCIe-DMA RTT, median of K=8 (ticks)")
    ax.set_ylabel("trials")
    ax.set_title(f"(b) Same-set PCIe DMA (K=8, err {dma_stats[8][2]:.2f}%)",
                 fontsize=7.8, pad=4)
    ax.legend(fontsize=5.8, loc="upper right")
    ax.grid(alpha=0.2, axis="y")

    fig.suptitle("Same LLC set (set 6 / slice 8): CPU rdtscp vs PCIe DMA",
                 fontsize=9.2, y=1.00)
    fig.savefig(OUT_PNG, dpi=300, bbox_inches="tight")
    fig.savefig(OUT_PDF, bbox_inches="tight")
    plt.close(fig)

    # ------------------------------------------------------------ summary --
    lines = []
    lines.append("# Same-set CPU rdtscp vs PCIe DMA")
    lines.append("")
    lines.append("Target `T=0x21a0180`, LLC set 6, CBox slice 8. "
                 "20 same-slice offsets, stride `0x20000` (set_index preserved).")
    lines.append("")
    lines.append("| method | hot median | cold median | per-decision error | 95% CI |")
    lines.append("|---|---:|---:|---:|---:|")
    lines.append(f"| CPU rdtscp, same set (1 load) | {statistics.median(cpu_hot):.1f} cyc | "
                 f"{statistics.median(cpu_cold):.1f} cyc | "
                 f"**{cpu_pct:.2f}%** | [{cpu_ci[0]:.2f}, {cpu_ci[1]:.2f}] |")
    for k in ks:
        e, n, pct, l, h = dma_stats[k]
        hk = [statistics.median(r["pre"][:k]) for r in dma
              if r["state"] == 1 and len(r["pre"]) >= k]
        ck = [statistics.median(r["pre"][:k]) for r in dma
              if r["state"] == 0 and len(r["pre"]) >= k]
        lines.append(f"| PCIe DMA, same set, K={k} | {statistics.median(hk):.1f} | "
                     f"{statistics.median(ck):.1f} | **{pct:.2f}%** | [{l:.2f}, {h:.2f}] |")
    lines.append("")
    lines.append(f"- CPU trials: {cpu_n} (hot {len(cpu_hot)}, cold {len(cpu_cold)}). "
                 f"DMA trials: {len(dma)}.")
    lines.append(f"- CPU self-pollution: cold trials whose **post-CPU** DMA read is in the "
                 f"hit band: **{cpu_flip_cold}/{len(cold_k4)} = "
                 f"{100*cpu_flip_cold/max(1,len(cold_k4)):.0f}%**.")
    lines.append(f"- DMA non-intrusiveness: cold trials still classified cold by CPU after "
                 f"K=8 DMA reads: **{dma_cold_still_cold}/{dma_cold_n} = "
                 f"{100*dma_cold_still_cold/max(1,dma_cold_n):.0f}%** cold "
                 f"(so {100*(dma_cold_n-dma_cold_still_cold)/max(1,dma_cold_n):.0f}% flipped).")
    lines.append("")
    lines.append("Reference non-same-set numbers from `CPU_VS_DMA_ACCURACY.md`: "
                 "CPU same-core 0.005%, PCIe DMA 0.17%.")
    lines.append("")
    lines.append("Note: the K=2 DMA error rises because of integer median quantization: "
                 "hot RTTs span 94–113 and cold 98–101, so the median of two samples can "
                 "land exactly on 98, which the `<98` threshold classes as a miss. "
                 "K=4/8 remove the artifact.")
    lines.append("")
    lines.append("Key point: CPU timing's 0.005% non-same-set accuracy does **not** "
                 "transfer to a same-set, eviction-set-constrained target. "
                 "Under same-set pressure the CPU single-load error rises to "
                 f"~{cpu_pct:.1f}%; DMA at K=4/8 is ~{dma_stats[4][2]:.1f}%"
                 f"/{dma_stats[8][2]:.1f}%. CPU cannot average K samples without "
                 "re-filling the target; DMA can.")
    OUT_MD.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print("wrote", OUT_PNG, OUT_PDF, OUT_MD)


if __name__ == "__main__":
    main()
