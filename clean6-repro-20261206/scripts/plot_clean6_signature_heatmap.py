#!/usr/bin/env python3
"""Single heatmap of the clean6 per-case signature table.

Rows are the workloads in analysis/signature_archived.csv; columns are the
four semantic channels alloc / bin / heap / target. One axes, no subplots.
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
    "savefig.dpi": 600,
})

rows = list(csv.DictReader(open(BASE / "analysis/signature_archived.csv")))
workloads = [r["workload"] for r in rows]
channels = ["alloc", "bin", "heap", "target"]
M = np.array([[float(r[c]) for c in channels] for r in rows])

fig, ax = plt.subplots(figsize=(3.9, 4.3))
im = ax.imshow(M, cmap="Blues", vmin=0, vmax=100, aspect="auto")

ax.set_xticks(range(len(channels)))
ax.set_xticklabels(channels, rotation=30, ha="right", fontsize=7.0)
ax.xaxis.tick_top()
ax.set_yticks(range(len(workloads)))
ax.set_yticklabels(workloads, fontsize=6.6)
ax.tick_params(length=0)
for s in ax.spines.values():
    s.set_visible(False)

# Group separators: target heap / fastbin / stack / benign controls.
for y in (3.5, 4.5, 7.5, 9.5):
    ax.axhline(y, color="white", lw=1.4)

for i in range(M.shape[0]):
    for j in range(M.shape[1]):
        ax.text(j, i, f"{M[i, j]:.0f}", ha="center", va="center",
                fontsize=6.2,
                color="white" if M[i, j] > 55 else "black")

#ax.set_title("Clean6 LLC-residency signatures\n(hot ratio, %)", fontsize=8.0, pad=7)

cb = fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
cb.set_label("hot ratio (%)", fontsize=6.0)
cb.ax.tick_params(labelsize=5.6)

#fig.text(
#    0.5, 0.02,
#    "Columns: alloc = allocator code, bin = binary text, heap = heap data,\n"
#    "target = out-of-heap target. Rows grouped: target heap / fastbin / "
#    "stack / benign controls.\n"
#    "Archived 2026-11-27, 3 repetitions; each cell is a mean hot ratio.",
#    ha="center", va="bottom", fontsize=4.9, color="0.45", linespacing=1.35,
#)
fig.subplots_adjust(left=0.275, right=0.86, top=0.84, bottom=0.19)

for ext in ("png", "pdf"):
    p = FIGS / f"clean6_signature_heatmap.{ext}"
    fig.savefig(p, bbox_inches="tight")
    print("wrote", p)
plt.close(fig)
