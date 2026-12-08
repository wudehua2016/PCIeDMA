#!/usr/bin/env python3
"""Plot the 40-address fresh-state results in the same 2-panel style as
fig_same_set_cpu_vs_dma.png (Image 1):
  (a) CPU rdtscp load latency, hot vs cold
  (b) PCIe DMA RTT (median of K=8), hot vs cold

Reads <out-dir>/fresh_cpu.csv and fresh_dma.csv.  The number of hot
addresses is read from the data, so the same script works for --hot 12,
--hot 17, etc.
"""
import argparse
import csv
import statistics
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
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


def load_cpu(path):
    rows = list(csv.DictReader(open(path)))
    hot_rows = [r for r in rows if int(r["state"]) == 1 and r["cpu"]]
    cold_rows = [r for r in rows if int(r["state"]) == 0 and r["cpu"]]
    n_hot = len({int(r["idx"]) for r in hot_rows})
    n_cold = len({int(r["idx"]) for r in cold_rows})
    return ([int(r["cpu"]) for r in hot_rows],
            [int(r["cpu"]) for r in cold_rows], n_hot, n_cold)


def load_dma(path):
    rows = list(csv.DictReader(open(path)))
    hot, cold = [], []
    hot_idx, cold_idx = set(), set()
    for r in rows:
        pre = [int(x) for x in r["pre"].split("|") if x]
        if len(pre) < 8:
            continue
        v = statistics.median(pre[:8])
        if int(r["state"]) == 1:
            hot.append(v)
            hot_idx.add(int(r["idx"]))
        else:
            cold.append(v)
            cold_idx.add(int(r["idx"]))
    return hot, cold, len(hot_idx), len(cold_idx)


def err(hot, cold, thr):
    ok = sum(1 for x in hot if x < thr) + sum(1 for x in cold if x >= thr)
    n = len(hot) + len(cold)
    return 100.0 * (n - ok) / n if n else float("nan")


def plot_hist(out_dir):
    out = Path(out_dir)

    cpu_hot, cpu_cold, n_hot, n_cold = load_cpu(out / "fresh_cpu.csv")
    dma_hot, dma_cold, dn_hot, dn_cold = load_dma(out / "fresh_dma.csv")
    cpu_err = err(cpu_hot, cpu_cold, 200)
    dma_err = err(dma_hot, dma_cold, 98)
    reps = len(cpu_hot) // n_hot if n_hot else 0
    print("CPU hot/cold", len(cpu_hot), len(cpu_cold),
          "addresses", n_hot, n_cold, "err %.2f%%" % cpu_err)
    print("DMA hot/cold", len(dma_hot), len(dma_cold),
          "addresses", dn_hot, dn_cold, "err %.2f%%" % dma_err)

    fig, axes = plt.subplots(1, 2, figsize=(8.0, 3.2),
                             gridspec_kw={"wspace": 0.30})
    ax = axes[0]
    bins = np.linspace(0, 600, 61)
    ax.hist(cpu_hot, bins=bins, color=BLUE, alpha=0.75,
            label=f"hot ({n_hot} addresses)")
    ax.hist(cpu_cold, bins=bins, color=ORANGE, alpha=0.60,
            label=f"cold ({n_cold} addresses)")
    ax.axvline(200, color="0.3", ls="--", lw=1.0)
    ax.text(205, ax.get_ylim()[1] * 0.75, "threshold 200",
            fontsize=6.2, color="0.3", ha="left")
    ax.set_yscale("log")
    ax.set_xlabel("CPU rdtscp load latency (cycles)")
    ax.set_ylabel("trials (log)")
    ax.set_title(f"(a) 40 same-set addresses: CPU (err {cpu_err:.2f}%)",
                 fontsize=7.8, pad=4)
    ax.legend(fontsize=5.8, loc="upper right")
    ax.grid(alpha=0.2, axis="y")

    ax = axes[1]
    bins = np.arange(92, 106, 0.5)
    ax.hist(dma_hot, bins=bins, color=BLUE, alpha=0.75,
            label=f"hot ({dn_hot} addresses)")
    ax.hist(dma_cold, bins=bins, color=ORANGE, alpha=0.60,
            label=f"cold ({dn_cold} addresses)")
    ax.axvline(98, color="0.3", ls="--", lw=1.0)
    ax.text(98.2, ax.get_ylim()[1] * 0.75, "threshold 98",
            fontsize=6.2, color="0.3", ha="left")
    ax.set_xlabel("PCIe-DMA RTT, median of K=8 (ticks)")
    ax.set_ylabel("trials")
    ax.set_title(f"(b) 40 same-set addresses: PCIe DMA (err {dma_err:.2f}%)",
                 fontsize=7.8, pad=4)
    ax.legend(fontsize=5.8, loc="upper right")
    ax.grid(alpha=0.2, axis="y")

    fig.suptitle("40 addresses in one LLC set (set 6 / slice 8), fresh-state per-address",
                 fontsize=9.2, y=1.00)
    fig.text(0.5, -0.03,
             f"{n_hot} hot + {n_cold} cold; {reps} repetitions per address; "
             "thresholds: CPU 200 cycles, DMA 98 ticks",
             ha="center", va="top", fontsize=6.0, color="0.4")

    png = out / "fig_probe40_hist.png"
    pdf = out / "fig_probe40_hist.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)
    print("wrote", png, pdf)


