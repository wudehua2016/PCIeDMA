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
    ax.text(0.262, 55, "L2 容量 256 KB", color=ORANGE, fontsize=6.2,
            ha="left", va="center")

    ax.plot(xs_m, ys_m, color=LIGHT, ls="--", marker="s", ms=4.2, lw=1.2,
            label="mmap 路径", zorder=2)
    ax.plot(xs, ys, color=BLUE, ls="-", marker="o", ms=4.4, lw=1.4,
            label="malloc 路径", zorder=3)

    ax.scatter([2.5], [0.1], s=26, facecolors="white", edgecolors=ORANGE,
               linewidths=1.3, zorder=4)

    for tx, ty, s, ha in ((0.262, 28.0, "36.9%", "left"),
                          (2.62, 74.0, "81.0%", "left"),
                          (3.35, 99.2, "90.4%", "center"),
                          (24.0, 89.5, "85.6%", "right")):
        ax.text(tx, ty, s, fontsize=6.4, color=BLUE, ha=ha,
                fontweight="bold")

    ax.annotate("停止触碰 6 s → 0.1%", xy=(2.65, 2.0), xytext=(7.5, 27),
                fontsize=6.2, color=ORANGE, ha="center",
                arrowprops=dict(arrowstyle="->", color=ORANGE, lw=0.9,
                                connectionstyle="arc3,rad=-0.25"))

    ax.set_xlabel("(a) 工作集规模 (MB，对数轴)")
    ax.set_ylabel("LLC 热比例 (%)")
    ax.set_title("行为可观测：剂量-响应", fontsize=7.6, pad=5)
    ax.legend(loc="lower right", fontsize=5.8, handlelength=1.4,
              borderaxespad=0.1, labelspacing=0.35)


def panel_b(ax, fixed=False):
    rows = [("target 行", -2.71, -1.63, 1.6),
            ("20 条驱逐行", -6.18, -1.72, 0.0)]
    h = 0.32
    for label, atk, ctl, y in rows:
        ax.barh(y + 0.17, atk, height=h, color=BLUE, edgecolor="none", zorder=3)
        ax.barh(y - 0.17, ctl, height=h, color=LIGHT, edgecolor="none", zorder=3)
        ax.text(atk - 0.12, y + 0.17, f"{atk:.2f}", va="center", ha="right",
                fontsize=6.2, color=BLUE, fontweight="bold")
        ax.text(ctl - 0.12, y - 0.17, f"{ctl:.2f}", va="center", ha="right",
                fontsize=6.2, color="#4A7CA6")

    ax.set_yticks([1.6, 0.0])
    ax.set_yticklabels(["target 行", "20 条驱逐行"])
    ax.set_xlim(-8, 0.6)
    ax.set_ylim(-0.60, 2.05)
    ax.set_xticks([-8, -6, -4, -2, 0])
    ax.set_xlabel("(b) RTT 相对空闲的变化 (tick，负值 = 驻留)")

    ax.axvline(0, color="0.35", lw=0.9)

    if fixed:
        ax.text(0.0, -0.30,
                "逐样本判据 Δ = 冷基线 − RTT ≥ 5 tick（相对每轮冷基线，不在本轴）",
                transform=ax.transAxes,
                fontsize=5.2, color="0.35", ha="left", va="top")
        y_arrow = 0.62
    else:
        ax.axvline(-5, color=ORANGE, ls="--", lw=1.0)
        ax.text(-0.15, 2.00, "单样本判定阈值 −5 tick", fontsize=5.8,
                color=ORANGE, ha="right", va="top")
        y_arrow = 1.05

    arr = FancyArrowPatch((-6.18, y_arrow), (-1.72, y_arrow),
                          arrowstyle="<->", mutation_scale=8,
                          color=ORANGE, lw=1.0, zorder=4)
    ax.add_patch(arr)
    ty, va = (y_arrow + 0.07, "bottom") if fixed else (y_arrow + 0.06, "bottom")
    ax.text(-3.95, ty,
            "净效应 −4.46 tick（≈ −71 ns）\n3.58×  ·  20/20 行 × 3/3 重复",
            fontsize=5.5, color=ORANGE, ha="center", va=va,
            linespacing=1.25,
            bbox=dict(facecolor="white", edgecolor="none", pad=0.6))

    ax.set_title("小足迹可检出：逐行配对效应", fontsize=7.6, pad=5)


