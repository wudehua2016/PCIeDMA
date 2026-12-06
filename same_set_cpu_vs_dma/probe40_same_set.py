#!/usr/bin/env python3
"""Special case: 40 addresses in the same LLC set, CPU rdtscp vs PCIe DMA.

The set is 20-way, so at most 20 of the 40 addresses can be resident.
We control the ground truth:

    A0 .. A19  : hot  (loaded after wbinvd; the 20-way set is filled)
    A20 .. A39 : cold (never touched after wbinvd)

Two measurements:

1. Fresh-state per-address correctness
   For every address and every repetition the C helper rebuilds the state
   from scratch (wbinvd -> load 20 hot lines), then either:
     CPU arm : one rdtscp load of the target (after a DMA-free setup)
     DMA arm : K PCIe-DMA reads of the target before the CPU load
   Each address is classified hot/cold and compared with its label.

2. Sequential scan of all 40 addresses
   The C helper sets up the 20 hot lines once, then:
     CPU arm : times a load of all 40 addresses in a random order.
     DMA arm : the host probes all 40 in the same random order; the C
               side skips its CPU scan so the state is left untouched.
   A CPU scan of a cold address fills it and evicts a hot line, so later
   probes no longer see the initial state.  A DMA scan is non-allocating.
   After the scan we re-probe the 20 hot lines with DMA: CPU scan should
   leave few of them, DMA scan should leave all of them.

Run:
    taskset -c 2 python3 probe40_same_set.py --reps 20 --scan-reps 10
    taskset -c 2 python3 probe40_same_set.py --quick
"""
import argparse
import csv
import math
import os
import random
import statistics
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reproduce_same_set as R  # noqa: E402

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

MES = R.MES
TARGET = R.TARGET
HOTN = 11  # target + HOTN same-set lines; capped to N_HOT-1 in main()
N_HOT = 12  # configurable with --hot; 12 hot leaves 8 free ways in the 20-way set


def clean_cpuhit_files():
    for f in ("cpuhit_ready", "cpuhit_go", "cpuhit_done", "cpu_result"):
        try:
            os.unlink(MES / f)
        except OSError:
            pass


def one_fresh_trial(dma, gb_v, gb_p, hot, idx, state, k, tid):
    clean_cpuhit_files()
    R.wa(MES / "cpuhit_state.txt", "%d\n" % state)
    R.wa(MES / "target.txt", "%x %d\n" % (gb_v + idx, tid))
    if R.wait_for(MES / "cpuhit_ready", "id", tid) is None:
        return None
    pre = [dma.probe(gb_p + idx) for _ in range(k)]
    open(MES / "cpuhit_go", "w").write("go\n")
    if R.wait_for(MES / "cpuhit_done", "id", tid) is None:
        return None
    cpu = int(R.read_kv(MES / "cpu_result").get("cycles", -1))
    return cpu, [x for x in pre if x is not None]


def fresh_arm(dma, gb_v, gb_p, pool, reps, k, out_path, seed):
    hot = pool[:N_HOT]
    R.wa(MES / "subset.txt",
         "".join("%x,%x\n" % (gb_v + o, gb_p + o) for o in hot))
    R.wa(MES / "cpuhit_hotn.txt", "%d\n" % HOTN)
    R.wa(MES / "mode", "cpuhit\n")
    time.sleep(0.05)

    jobs = [(i, r) for i in range(40) for r in range(reps)]
    random.Random(seed).shuffle(jobs)
    tid0 = int(time.time() * 1000) * 1000
    rows = []
    for j, (i, r) in enumerate(jobs):
        state = 1 if i < N_HOT else 0
        got = one_fresh_trial(dma, gb_v, gb_p, hot, pool[i], state, k, tid0 + j + 1)
        if got is None:
            print("fresh trial %d/%d failed" % (j + 1, len(jobs)), flush=True)
            continue
        cpu, pre = got
        rows.append(dict(idx=i, rep=r, state=state, cpu=cpu, pre=pre))
        if (j + 1) % 100 == 0:
            print("  fresh %d/%d" % (j + 1, len(jobs)), flush=True)
    with open(out_path, "w") as f:
        f.write("idx,rep,state,cpu,pre\n")
        for r in rows:
            f.write("%d,%d,%d,%d,%s\n" % (
                r["idx"], r["rep"], r["state"], r["cpu"],
                "|".join(map(str, r["pre"]))))
    print("wrote", out_path, "rows", len(rows), flush=True)
    return rows