def load_scan_cpu(path):
    rows = list(csv.DictReader(open(path)))
    hot, cold = [], []
    hot_idx, cold_idx, reps = set(), set(), set()
    for r in rows:
        if int(r["pos"]) < 0 or not r["cpu"]:
            continue
        st = int(r["state"])
        v = int(r["cpu"])
        reps.add(int(r["rep"]))
        hot_idx.add(int(r["idx"])) if st == 1 else cold_idx.add(int(r["idx"]))
        (hot if st == 1 else cold).append(v)
    return hot, cold, len(hot_idx), len(cold_idx), len(reps)


def load_scan_dma(path):
    rows = list(csv.DictReader(open(path)))
    hot, cold = [], []
    hot_idx, cold_idx, reps = set(), set(), set()
    for r in rows:
        if int(r["pos"]) < 0 or not r["rtt"]:
            continue
        st = int(r["state"])
        v = int(r["rtt"])
        reps.add(int(r["rep"]))
        hot_idx.add(int(r["idx"])) if st == 1 else cold_idx.add(int(r["idx"]))
        (hot if st == 1 else cold).append(v)
    return hot, cold, len(hot_idx), len(cold_idx), len(reps)


def plot_seq_hist(out_dir):
    """2-panel histogram of the sequential 40-address scan (K=1 per address)."""
    out = Path(out_dir)
    cpu_hot, cpu_cold, n_hot, n_cold, scans = load_scan_cpu(out / "scan_cpu.csv")
    dma_hot, dma_cold, dn_hot, dn_cold, dscans = load_scan_dma(out / "scan_dma.csv")
    cpu_err = err(cpu_hot, cpu_cold, 200)
    dma_err = err(dma_hot, dma_cold, 98)
    print("SEQ CPU hot/cold", len(cpu_hot), len(cpu_cold),
          "addresses", n_hot, n_cold, "scans", scans, "err %.2f%%" % cpu_err)
    print("SEQ DMA hot/cold", len(dma_hot), len(dma_cold),
          "addresses", dn_hot, dn_cold, "scans", dscans, "err %.2f%%" % dma_err)

    fig, axes = plt.subplots(1, 2, figsize=(8.0, 3.2),
                             gridspec_kw={"wspace": 0.30})
    ax = axes[0]
    bins = np.linspace(0, 600, 61)
    ax.hist(cpu_hot, bins=bins, color=BLUE, alpha=0.75,
            label=f"hot ({n_hot} addresses)")
    ax.hist(cpu_cold, bins=bins, color=ORANGE, alpha=0.60,
            label=f"cold ({n_cold} addresses)")
    ax.axvline(200, color="0.3", ls="--", lw=1.0)
    ax.text(205, ax.get_ylim()[1] * 0.75, "threshold 200",
            fontsize=6.2, color="0.3", ha="left")
    ax.set_yscale("log")
    ax.set_xlabel("CPU rdtscp load latency (cycles)")
    ax.set_ylabel("trials")
    ax.set_title(f"(a) Sequential scan: CPU (err {cpu_err:.2f}%)",
                 fontsize=7.8, pad=4)
    ax.legend(fontsize=5.8, loc="upper right")
    ax.grid(alpha=0.2, axis="y")

    ax = axes[1]
    bins = np.arange(92, 106, 0.5)
    ax.hist(dma_hot, bins=bins, color=BLUE, alpha=0.75,
            label=f"hot ({dn_hot} addresses)")
    ax.hist(dma_cold, bins=bins, color=ORANGE, alpha=0.60,
            label=f"cold ({dn_cold} addresses)")
    ax.axvline(98, color="0.3", ls="--", lw=1.0)
    ax.text(98.2, ax.get_ylim()[1] * 0.75, "threshold 98",
            fontsize=6.2, color="0.3", ha="left")
    ax.set_xlabel("PCIe-DMA RTT (ticks, K=1 per address)")
    ax.set_ylabel("trials")
    ax.set_title(f"(b) Sequential scan: PCIe DMA K=1 (err {dma_err:.2f}%)",
                 fontsize=7.8, pad=4)
    ax.legend(fontsize=5.8, loc="upper right")
    ax.grid(alpha=0.2, axis="y")

    fig.suptitle("40 addresses in one LLC set (set 6 / slice 8), sequential 40-address scan",
                 fontsize=9.2, y=1.00)
    fig.text(0.5, -0.03,
             f"{n_hot} hot + {n_cold} cold; {scans} scans; "
             "one measurement per address per scan; thresholds: CPU 200 cycles, DMA 98 ticks",
             ha="center", va="top", fontsize=6.0, color="0.4")

    png = out / "fig_probe40_seq_hist.png"
    pdf = out / "fig_probe40_seq_hist.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)
    print("wrote", png, pdf)


