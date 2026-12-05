#!/usr/bin/env python3
"""Redraw fig1 (three panels) from the 2026-12-04 PCIe-DMA re-collection.

Data
----
(a)  spray2_*.csv            -> hot ratio per heap-spray configuration
(b)  dma_r005/analysis/per_line.csv -> per-line paired attack/control offsets
(c)  clean7_summary.json + classifier_summary.json -> counts / LORO accuracy

Usage
-----
    python3 plot_fig1_recollect.py
"""
import csv
import glob
import json
import statistics
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch

# ---- house palette (same as the paper figure) ------------------------------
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

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"

# ---------------------------------------------------------------- panel (a) --
A_CASES = [
    # case, x (MB), style
    ("h1k_256", 0.25, "malloc"),
    ("h10k_256", 2.5, "malloc"),
    ("h100k_32", 3.2, "malloc"),
    ("h10k_4k", 40.0, "malloc"),
    ("m1k_256", 0.25, "mmap"),
    ("m10k_4k", 40.0, "mmap"),
    ("h10k_hold", 2.5, "hold"),
]


def hot_ratio(path):
    br, rt = {}, {}
    for row in csv.DictReader(open(path)):
        k = int(row["round"])
        rt[k] = float(row["time"])
        br.setdefault(k, []).append((row["label"], row["class"], int(row["rtt"])))
    vals = []
    for k, samples in br.items():
        cold = [x[2] for x in samples if x[1].startswith("cold")]
        if not cold:
            continue
        base = statistics.median(cold)
        for label, cls, rtt in samples:
            if label.startswith("chunk") and 2.25 <= rt[k] < 4.5:
                vals.append(1 if (base - rtt) >= 5 else 0)
    return 100.0 * sum(vals) / len(vals) if vals else float("nan")


def load_panel_a():
    out = {}
    for case, x, style in A_CASES:
        paths = sorted(glob.glob(str(ROOT / "spray" / f"spray2_{case}_[0-9]*.csv")))
        vals = [hot_ratio(p) for p in paths]
        out[case] = dict(x=x, style=style, y=statistics.mean(vals), runs=vals)
    return out


def panel_a(ax, data):
    malloc = [(d["x"], d["y"]) for d in data.values() if d["style"] == "malloc"]
    mmap = [(d["x"], d["y"]) for d in data.values() if d["style"] == "mmap"]
    hold = data["h10k_hold"]

    ax.set_xscale("log")
    ax.set_xlim(0.18, 60)
    ax.set_ylim(0, 105)
    ax.set_xticks([0.25, 1, 2.5, 10, 40])
    ax.set_xticklabels(["0.25", "1", "2.5", "10", "40"])
    ax.minorticks_off()

    ax.axvspan(0.18, 0.25, color="0.85", alpha=0.35, lw=0)
    ax.axvline(0.25, color=ORANGE, ls="--", lw=1.0)
    ax.text(0.27, 62, "L2 容量 256 KB", color=ORANGE, fontsize=6.2,
            ha="left", va="center",
            bbox=dict(facecolor="white", edgecolor="none", pad=0.5))

    ax.plot([x for x, _ in mmap], [y for _, y in mmap],
            color=LIGHT, ls="--", marker="s", ms=4.2, lw=1.2,
            label="mmap 路径", zorder=2)
    ax.plot([x for x, _ in malloc], [y for _, y in malloc],
            color=BLUE, ls="-", marker="o", ms=4.4, lw=1.4,
            label="malloc 路径", zorder=3)

    ax.scatter([hold["x"]], [hold["y"]], s=26, facecolors="white",
               edgecolors=ORANGE, linewidths=1.3, zorder=4)

    # label positions chosen for the 2026-12-04 values
    labels = [
        (0.262, 28.0, data["h1k_256"]["y"], "left"),
        (2.62, 66.0, data["h10k_256"]["y"], "left"),
        (3.35, 99.0, data["h100k_32"]["y"], "center"),
        (24.0, 88.5, data["h10k_4k"]["y"], "right"),
    ]
    for tx, ty, v, ha in labels:
        ax.text(tx, ty, f"{v:.1f}%", fontsize=6.4, color=BLUE, ha=ha,
                fontweight="bold")

    ax.annotate(f"停止触碰 6 s → {hold['y']:.1f}%",
                xy=(2.65, max(2.0, hold["y"] + 1.5)),
                xytext=(7.5, 27), fontsize=6.2, color=ORANGE, ha="center",
                arrowprops=dict(arrowstyle="->", color=ORANGE, lw=0.9,
                                connectionstyle="arc3,rad=-0.25"))

    ax.set_xlabel("(a) 工作集规模 (MB，对数轴)")
    ax.set_ylabel("LLC 热比例 (%)")
    ax.set_title("行为可观测：剂量-响应", fontsize=7.6, pad=5)
    ax.legend(loc="lower right", fontsize=5.8, handlelength=1.4,
              borderaxespad=0.1, labelspacing=0.35)


