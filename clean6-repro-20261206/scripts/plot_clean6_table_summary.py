#!/usr/bin/env python3
"""Single-figure summary of the clean6 reproduction table.

The figure directly encodes the comparison table:

  metric                  paper-era   archived   re-collected
  target recall           12/12       12/12      12/12
  fastbin recall           3/3         3/3        3/3
  stack recall             9/9         9/9        9/9
  strict FP                3/15        4/15       5/15
  FP excluding mmap        0/12        1/12       2/12

One axes, not a multi-panel figure.
"""
from pathlib import Path
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

BASE = Path("/home/riscv/PCIeDMA/clean6-repro-20261206")
FIGS = BASE / "figs"
FIGS.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": ["DejaVu Sans"],
    "font.size": 6.8,
    "axes.linewidth": 0.8,
    "axes.spines.right": False,
    "axes.spines.top": False,
    "legend.frameon": False,
    "savefig.dpi": 600,
})

rows = list(csv.DictReader(open(BASE / "analysis/summary_metrics.csv")))
# rows: paper-era figure, archived, re-collected

# (label, values %, counts)
metrics = [
    ("Target recall",
     [100 * int(r["target_tp"]) / int(r["target_n"]) for r in rows],
     [f"{r['target_tp']}/{r['target_n']}" for r in rows]),
    ("Fastbin recall",
     [100 * int(r["fast_tp"]) / int(r["fast_n"]) for r in rows],
     [f"{r['fast_tp']}/{r['fast_n']}" for r in rows]),
    ("Stack recall",
     [100 * int(r["stack_tp"]) / int(r["stack_n"]) for r in rows],
     [f"{r['stack_tp']}/{r['stack_n']}" for r in rows]),
    ("Strict FP",
     [100 * int(r["strict_fp"]) / int(r["strict_n"]) for r in rows],
     [f"{r['strict_fp']}/{r['strict_n']}" for r in rows]),
    ("FP excl. mmap",
     [100 * int(r["no_mmap_fp"]) / int(r["no_mmap_n"]) for r in rows],
     [f"{r['no_mmap_fp']}/{r['no_mmap_n']}" for r in rows]),
]

colors = ["#BDBDBD", "#2C6FBB", "#D17A22"]
labels = ["paper-era\nfigure", "archived\n2026-11-27", "re-collected\n2026-12-06"]

fig, ax = plt.subplots(figsize=(3.8, 4.3))

n_metrics = len(metrics)
bar_h = 0.22
offsets = [0.27, 0.0, -0.27]

for mi, (metric, vals, counts) in enumerate(metrics):
    y0 = n_metrics - 1 - mi
    for di, (v, cnt, c) in enumerate(zip(vals, counts, colors)):
        y = y0 + offsets[di]
        ax.barh(y, v, height=bar_h, color=c, edgecolor="none")
        ax.text(v + 1.5, y, cnt, va="center", ha="left",
                fontsize=5.6, color=c, fontweight="bold")
    # faint row guide
    ax.axhline(y0 - 0.45, color="0.92", lw=0.5, zorder=0)

ax.axhline(1.5, color="0.55", lw=0.8, ls="--")
ax.set_yticks(range(n_metrics))
ax.set_yticklabels([m[0] for m in metrics][::-1], fontsize=6.8)
ax.set_xlim(0, 116)
ax.set_xticks([0, 25, 50, 75, 100])
ax.set_xlabel("Percentage (%)", fontsize=7.0)
ax.xaxis.grid(True, ls=":", color="0.88", lw=0.7)
ax.set_axisbelow(True)
ax.tick_params(axis="y", length=0, pad=2)
ax.tick_params(axis="x", labelsize=6.4)

ax.set_title("Clean6 reproduction: labels stable,\nfalse positives increase",
             fontsize=7.8, pad=6)

# category labels on the right
ax.text(112, 3.5, "recall", rotation=90, va="center", ha="center",
        fontsize=5.8, color="0.35")
ax.text(112, 0.5, "false\npositives", rotation=90, va="center", ha="center",
        fontsize=5.8, color="0.35", linespacing=1.0)

fig.legend(
    [plt.Rectangle((0, 0), 1, 1, color=c) for c in colors],
    labels,
    loc="lower center", ncol=3, fontsize=5.2,
    bbox_to_anchor=(0.5, 0.015), handlelength=1.1,
    columnspacing=1.2, handletextpad=0.5,
)
fig.text(
    0.5, 0.105,
    "Counts at bar ends are correct/total. Paper-era values are from the "
    "figure script; archived and re-collected are measured.",
    ha="center", va="bottom", fontsize=4.8, color="0.45",
)
fig.subplots_adjust(left=0.235, right=0.925, top=0.86, bottom=0.20)

for ext in ("png", "pdf"):
    p = FIGS / f"clean6_table_summary.{ext}"
    fig.savefig(p, bbox_inches="tight")
    print("wrote", p)
plt.close(fig)