def plot_seq_hist_singlecol(out_dir):
    """Single-column (stacked) version of the sequential-scan histogram."""
    out = Path(out_dir)
    cpu_hot, cpu_cold, n_hot, n_cold, scans = load_scan_cpu(out / "scan_cpu.csv")
    dma_hot, dma_cold, dn_hot, dn_cold, dscans = load_scan_dma(out / "scan_dma.csv")
    cpu_err = err(cpu_hot, cpu_cold, 200)
    dma_err = err(dma_hot, dma_cold, 98)

    fig, axes = plt.subplots(2, 1, figsize=(3.4, 4.8),
                             gridspec_kw={"hspace": 0.45})
    ax = axes[0]
    bins = np.linspace(0, 600, 61)
    ax.hist(cpu_hot, bins=bins, color=BLUE, alpha=0.75, label="hot")
    ax.hist(cpu_cold, bins=bins, color=ORANGE, alpha=0.60, label="cold")
    ax.axvline(200, color="0.3", ls="--", lw=0.8)
    #ax.text(205, ax.get_ylim()[1] * 0.72, "threshold 200",
    #        fontsize=5.6, color="0.3", ha="left",
    #        bbox=dict(facecolor="white", edgecolor="none", pad=0.4, alpha=0.85))
    ax.set_yscale("log")
    ax.set_xlabel("CPU rdtscp load latency (cycles)", fontsize=7.8)
    ax.set_ylabel("trials (log)", fontsize=7.8)
    ax.set_title(f"(a) CPU sequential scan (err {cpu_err:.2f}%)",
                 fontsize=7.8, pad=3)
    ax.tick_params(labelsize=7.0)
    ax.grid(alpha=0.2, axis="y")

    ax = axes[1]
    bins = np.arange(92, 106, 0.5)
    ax.hist(dma_hot, bins=bins, color=BLUE, alpha=0.75, label="hot")
    ax.hist(dma_cold, bins=bins, color=ORANGE, alpha=0.60, label="cold")
    ax.axvline(98, color="0.3", ls="--", lw=0.8)
    #ax.text(98.2, ax.get_ylim()[1] * 0.72, "threshold 98",
    #        fontsize=5.6, color="0.3", ha="left",
    #        bbox=dict(facecolor="white", edgecolor="none", pad=0.4, alpha=0.85))
    ax.set_xlabel("PCIe-DMA RTT (ticks, K=1/address)", fontsize=7.8)
    ax.set_ylabel("trials", fontsize=7.8)
    ax.set_title(f"(b) PCIe DMA K=1 (err {dma_err:.2f}%)",
                 fontsize=7.8, pad=3)
    ax.tick_params(labelsize=7.0)
    ax.grid(alpha=0.2, axis="y")

    handles, _ = axes[0].get_legend_handles_labels()
    labels = [f"hot ({n_hot} addresses)", f"cold ({n_cold} addresses)"]
    fig.legend(handles, labels, loc="lower center", ncol=2,
               fontsize=6.4, frameon=False, bbox_to_anchor=(0.5, 0.055))
    fig.subplots_adjust(left=0.15, right=0.97, top=0.96, bottom=0.20)

    png = out / "fig_probe40_seq_hist_singlecol.png"
    pdf = out / "fig_probe40_seq_hist_singlecol.pdf"
    fig.savefig(png, dpi=600, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)
    print("wrote", png, pdf)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(HERE / "probe40_out"))
    ap.add_argument("--mode", choices=("fresh", "seq", "both"), default="both",
                    help="which histogram(s) to plot")
    args = ap.parse_args()
    out = Path(args.out_dir)
    if args.mode in ("fresh", "both"):
        plot_hist(out)
    if args.mode in ("seq", "both"):
        plot_seq_hist(out)
        plot_seq_hist_singlecol(out)

if __name__ == "__main__":
    main()