def one_scan(dma, gb_v, gb_p, pool, hot, order, arm, tid, skip_cpu):
    R.wa(MES / "scan40_targets.txt",
         "".join("%x,%x\n" % (gb_v + pool[i], gb_p + pool[i]) for i in order))
    R.wa(MES / "scan40_id.txt", "%d\n" % tid)
    for f in ("scan40_ready", "scan40_go", "scan40_done", "scan40_result"):
        try:
            os.unlink(MES / f)
        except OSError:
            pass
    try:
        os.unlink(MES / "scan40_skip_cpu")
    except OSError:
        pass
    if skip_cpu:
        open(MES / "scan40_skip_cpu", "w").write("1\n")
    if R.wait_for(MES / "scan40_ready", "id", tid, timeout=10) is None:
        return None
    dma_vals = None
    post_hot = None
    if arm == "dma":
        dma_vals = [dma.probe(gb_p + pool[i]) for i in order]
        post_hot = [dma.probe(gb_p + o) for o in hot]
    open(MES / "scan40_go", "w").write("go\n")
    if R.wait_for(MES / "scan40_done", "id", tid, timeout=10) is None:
        return None
    cpu_vals = None
    if arm == "cpu":
        cpu_vals = []
        for ln in open(MES / "scan40_result"):
            p = ln.strip().split(",")
            if len(p) == 2:
                cpu_vals.append(int(p[1]))
        post_hot = [dma.probe(gb_p + o) for o in hot]
    return dma_vals, cpu_vals, post_hot


def scan_arm(dma, gb_v, gb_p, pool, reps, arm, out_path, seed):
    hot = pool[:N_HOT]
    R.wa(MES / "scan40_hot.txt",
         "".join("%x,%x\n" % (gb_v + o, gb_p + o) for o in hot))
    R.wa(MES / "mode", "scan40\n")
    time.sleep(0.05)
    tid0 = int(time.time() * 1000) * 1000
    rows = []
    for r in range(reps):
        order = list(range(40))
        random.Random(seed + r).shuffle(order)
        tid = tid0 + r + 1
        got = one_scan(dma, gb_v, gb_p, pool, hot, order, arm, tid,
                       skip_cpu=(arm == "dma"))
        if got is None:
            print("scan %s rep %d failed" % (arm, r), flush=True)
            continue
        dma_vals, cpu_vals, post_hot = got
        for pos, idx in enumerate(order):
            state = 1 if idx < N_HOT else 0
            if arm == "cpu":
                rows.append(dict(rep=r, pos=pos, idx=idx, state=state,
                                 cpu=cpu_vals[pos] if cpu_vals and pos < len(cpu_vals) else -1,
                                 rtt=None))
            else:
                rows.append(dict(rep=r, pos=pos, idx=idx, state=state,
                                 cpu=None,
                                 rtt=dma_vals[pos] if dma_vals and pos < len(dma_vals) else None))
        rows.append(dict(rep=r, pos=-1, idx=-1, state=-1, cpu=None, rtt=None,
                         post_hot=post_hot))
        print("  scan %s %d/%d" % (arm, r + 1, reps), flush=True)
    with open(out_path, "w") as f:
        f.write("rep,pos,idx,state,cpu,rtt,post_hot\n")
        for r in rows:
            ph = r.get("post_hot")
            f.write("%d,%d,%d,%d,%s,%s,%s\n" % (
                r["rep"], r["pos"], r["idx"], r["state"],
                "" if r["cpu"] is None else r["cpu"],
                "" if r["rtt"] is None else r["rtt"],
                "" if ph is None else "|".join(map(str, ph))))
    print("wrote", out_path, "rows", len(rows), flush=True)
    return rows


def wilson(k, n):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    z = 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (100 * (c - h), 100 * (c + h))