def panel_c(ax, fixed=False, latest=False):
    # latest = 2026-11-27 full clean6 re-collection (see CLEAN_HOTSPOT_RESULTS.md)
    strict_n, strict_d = (4, 15) if latest else (3, 15)
    nommap_n, nommap_d = (1, 12) if latest else (0, 12)
    items = [
        ("target 12/12", 100.0, BLUE),
        ("fastbin 3/3", 100.0, BLUE),
        ("栈破坏 9/9", 100.0, BLUE),
        ("粗类准确率", 97.0, BLUE),
        ("细类准确率", 81.8, BLUE),
        (f"严格误报 {strict_n}/{strict_d}", 100.0 * strict_n / strict_d, ORANGE),
        (f"排除 mmap {nommap_n}/{nommap_d}", 100.0 * nommap_n / nommap_d, ORANGE),
    ]
    ys = list(range(len(items)))[::-1]
    for y, (label, v, c) in zip(ys, items):
        ax.barh(y, v, height=0.62, color=c, edgecolor="none", zorder=3)
        txt = f"{v:.1f}%" if v not in (0.0, 100.0) else f"{v:.0f}%"
        ax.text(v + 1.6, y, txt, va="center", ha="left", fontsize=6.2,
                color=c, fontweight="bold")
    ax.set_yticks(ys)
    ax.set_yticklabels([i[0] for i in items])
    ax.set_xlim(0, 118)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("(c) 比例 (%)   蓝 = 检出/准确率，橙 = 误报率")
    ax.set_title("候选可分诊：干净环境" if latest else "恶意候选可识别：干净环境",
                 fontsize=7.6, pad=5)
    ax.xaxis.grid(True, ls=":", color="0.9", lw=0.7)
    ax.set_axisbelow(True)

    if latest:
        ax.text(0.0, -0.30,
                "注：target 需已知堆外目标页；fastbin 为候选类（对正常 calloc 精确率约 50%）；\n"
                "栈仅在 clean 环境（混合背景 0/6）；粗类为同源留出（盲测 90% / 47–60%）。\n"
                "严格误报的 4 次中，3 次为 mmap 池、1 次为 busy 忙循环代码页（无分配活动但持续驻留）。",
                transform=ax.transAxes,
                fontsize=5.0, color="0.35", ha="left", va="top",
                linespacing=1.45)
    elif fixed:
        ax.text(0.0, -0.30,
                "注：target 需已知堆外目标页；fastbin 为候选类（对正常 calloc 精确率约 50%）；\n"
                "栈仅在 clean 环境（混合背景 0/6）；粗类为同源留出（盲测 90% / 47–60%）。\n"
                "两次独立采集 strict FP 3/15–4/15（多出的一次为 busy 代码页）；排除 mmap 池 0/12–1/12。",
                transform=ax.transAxes,
                fontsize=5.0, color="0.35", ha="left", va="top",
                linespacing=1.45)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["faithful", "fixed", "current"],
                    default="faithful")
    ap.add_argument("--out-dir", default=os.path.dirname(os.path.abspath(__file__)))
    args = ap.parse_args()

    fig, axes = plt.subplots(1, 3, figsize=(8.0, 2.95),
                             gridspec_kw={"wspace": 0.40,
                                          "width_ratios": [1.0, 1.05, 1.10]})
    panel_a(axes[0])
    corrected = args.variant in ("fixed", "current")
    panel_b(axes[1], fixed=corrected)
    panel_c(axes[2], fixed=corrected, latest=(args.variant == "current"))

    bottom = {"faithful": 0.20, "fixed": 0.40, "current": 0.42}[args.variant]
    fig.subplots_adjust(left=0.065, right=0.995, top=0.86, bottom=bottom)

    tag = {"faithful": "fig1_repro", "fixed": "fig1_fixed",
           "current": "fig1_current"}[args.variant]
    for ext in ("png", "pdf"):
        out = os.path.join(args.out_dir, f"{tag}.{ext}")
        fig.savefig(out, dpi=300, bbox_inches="tight")
        print("wrote", out)
    plt.close(fig)


if __name__ == "__main__":
    main()