# ---------------------------------------------------------------- panel (b) --
def load_panel_b():
    rows = list(csv.DictReader(open(ROOT / "dma_r005" / "analysis" / "per_line.csv")))
    D = {}
    for r in rows:
        D.setdefault((r["label"], r["rep"]), {})[r["group"]] = float(r["mean"])
    ev = sorted({l for (l, _) in D if l.startswith("ev")})
    reps = sorted({r for (_, r) in D})
    atk = statistics.median([
        statistics.median([D[(l, r)]["attack"] - D[(l, r)]["idle"] for r in reps])
        for l in ev
    ])
    ctl = statistics.median([
        statistics.median([D[(l, r)]["control"] - D[(l, r)]["idle"] for r in reps])
        for l in ev
    ])
    target_atk = statistics.median([D[("target", r)]["attack"] - D[("target", r)]["idle"]
                                    for r in reps])
    target_ctl = statistics.median([D[("target", r)]["control"] - D[("target", r)]["idle"]
                                    for r in reps])
    return dict(atk=atk, ctl=ctl, target_atk=target_atk, target_ctl=target_ctl,
                n_lines=len(ev), n_reps=len(reps))


def panel_b(ax, d):
    rows = [
        ("target 行", d["target_atk"], d["target_ctl"], 1.6),
        ("20 条驱逐行", d["atk"], d["ctl"], 0.0),
    ]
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
    ax.set_ylim(-0.60, 2.18)
    ax.set_xticks([-8, -6, -4, -2, 0])
    ax.set_xlabel("(b) RTT 相对空闲的变化 (tick，负值 = 驻留)")

    ax.axvline(0, color="0.35", lw=0.9)
    ax.axvline(-5, color=ORANGE, ls="--", lw=1.0)
    ax.text(-7.8, 2.12, "单样本阈值 \u22125 tick", fontsize=5.8,
            color=ORANGE, ha="left", va="top",
            bbox=dict(facecolor="white", edgecolor="none", pad=0.4))

    net = d["atk"] - d["ctl"]
    ratio = d["atk"] / d["ctl"]
    y_arrow = 1.05
    ax.add_patch(FancyArrowPatch((d["atk"], y_arrow), (d["ctl"], y_arrow),
                                 arrowstyle="<->", mutation_scale=8,
                                 color=ORANGE, lw=1.0, zorder=4))
    txt = (f"净效应 {net:+.2f} tick（≈ {net * 16:+.0f} ns）\n"
           f"{ratio:.2f}×  ·  {d['n_lines']}/{d['n_lines']} 行 × "
           f"{d['n_reps']}/{d['n_reps']} 重复")
    txt = txt.replace("-", "\u2212")
    ax.text((d["atk"] + d["ctl"]) / 2, y_arrow + 0.06, txt,
            fontsize=5.5, color=ORANGE, ha="center", va="bottom",
            linespacing=1.25,
            bbox=dict(facecolor="white", edgecolor="none", pad=0.6))

    ax.set_title("小足迹可检出：逐行配对效应", fontsize=7.6, pad=5)


# ---------------------------------------------------------------- panel (c) --
def load_panel_c():
    s = json.load(open(REPORTS / "clean7_summary.json"))
    c = json.load(open(REPORTS / "classifier_summary.json"))
    return dict(s=s, c=c)