def acc(rows, thr, key):
    ok = 0
    n = 0
    for r in rows:
        if key == "dma":
            v = statistics.median(r["pre"][:8]) if len(r["pre"]) >= 8 else None
        else:
            v = r["cpu"]
        if v is None:
            continue
        ok += ((v < thr) == (r["state"] == 1))
        n += 1
    return n - ok, n, (100 * (n - ok) / n if n else float("nan"))


def make_plot(fresh_cpu, fresh_dma, scan_cpu, scan_dma, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # per-address fresh accuracy
    def per_addr(rows, key):
        out = []
        for i in range(40):
            vals = [r for r in rows if r["idx"] == i]
            if key == "dma":
                vals = [r for r in vals if len(r["pre"]) >= 8]
                ok = sum(1 for r in vals
                         if (statistics.median(r["pre"][:8]) < 98) == (r["state"] == 1))
            else:
                ok = sum(1 for r in vals if (r["cpu"] < 200) == (r["state"] == 1))
            out.append(100.0 * ok / len(vals) if vals else float("nan"))
        return out

    pa_cpu = per_addr(fresh_cpu, "cpu")
    pa_dma = per_addr(fresh_dma, "dma")
    fresh_cpu_err, fresh_cpu_n, fresh_cpu_pct = acc(fresh_cpu, 200, "cpu")
    fresh_dma_err, fresh_dma_n, fresh_dma_pct = acc(fresh_dma, 98, "dma")
    scan_cpu_rows = [r for r in scan_cpu if r["pos"] >= 0]
    scan_dma_rows = [r for r in scan_dma if r["pos"] >= 0]
    scan_cpu_err = sum(1 for r in scan_cpu_rows if (r["cpu"] < 200) != (r["state"] == 1))
    scan_dma_err = sum(1 for r in scan_dma_rows if (r["rtt"] < 98) != (r["state"] == 1))
    scan_cpu_n, scan_dma_n = len(scan_cpu_rows), len(scan_dma_rows)

    # post-scan hot survival
    def survival(rows):
        vals = [x for r in rows if r["pos"] == -1 for x in r["post_hot"]]
        if not vals:
            return float("nan")
        return 100.0 * sum(1 for x in vals if x < 98) / len(vals)

    surv_cpu = survival(scan_cpu)
    surv_dma = survival(scan_dma)

    fig, axes = plt.subplots(1, 3, figsize=(10.0, 3.2),
                             gridspec_kw={"wspace": 0.34})
    ax = axes[0]
    xs = np.arange(40)
    ax.axvspan(-0.5, N_HOT - 0.5, color="0.92", lw=0)
    ax.plot(xs, pa_cpu, "-o", color=BLUE, ms=3.2, lw=1.1, label="CPU rdtscp")
    ax.plot(xs, pa_dma, "-s", color=ORANGE, ms=3.2, lw=1.1, label="PCIe DMA")
    ax.set_xlim(-1, 40)
    ax.set_ylim(0, 105)
    ax.set_xticks([0, 10, 19, 20, 30, 39])
    ax.set_xlabel(f"address index (0–{N_HOT-1} hot, {N_HOT}–39 cold)")
    ax.set_ylabel("per-address correctness (%)")
    ax.set_title("(a) Fresh-state per-address correctness", fontsize=8.0, pad=4)
    ax.legend(fontsize=6.0, loc="lower left")
    ax.grid(alpha=0.2, axis="y")
    ax.text(25, 12, f"CPU overall {fresh_cpu_pct:.2f}% err\n"
                    f"DMA overall {fresh_dma_pct:.2f}% err",
            fontsize=6.0, color="0.35", ha="left")

    ax = axes[1]
    labels = ["fresh\nCPU", "fresh\nDMA", "scan\nCPU", "scan\nDMA"]
    vals = [100 * fresh_cpu_err / fresh_cpu_n if fresh_cpu_n else 0,
            100 * fresh_dma_err / fresh_dma_n if fresh_dma_n else 0,
            100 * scan_cpu_err / scan_cpu_n if scan_cpu_n else 0,
            100 * scan_dma_err / scan_dma_n if scan_dma_n else 0]
    bars = ax.bar(range(4), vals, color=[BLUE, ORANGE, BLUE, ORANGE], width=0.62)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, v + 1.0, f"{v:.1f}%",
                ha="center", va="bottom", fontsize=6.2, fontweight="bold")
    ax.set_xticks(range(4))
    ax.set_xticklabels(labels, fontsize=6.2)
    ax.set_ylim(0, max(10, max(vals) * 1.25 if vals else 10))
    ax.set_ylabel("error (%)")
    ax.set_title("(b) Overall correctness", fontsize=8.0, pad=4)
    ax.grid(alpha=0.2, axis="y")

    ax = axes[2]
    labels = ["CPU scan", "DMA scan"]
    vals = [surv_cpu, surv_dma]
    bars = ax.bar([0, 1], vals, color=[BLUE, ORANGE], width=0.55)
    for b, v in zip(bars, vals):
        ax.text(b.get_x() + b.get_width() / 2, (0 if math.isnan(v) else v) + 2,
                "n/a" if math.isnan(v) else f"{v:.0f}%",
                ha="center", va="bottom", fontsize=7.0, fontweight="bold")
    ax.set_xticks([0, 1])
    ax.set_xticklabels(labels, fontsize=6.5)
    ax.set_ylim(0, 112)
    ax.set_ylabel("hot lines still hot (%)")
    ax.set_title(f"(c) {N_HOT} hot lines after the 40-address scan", fontsize=8.0, pad=4)
    ax.grid(alpha=0.2, axis="y")

    #fig.suptitle("40 same-set addresses (set 6 / slice 8), 20-way LLC",
    #             fontsize=9.2, y=1.00)
    png = out_dir / "fig_probe40_same_set.png"
    pdf = out_dir / "fig_probe40_same_set.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    # per-address CSV and summary
    with open(out_dir / "per_address.csv", "w") as f:
        f.write("idx,state,cpu_correct_pct,dma_correct_pct\n")
        for i in range(40):
            f.write("%d,%d,%.1f,%.1f\n" %
                    (i, 1 if i < N_HOT else 0, pa_cpu[i], pa_dma[i]))

    lines = ["# 40 same-set addresses: CPU rdtscp vs PCIe DMA", ""]
    lines.append("Target set: LLC set 6, CBox slice 8, 20-way. "
                 f"Addresses A0–A{N_HOT-1} are hot, A{N_HOT}–A39 are cold by construction.")
    lines.append("")
    lines.append("| measurement | CPU error | DMA error |")
    lines.append("|---|---:|---:|")
    lines.append(f"| fresh state, per address | **{fresh_cpu_pct:.2f}%** "
                 f"({fresh_cpu_err}/{fresh_cpu_n}) | **{fresh_dma_pct:.2f}%** "
                 f"({fresh_dma_err}/{fresh_dma_n}) |")
    lines.append(f"| sequential 40-address scan | **{100*scan_cpu_err/max(1,scan_cpu_n):.2f}%** "
                 f"({scan_cpu_err}/{scan_cpu_n}) | **{100*scan_dma_err/max(1,scan_dma_n):.2f}%** "
                 f"({scan_dma_err}/{scan_dma_n}) |")
    lines.append("")
    lines.append(f"- After the CPU scan, {surv_cpu:.0f}% of the {N_HOT} hot lines are still hot "
                 f"(DMA recheck).")
    lines.append(f"- After the DMA scan, {surv_dma:.0f}% of the {N_HOT} hot lines are still hot.")
    lines.append("")
    lines.append("The fresh-state rows rebuild the state for every single address. "
                 f"The sequential rows set up the {N_HOT} hot lines once, then scan all 40: "
                 "CPU loads of cold addresses allocate and evict hot lines, while DMA "
                 "reads are non-allocating.")
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines), flush=True)
    print("wrote", png, pdf, out_dir / "per_address.csv", out_dir / "summary.md")


