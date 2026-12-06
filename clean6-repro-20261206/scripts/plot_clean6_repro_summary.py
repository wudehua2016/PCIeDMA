#!/usr/bin/env python3
"""Plot the clean6 reproduction comparison.

Inputs:
  analysis/per_case_comparison.csv
  analysis/summary_metrics.csv

Outputs:
  figs/clean6_repro_summary.png/.pdf            (two-column summary)
  figs/clean6_repro_summary_singlecol.png/.pdf  (single-column summary)
"""
from pathlib import Path
import csv

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.gridspec import GridSpec

BASE = Path("/home/riscv/PCIeDMA/clean6-repro-20261206")
FIGS = BASE / "figs"
FIGS.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": ["DejaVu Sans"],
    "font.size": 7.0,
    "axes.linewidth": 0.8,
    "axes.spines.right": False,
    "axes.spines.top": False,
    "legend.frameon": False,
    "savefig.dpi": 600,
})

BLUE = "#2C6FBB"
ORANGE = "#D17A22"
LIGHT_ORANGE = "#F0B27A"

per_case = list(csv.DictReader(open(BASE / "analysis/per_case_comparison.csv")))
summary = list(csv.DictReader(open(BASE / "analysis/summary_metrics.csv")))

workloads = [r["workload"] for r in per_case]
channels = ["alloc", "bin", "heap", "target"]
M_old = np.array([[float(r[f"{c}_old"]) for c in channels] for r in per_case])
M_new = np.array([[float(r[f"{c}_new"]) for c in channels] for r in per_case])
D = M_new - M_old

SHORT = {
    "benign malloc": "benign",
    "benign calloc": "benign-calloc",
    "mmap pool": "mmap",
    "busy loop": "busy",
}


def draw_heatmap(ax, M, title, show_ylabels=True):
    im = ax.imshow(M, cmap="Blues", vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(range(len(channels)))
    ax.set_xticklabels(channels, rotation=30, ha="right", fontsize=6.4)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(workloads)))
    ax.set_yticklabels(workloads if show_ylabels else [], fontsize=6.2)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    for y in (4.5, 5.5, 8.5):
        ax.axhline(y, color="white", lw=1.0)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            ax.text(j, i, f"{M[i, j]:.0f}", ha="center", va="center",
                    fontsize=5.5,
                    color="white" if M[i, j] > 55 else "black")
    ax.set_title(title, fontsize=7.4, pad=5)
    return im


def fp_panel(ax, compact=False):
    x = np.arange(len(summary))
    w = 0.34
    strict = [100 * int(r["strict_fp"]) / int(r["strict_n"]) for r in summary]
    nommap = [100 * int(r["no_mmap_fp"]) / int(r["no_mmap_n"]) for r in summary]
    ax.bar(x - w / 2, strict, w, color=ORANGE, label="strict FP (stack/heap_target)")
    ax.bar(x + w / 2, nommap, w, color=LIGHT_ORANGE, label="FP excluding mmap pool")
    for i, (r, v1, v2) in enumerate(zip(summary, strict, nommap)):
        ax.text(i - w / 2, v1 + 1.4, f"{r['strict_fp']}/{r['strict_n']}",
                ha="center", va="bottom", fontsize=5.7, color=ORANGE, fontweight="bold")
        ax.text(i + w / 2, max(v2, 0.6) + 1.4, f"{r['no_mmap_fp']}/{r['no_mmap_n']}",
                ha="center", va="bottom", fontsize=5.7, color="#A85C18")
    ax.set_xticks(x)
    ax.set_xticklabels(["paper-era\nfigure", "archived\n2026-11-27",
                        "re-collected\n2026-12-06"], fontsize=6.2)
    ax.set_ylabel("False positives (%)", fontsize=6.6)
    ax.set_ylim(0, 47)
    ax.set_yticks([0, 10, 20, 30, 40])
    ax.yaxis.grid(True, ls=":", color="0.88", lw=0.7)
    ax.set_axisbelow(True)
    ax.legend(fontsize=5.0 if compact else 5.2, loc="upper left",
              handlelength=1.1, borderaxespad=0.2, labelspacing=0.2)
    ax.set_title("(c) False positives increase" if not compact else
                 "(a) False positives increase", fontsize=7.3, pad=4)