def panel_c(ax, d):
    s, c = d["s"], d["c"]
    items = [
        (f"target {s['target_tp']}/{s['target_n']}",
         100.0 * s["target_tp"] / s["target_n"], BLUE),
        (f"fastbin {s['fast_tp']}/{s['fast_n']}",
         100.0 * s["fast_tp"] / s["fast_n"], BLUE),
        (f"栈破坏 {s['stack_tp']}/{s['stack_n']}",
         100.0 * s["stack_tp"] / s["stack_n"], BLUE),
        ("粗类准确率", 100.0 * c["coarse_run"], BLUE),
        ("细类准确率", 100.0 * c["fine_run"], BLUE),
        (f"严格误报 {s['strict_fp']}/{s['benign_n']}",
         100.0 * s["strict_fp"] / s["benign_n"], ORANGE),
        (f"排除 mmap {s['strict_fp_no_mmap']}/{s['no_mmap_n']}",
         100.0 * s["strict_fp_no_mmap"] / s["no_mmap_n"], ORANGE),
    ]
    ys = list(range(len(items)))[::-1]
    for y, (label, v, color) in zip(ys, items):
        ax.barh(y, v, height=0.62, color=color, edgecolor="none", zorder=3)
        txt = f"{v:.1f}%" if v not in (0.0, 100.0) else f"{v:.0f}%"
        ax.text(v + 1.6, y, txt, va="center", ha="left", fontsize=6.2,
                color=color, fontweight="bold")
    ax.set_yticks(ys)
    ax.set_yticklabels([i[0] for i in items])
    ax.set_xlim(0, 118)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("(c) 比例 (%)   蓝 = 检出/准确率，橙 = 误报率")
    ax.set_title("恶意候选可识别：干净环境（重采）", fontsize=7.6, pad=5)
    ax.xaxis.grid(True, ls=":", color="0.9", lw=0.7)
    ax.set_axisbelow(True)

    note = (
        "注：2026-12-04 PCIe-DMA 重采。target 需已知堆外目标页；fastbin 为候选类；\n"
        f"栈 {s['stack_tp']}/{s['stack_n']}（{s['stack_n'] - s['stack_tp']} 次代码页未进命中带）；"
        "粗/细类为同源留出。\n"
        f"严格误报 {s['strict_fp']}/{s['benign_n']} 中 {s['strict_fp']} 次为 mmap 池；"
        f"排除 mmap 后 {s['strict_fp_no_mmap']}/{s['no_mmap_n']}。"
    )
    ax.text(0.0, -0.30, note, transform=ax.transAxes,
            fontsize=5.0, color="0.35", ha="left", va="top",
            linespacing=1.45)


def main():
    data_a = load_panel_a()
    data_b = load_panel_b()
    data_c = load_panel_c()

    fig, axes = plt.subplots(1, 3, figsize=(8.0, 2.95),
                             gridspec_kw={"wspace": 0.40,
                                          "width_ratios": [1.0, 1.05, 1.10]})
    panel_a(axes[0], data_a)
    panel_b(axes[1], data_b)
    panel_c(axes[2], data_c)

    fig.subplots_adjust(left=0.065, right=0.995, top=0.86, bottom=0.40)

    out_png = REPORTS / "fig1_recollect_20261204.png"
    out_pdf = REPORTS / "fig1_recollect_20261204.pdf"
    for out in (out_png, out_pdf):
        fig.savefig(out, dpi=300, bbox_inches="tight")
        print("wrote", out)
    plt.close(fig)

    print("panel a:")
    for case, d in data_a.items():
        print(f"  {case:10s} x={d['x']:6.2f} MB  y={d['y']:6.2f}%  "
              f"runs={['%.1f' % v for v in d['runs']]}")
    print("panel b: "
          f"atk={data_b['atk']:+.4f} ctl={data_b['ctl']:+.4f} "
          f"net={data_b['atk']-data_b['ctl']:+.4f} "
          f"ratio={data_b['atk']/data_b['ctl']:.4f} "
          f"target_atk={data_b['target_atk']:+.4f} "
          f"target_ctl={data_b['target_ctl']:+.4f}")
    print("panel c:", data_c["s"], data_c["c"])


if __name__ == "__main__":
    main()