def make_hist(out):
    try:
        import plot_probe40_hist
        plot_probe40_hist.plot_hist(out)
    except Exception as e:
        print("warning: fresh histogram plot failed:", e, flush=True)
    try:
        import plot_probe40_hist
        plot_probe40_hist.plot_seq_hist(out)
    except Exception as e:
        print("warning: sequential histogram plot failed:", e, flush=True)
    try:
        import plot_probe40_hist
        plot_probe40_hist.plot_seq_hist_singlecol(out)
    except Exception as e:
        print("warning: single-column sequential histogram plot failed:", e, flush=True)


def main():
    global N_HOT, HOTN
    ap = argparse.ArgumentParser()
    ap.add_argument("--hot", type=int, default=12,
                    help="number of hot addresses (rest of the 40 are cold)")
    ap.add_argument("--reps", type=int, default=20,
                    help="fresh-state repetitions per address")
    ap.add_argument("--scan-reps", type=int, default=10,
                    help="sequential-scan repetitions")
    ap.add_argument("--quick", action="store_true",
                    help="5 fresh reps and 3 scan reps")
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "probe40_out"))
    ap.add_argument("--skip-collect", action="store_true")
    args = ap.parse_args()
    if args.quick:
        args.reps = 5
        args.scan_reps = 3
    if not (1 <= args.hot <= 20):
        raise SystemExit("--hot must be in 1..20 for a 20-way set")
    N_HOT = args.hot
    HOTN = min(HOTN, N_HOT - 1)
    out = Path(args.out_dir)

    if args.skip_collect:
        fresh_cpu = list(csv.DictReader(open(out / "fresh_cpu.csv")))
        fresh_dma = list(csv.DictReader(open(out / "fresh_dma.csv")))
        for r in fresh_cpu + fresh_dma:
            r["idx"] = int(r["idx"]); r["state"] = int(r["state"])
            r["cpu"] = int(r["cpu"]) if r["cpu"] else -1
            r["pre"] = [int(x) for x in r["pre"].split("|") if x]
        scan_cpu = list(csv.DictReader(open(out / "scan_cpu.csv")))
        scan_dma = list(csv.DictReader(open(out / "scan_dma.csv")))
        for rows in (scan_cpu, scan_dma):
            for r in rows:
                r["rep"] = int(r["rep"]); r["pos"] = int(r["pos"])
                r["idx"] = int(r["idx"]); r["state"] = int(r["state"])
                r["cpu"] = int(r["cpu"]) if r["cpu"] else None
                r["rtt"] = int(r["rtt"]) if r["rtt"] else None
                r["post_hot"] = [int(x) for x in r["post_hot"].split("|") if x]
        make_plot(fresh_cpu, fresh_dma, scan_cpu, scan_dma, out)
        make_hist(out)
        return

    env_args = argparse.Namespace(no_service_stop=False, no_rescan=False,
                                  keep_helper=False)
    state = None
    try:
        state = R.setup_env(env_args)
        gb_v, gb_p = state["gb_v"], state["gb_p"]
        pool, sl = R.load_pool(R.CBOX_MAP, TARGET, 40)
        print(f"\n=== 40 addresses: set {((TARGET >> 6) & 0x7ff)}, slice {sl} ===",
              flush=True)
        print("hot :", " ".join("%#x" % o for o in pool[:N_HOT]), flush=True)
        print("cold:", " ".join("%#x" % o for o in pool[N_HOT:]), flush=True)
        dma = R.Dma()
        out.mkdir(parents=True, exist_ok=True)

        print("\n=== fresh-state CPU arm ===", flush=True)
        fresh_cpu = fresh_arm(dma, gb_v, gb_p, pool, args.reps, 0,
                              out / "fresh_cpu.csv", 2026120501)
        print("\n=== fresh-state DMA arm ===", flush=True)
        fresh_dma = fresh_arm(dma, gb_v, gb_p, pool, args.reps, 8,
                              out / "fresh_dma.csv", 2026120502)
        print("\n=== sequential CPU scan ===", flush=True)
        scan_cpu = scan_arm(dma, gb_v, gb_p, pool, args.scan_reps, "cpu",
                            out / "scan_cpu.csv", 2026120503)
        print("\n=== sequential DMA scan ===", flush=True)
        scan_dma = scan_arm(dma, gb_v, gb_p, pool, args.scan_reps, "dma",
                            out / "scan_dma.csv", 2026120504)
        dma.close()
        print("\n=== analysis and figure ===", flush=True)
        make_plot(fresh_cpu, fresh_dma, scan_cpu, scan_dma, out)
        make_hist(out)
    finally:
        R.restore_env(state, env_args)


if __name__ == "__main__":
    main()