def delta_panel(ax, top_n=9, compact=False):
    entries = []
    for i, w in enumerate(workloads):
        for j, c in enumerate(channels):
            entries.append((abs(D[i, j]), D[i, j], w, c))
    entries.sort(reverse=True)
    entries = entries[:top_n][::-1]
    vals = [e[1] for e in entries]
    labels = [f"{SHORT.get(e[2], e[2])} · {e[3]}" for e in entries]
    y = np.arange(len(entries))
    colors = [ORANGE if v >= 0 else BLUE for v in vals]
    ax.barh(y, vals, color=colors, height=0.62)
    for yi, v in zip(y, vals):
        if v >= 0:
            ax.text(v + 1.0, yi, f"{v:+.0f}", va="center", ha="left",
                    fontsize=5.8, color=ORANGE, fontweight="bold")
        else:
            # Keep negative labels inside the bar so they do not collide
            # with the long y-tick labels.
            ax.text(v / 2.0, yi, f"{v:+.0f}", va="center", ha="center",
                    fontsize=5.6, color="white", fontweight="bold")
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=6.0, ha="right")
    ax.tick_params(axis="y", pad=1)
    ax.axvline(0, color="0.35", lw=0.8)
    ax.set_xlim(-20, 60)
    ax.set_xlabel("Δ hot ratio (percentage points), re-collected − archived",
                  fontsize=6.2)
    ax.xaxis.grid(True, ls=":", color="0.88", lw=0.7)
    ax.set_axisbelow(True)
    ax.set_title("(d) The same labels hide shifting features" if not compact else
                 "(b) Feature values shift", fontsize=7.3, pad=4)
    if compact:
        ax.tick_params(axis="x", labelsize=6.0)


# ---------------------------------------------------------------------------
# Two-column summary
# ---------------------------------------------------------------------------
fig = plt.figure(figsize=(7.4, 5.6))
gs = GridSpec(2, 2, figure=fig, height_ratios=[1.15, 1.0],
              hspace=0.52, wspace=0.34)

ax0 = fig.add_subplot(gs[0, 0])
im = draw_heatmap(ax0, M_old, "(a) Archived 2026-11-27", show_ylabels=True)
ax1 = fig.add_subplot(gs[0, 1])
draw_heatmap(ax1, M_new, "(b) Re-collected 2026-12-06", show_ylabels=False)

ax2 = fig.add_subplot(gs[1, 0])
fp_panel(ax2)
ax3 = fig.add_subplot(gs[1, 1])
delta_panel(ax3, top_n=9)

fig.text(0.5, 0.985,
         "Clean6 reproduction: labels are stable, feature values and false positives are not",
         ha="center", va="top", fontsize=8.6, fontweight="bold")
fig.text(0.5, 0.012,
         "Recall unchanged: target 12/12, fastbin 3/3, stack 9/9.  "
         "Clean6 protocol: 3 repetitions, 8 s series, 0.5 s windows; "
         "hot ratio = LLC-resident samples / samples.",
         ha="center", va="bottom", fontsize=5.0, color="0.45")
fig.subplots_adjust(left=0.105, right=0.975, top=0.86, bottom=0.12)

cb = fig.colorbar(im, ax=[ax0, ax1], orientation="vertical",
                  fraction=0.025, pad=0.02)
cb.set_label("hot ratio (%)", fontsize=5.8)
cb.ax.tick_params(labelsize=5.4)

for ext in ("png", "pdf"):
    p = FIGS / f"clean6_repro_summary.{ext}"
    fig.savefig(p, bbox_inches="tight")
    print("wrote", p)
plt.close(fig)

# ---------------------------------------------------------------------------
# Single-column summary
# ---------------------------------------------------------------------------
fig = plt.figure(figsize=(3.5, 5.0))
gs = GridSpec(2, 1, figure=fig, height_ratios=[1.0, 1.2], hspace=0.62)
ax0 = fig.add_subplot(gs[0])
fp_panel(ax0, compact=True)
ax1 = fig.add_subplot(gs[1])
delta_panel(ax1, top_n=8, compact=True)

# Keep the FP panel full width, but give the delta panel room for long labels.
pos0 = ax0.get_position()
ax0.set_position([0.14, pos0.y0, 0.84, pos0.height])
pos1 = ax1.get_position()
ax1.set_position([0.30, pos1.y0, 0.66, pos1.height])

fig.text(0.5, 0.012,
         "Recall unchanged: target 12/12, fastbin 3/3, stack 9/9.\n"
         "Clean6: archived 2026-11-27 vs re-collected 2026-12-06; 3 reps.",
         ha="center", va="bottom", fontsize=4.8, color="0.45")
fig.subplots_adjust(top=0.94, bottom=0.11)

for ext in ("png", "pdf"):
    p = FIGS / f"clean6_repro_summary_singlecol.{ext}"
    fig.savefig(p, bbox_inches="tight")
    print("wrote", p)
plt.close(fig)
