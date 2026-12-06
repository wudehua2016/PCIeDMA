#!/usr/bin/env python3
"""Reproduce fig1 (three panels) in the figures4papers house style.

  (a) dose-response: heap-spray working set vs hot ratio
  (b) per-line paired effect of the side-channel eviction set
  (c) clean-environment candidate detection / classification / FP

Data source: data/HOTSPOT_EXPERIMENTS_SUMMARY.md §3, §4.1-4.3, plus the
audited canonical layer data/attack-hotspots-code/dma_runs_r004/.

Panel (c) has two datasets:
  paper-era (git HEAD) : strict FP 3/15, 0/12 after excluding the mmap pool
  current re-collection: strict FP 4/15, 1/12 (one extra `busy` code page)

Usage:
  python3 plot_fig1_summary.py                   # faithful reproduction
  python3 plot_fig1_summary.py --variant fixed   # corrected annotations, paper data
  python3 plot_fig1_summary.py --variant current # corrected annotations, latest data
"""
import argparse
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch

# ---- house palette (figures4papers/scientific-figure-making) --------------
BLUE = "#0F4D92"
LIGHT = "#9EC1DE"
ORANGE = "#D17A22"
GRAY = "#7F7F7F"

plt.rcParams.update({
    "font.family": ["Noto Sans CJK JP", "DejaVu Sans", "sans-serif"],
    "font.size": 6.8,
    "axes.linewidth": 1.0,
    "axes.spines.right": False,
    "axes.spines.top": False,
    "legend.frameon": False,
    "axes.unicode_minus": False,
    "xtick.major.width": 0.9,
    "ytick.major.width": 0.9,
    "svg.fonttype": "none",
})


def panel_a(ax):
    xs = [0.25, 2.5, 3.2, 40.0]
    ys = [36.9, 81.0, 90.4, 85.6]
    xs_m = [0.25, 40.0]
    ys_m = [93.9, 78.7]

    ax.set_xscale("log")
    ax.set_xlim(0.18, 60)
    ax.set_ylim(0, 105)
    ax.set_xticks([0.25, 1, 2.5, 10, 40])
    ax.set_xticklabels(["0.25", "1", "2.5", "10", "40"])
    ax.minorticks_off()

    ax.axvspan(0.18, 0.25, color="0.85", alpha=0.35, lw=0)
    ax.axvline(0.25, color=ORANGE, ls="--", lw=1.0)
    ax.text(0.27, 88, "L2 capacity 256 KB", color=ORANGE, fontsize=5.5,
            ha="left", va="center",
            bbox=dict(facecolor="white", edgecolor="none", pad=0.5))

    ax.plot(xs_m, ys_m, color=LIGHT, ls="--", marker="s", ms=4.2, lw=1.2,
            label="mmap path", zorder=2)
    ax.plot(xs, ys, color=BLUE, ls="-", marker="o", ms=4.4, lw=1.4,
            label="malloc path", zorder=3)

    ax.scatter([2.5], [0.1], s=26, facecolors="white", edgecolors=ORANGE,
               linewidths=1.3, zorder=4)

    for tx, ty, s, ha in ((0.262, 28.0, "36.9%", "left"),
                          (2.62, 74.0, "81.0%", "left"),
                          (3.35, 99.2, "90.4%", "center"),
                          (24.0, 89.5, "85.6%", "right")):
        ax.text(tx, ty, s, fontsize=6.4, color=BLUE, ha=ha,
                fontweight="bold")

    ax.annotate("No touch for 6 s → 0.1%", xy=(2.65, 2.0), xytext=(7.5, 27),
                fontsize=5.8, color=ORANGE, ha="center",
                arrowprops=dict(arrowstyle="->", color=ORANGE, lw=0.9,
                                connectionstyle="arc3,rad=-0.25"))

    ax.set_xlabel("(a) Working set (MB, log scale)")
    ax.set_ylabel("LLC hot ratio (%)")
    ax.set_title("Observable behavior: dose-response", fontsize=7.4, pad=5)
    ax.legend(loc="lower right", fontsize=5.8, handlelength=1.4,
              borderaxespad=0.1, labelspacing=0.35)


def panel_b(ax, fixed=False):
    rows = [("target line", -2.71, -1.63, 1.6),
            ("20 eviction lines", -6.18, -1.72, 0.0)]
    h = 0.32
    h_atk = h_ctl = None
    for label, atk, ctl, y in rows:
        h_atk = ax.barh(y + 0.17, atk, height=h, color=BLUE,
                        edgecolor="none", zorder=3)
        h_ctl = ax.barh(y - 0.17, ctl, height=h, color=LIGHT,
                        edgecolor="none", zorder=3)
        ax.text(atk - 0.12, y + 0.17, f"{atk:.2f}", va="center", ha="right",
                fontsize=6.2, color=BLUE, fontweight="bold")
        ax.text(ctl - 0.12, y - 0.17, f"{ctl:.2f}", va="center", ha="right",
                fontsize=6.2, color="#4A7CA6")

    ax.set_yticks([1.6, 0.0])
    ax.set_yticklabels(["target line", "20 eviction lines"], fontsize=6.2)
    ax.legend([h_atk, h_ctl], ["attack − idle", "control − idle"],
              loc="upper left", fontsize=5.5, handlelength=1.2,
              borderaxespad=0.2, labelspacing=0.3)
    ax.set_xlim(-8, 0.6)
    ax.set_ylim(-0.60, 2.25)
    ax.set_xticks([-8, -6, -4, -2, 0])
    ax.set_xlabel("(b) RTT change vs idle (ticks, negative = resident)", fontsize=6.6)

    ax.axvline(0, color="0.35", lw=0.9)

    if fixed:
        ax.text(0.0, -0.30,
                "Per-sample criterion Δ = cold baseline − RTT ≥ 5 ticks (per-round baseline)",
                transform=ax.transAxes,
                fontsize=4.6, color="0.35", ha="left", va="top")
        y_arrow = 0.62
    else:
        ax.axvline(-5, color=ORANGE, ls="--", lw=1.0)
        ax.text(-0.15, 2.18, "single-sample threshold −5 ticks", fontsize=5.0,
                color=ORANGE, ha="right", va="top")
        y_arrow = 1.05

    arr = FancyArrowPatch((-6.18, y_arrow), (-1.72, y_arrow),
                          arrowstyle="<->", mutation_scale=8,
                          color=ORANGE, lw=1.0, zorder=4)
    ax.add_patch(arr)
    ty, va = (y_arrow + 0.07, "bottom") if fixed else (y_arrow + 0.06, "bottom")
    ax.text(-3.95, ty,
            "net effect −4.46 ticks (≈ −71 ns)\n3.58×  ·  20/20 lines × 3/3 repeats",
            fontsize=5.5, color=ORANGE, ha="center", va=va,
            linespacing=1.25,
            bbox=dict(facecolor="white", edgecolor="none", pad=0.6))

    ax.set_title("Small footprint detectable: per-line paired effect",
                 fontsize=7.2, pad=5)


def panel_c(ax, fixed=False, latest=False):
    # latest = 2026-11-27 full clean6 re-collection (see CLEAN_HOTSPOT_RESULTS.md)
    strict_n, strict_d = (4, 15) if latest else (3, 15)
    nommap_n, nommap_d = (1, 12) if latest else (0, 12)
    items = [
        ("target 12/12", 100.0, BLUE),
        ("fastbin 3/3", 100.0, BLUE),
        ("stack corruption 9/9", 100.0, BLUE),
        ("coarse accuracy", 97.0, BLUE),
        ("fine accuracy", 81.8, BLUE),
        (f"strict FP {strict_n}/{strict_d}", 100.0 * strict_n / strict_d, ORANGE),
        (f"excl. mmap {nommap_n}/{nommap_d}", 100.0 * nommap_n / nommap_d, ORANGE),
    ]
    ys = list(range(len(items)))[::-1]
    for y, (label, v, c) in zip(ys, items):
        ax.barh(y, v, height=0.62, color=c, edgecolor="none", zorder=3)
        txt = f"{v:.1f}%" if v not in (0.0, 100.0) else f"{v:.0f}%"
        ax.text(v + 1.6, y, txt, va="center", ha="left", fontsize=6.2,
                color=c, fontweight="bold")
    ax.set_yticks(ys)
    ax.set_yticklabels([i[0] for i in items], fontsize=6.2)
    ax.set_xlim(0, 118)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("(c) Percentage (%)   blue = detection/accuracy, orange = FP rate",
                  fontsize=6.3)
    ax.set_title("Candidates separable: clean environment" if latest else
                 "Malicious candidates identifiable: clean environment",
                 fontsize=6.9, pad=5)
    ax.xaxis.grid(True, ls=":", color="0.9", lw=0.7)
    ax.set_axisbelow(True)

    if latest:
        ax.text(0.0, -0.36,
                "Note: target requires a known out-of-heap target page; fastbin is a candidate class\n"
                "(~50% precision on normal calloc); stack only in the clean environment (0/6 under mixed background);\n"
                "coarse/fine are same-source holdouts (blind test 90% / 47–60%). Of the 4 strict false positives,\n"
                "3 are mmap pools and 1 is a busy-loop code page (no allocation but persistent residency).",
                transform=ax.transAxes,
                fontsize=4.5, color="0.35", ha="left", va="top",
                linespacing=1.35)
    elif fixed:
        ax.text(0.0, -0.36,
                "Note: target requires a known out-of-heap target page; fastbin is a candidate class\n"
                "(~50% precision on normal calloc); stack only in the clean environment (0/6 under mixed background);\n"
                "coarse/fine are same-source holdouts (blind test 90% / 47–60%). Two independent collections\n"
                "give strict FP 3/15–4/15 (the extra one is a busy code page); excluding mmap pools gives 0/12–1/12.",
                transform=ax.transAxes,
                fontsize=4.5, color="0.35", ha="left", va="top",
                linespacing=1.35)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["faithful", "fixed", "current"],
                    default="faithful")
    ap.add_argument("--out-dir", default=os.path.dirname(os.path.abspath(__file__)))
    args = ap.parse_args()

    fig, axes = plt.subplots(1, 3, figsize=(9.2, 3.5),
                             gridspec_kw={"wspace": 0.55,
                                          "width_ratios": [1.0, 1.05, 1.15]})
    panel_a(axes[0])
    corrected = args.variant in ("fixed", "current")
    panel_b(axes[1], fixed=corrected)
    panel_c(axes[2], fixed=corrected, latest=(args.variant == "current"))

    bottom = {"faithful": 0.26, "fixed": 0.50, "current": 0.52}[args.variant]
    fig.subplots_adjust(left=0.06, right=0.995, top=0.86, bottom=bottom)

    tag = {"faithful": "fig1_repro_en", "fixed": "fig1_fixed_en",
           "current": "fig1_current_en"}[args.variant]
    for ext in ("png", "pdf"):
        out = os.path.join(args.out_dir, f"{tag}.{ext}")
        fig.savefig(out, dpi=300, bbox_inches="tight")
        print("wrote", out)
    plt.close(fig)


if __name__ == "__main__":
    main()
