#!/usr/bin/env python3
"""Analyze repeated-read trials: did the cold line C stay cold?

A trial is valid only if the last H read is hot (<98 cycles).  For valid
trials, the C vector is classified as:
  all_miss            : every C read >= 98
  first_miss_later_hit: first C >= 98 and at least one later C < 98
  all_hit             : every C read < 98 (C was not cold at start)
  mixed               : anything else

The minimal claim "DMA miss does not allocate/perturb" is supported when
all_miss dominates and first_miss_later_hit is absent.
"""
import argparse
import glob
import json
import os
import statistics
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HIT_MAX = 98


def classify(rec):
    h = rec.get("hot_rtts") or []
    c = rec.get("cold_rtts") or []
    h_last = h[-1] if h else None
    h_ok = h_last is not None and h_last < HIT_MAX
    if not c:
        return {"valid_h": h_ok, "h_last": h_last, "class": "no_c_data"}
    if not h_ok:
        return {"valid_h": False, "h_last": h_last, "class": "invalid_h"}
    if all(x >= HIT_MAX for x in c):
        cls = "all_miss"
    elif c[0] >= HIT_MAX and any(x < HIT_MAX for x in c[1:]):
        cls = "first_miss_later_hit"
    elif all(x < HIT_MAX for x in c):
        cls = "all_hit"
    else:
        cls = "mixed"
    return {
        "valid_h": True,
        "h_last": h_last,
        "h_first": h[0] if h else None,
        "class": cls,
        "c_first": c[0],
        "c_later_hits": sum(1 for x in c[1:] if x < HIT_MAX),
        "c_mean": round(statistics.mean(c), 3),
        "c_min": min(c),
        "c_max": max(c),
    }


def summarize(records):
    rows = []
    for rec in records:
        d = dict(rec)
        d["classification"] = classify(rec)
        rows.append(d)
    valid = [r for r in rows if r["classification"]["valid_h"]]
    counts = {}
    for r in rows:
        counts[r["classification"]["class"]] = \
            counts.get(r["classification"]["class"], 0) + 1
    valid_counts = {}
    for r in valid:
        valid_counts[r["classification"]["class"]] = \
            valid_counts.get(r["classification"]["class"], 0) + 1
    n_valid = len(valid)
    summary = {
        "trials": len(rows),
        "valid_h_trials": n_valid,
        "invalid_h_trials": len(rows) - n_valid,
        "class_counts_all": counts,
        "class_counts_valid": valid_counts,
        "consistent_cold_fraction":
            (valid_counts.get("all_miss", 0) / n_valid) if n_valid else None,
        "allocation_evidence_fraction":
            (valid_counts.get("first_miss_later_hit", 0) / n_valid) if n_valid else None,
        "all_hit_fraction":
            (valid_counts.get("all_hit", 0) / n_valid) if n_valid else None,
        "trials_detail": [{
            "trial": r.get("trial"), "class": r["classification"]["class"],
            "h_last": r["classification"].get("h_last"),
            "c_first": r["classification"].get("c_first"),
            "c_later_hits": r["classification"].get("c_later_hits"),
            "c_rtts": r.get("cold_rtts"),
        } for r in rows],
    }
    if n_valid and summary["allocation_evidence_fraction"] == 0 \
            and summary["all_hit_fraction"] == 0:
        summary["verdict"] = "no_allocation_evidence"
    elif summary["allocation_evidence_fraction"]:
        summary["verdict"] = "allocation_or_state_change_observed"
    elif summary["all_hit_fraction"]:
        summary["verdict"] = "cold_baseline_invalid"
    else:
        summary["verdict"] = "insufficient_data"
    return summary


def load_records(run_dir):
    records = []
    for path in sorted(glob.glob(os.path.join(run_dir, "trials", "*.json"))):
        try:
            with open(path, "r", encoding="utf-8") as f:
                records.append(json.load(f))
        except (OSError, ValueError):
            continue
    return records


def plot(records, summary, outdir):
    os.makedirs(outdir, exist_ok=True)
    valid = [r for r in records if classify(r)["valid_h"]]
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.5))
    ax0, ax1 = axes

    # C RTT vs sample index
    for rec in valid:
        c = rec.get("cold_rtts") or []
        ax0.plot(range(1, len(c) + 1), c, color="gray", alpha=0.25, linewidth=0.8)
    if valid:
        maxk = max(len(r.get("cold_rtts") or []) for r in valid)
        xs, means, medians = [], [], []
        for k in range(maxk):
            vals = [r["cold_rtts"][k] for r in valid if len(r["cold_rtts"]) > k]
            if vals:
                xs.append(k + 1)
                means.append(statistics.mean(vals))
                medians.append(statistics.median(vals))
        ax0.plot(xs, means, color="tab:blue", marker="o", linewidth=2,
                 label="C mean")
        ax0.plot(xs, medians, color="tab:orange", marker=".", linestyle="--",
                 label="C median")
    ax0.axhline(HIT_MAX, color="green", linestyle=":", linewidth=1,
                label="hit threshold %d" % HIT_MAX)
    ax0.set_xlabel("C read index")
    ax0.set_ylabel("RTT (board cycles)")
    ax0.set_title("Cold C repeated reads (valid trials)")
    ax0.legend(fontsize=8)

    # classification counts + H control
    labels = ["all_miss", "first_miss_later_hit", "all_hit", "mixed",
              "invalid_h"]
    counts = [summary["class_counts_all"].get(x, 0) for x in labels]
    colors = ["steelblue", "crimson", "orange", "gray", "darkred"]
    ax1.bar(range(len(labels)), counts, color=colors)
    ax1.set_xticks(range(len(labels)))
    ax1.set_xticklabels(labels, rotation=20, ha="right", fontsize=8)
    ax1.set_ylabel("trials")
    ax1.set_title("Trial classification")
    for i, v in enumerate(counts):
        ax1.text(i, v, str(v), ha="center", va="bottom", fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(outdir, "repeat_rtt.png"), dpi=160)
    plt.close(fig)

    # H last distribution
    fig, ax = plt.subplots(figsize=(6, 4.5))
    hv = [classify(r)["h_last"] for r in records if classify(r)["h_last"] is not None]
    if hv:
        ax.hist(hv, bins=10, color="steelblue", edgecolor="black")
        ax.axvline(HIT_MAX, color="green", linestyle=":", label="hit threshold")
        ax.legend(fontsize=8)
    ax.set_xlabel("last H RTT")
    ax.set_ylabel("trials")
    ax.set_title("Hot control H")
    fig.tight_layout()
    fig.savefig(os.path.join(outdir, "hot_control.png"), dpi=160)
    plt.close(fig)


def write_md(summary, path):
    lines = ["# Repeated-read probe summary", ""]
    lines.append("- trials: %d" % summary["trials"])
    lines.append("- valid H trials: %d" % summary["valid_h_trials"])
    lines.append("- invalid H trials: %d" % summary["invalid_h_trials"])
    lines.append("- verdict: **%s**" % summary["verdict"])
    lines.append("")
    lines.append("| class | all trials | valid trials |")
    lines.append("|---|---:|---:|")
    for k in ("all_miss", "first_miss_later_hit", "all_hit", "mixed",
              "invalid_h", "no_c_data"):
        lines.append("| %s | %d | %d |" % (
            k, summary["class_counts_all"].get(k, 0),
            summary["class_counts_valid"].get(k, 0)))
    lines.append("")
    if summary["consistent_cold_fraction"] is not None:
        lines.append("- consistent cold: %.1f%%" %
                     (100.0 * summary["consistent_cold_fraction"]))
        lines.append("- allocation evidence: %.1f%%" %
                     (100.0 * summary["allocation_evidence_fraction"]))
        lines.append("- all-hit (invalid cold baseline): %.1f%%" %
                     (100.0 * summary["all_hit_fraction"]))
    lines.append("")
    lines.append("## Per-trial")
    lines.append("")
    lines.append("| trial | class | H last | C first | C later hits | C RTTs |")
    lines.append("|---:|---|---:|---:|---:|---|")
    for d in summary["trials_detail"]:
        lines.append("| %s | %s | %s | %s | %s | %s |" % (
            d["trial"], d["class"], d["h_last"], d["c_first"],
            d["c_later_hits"], d["c_rtts"]))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def analyze_run(run_dir):
    records = load_records(run_dir)
    if not records:
        raise SystemExit("no trial JSONs under %s/trials" % run_dir)
    summary = summarize(records)
    plot(records, summary, run_dir)
    with open(os.path.join(run_dir, "repeat_summary.json"), "w",
              encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
        f.write("\n")
    write_md(summary, os.path.join(run_dir, "repeat_summary.md"))
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", required=True)
    args = ap.parse_args(argv)
    summary = analyze_run(args.run)
    print("verdict:", summary["verdict"])
    print("valid H trials:", summary["valid_h_trials"])
    print("class counts:", summary["class_counts_valid"])
    print("wrote", os.path.join(args.run, "repeat_rtt.png"))
    print("wrote", os.path.join(args.run, "repeat_summary.md"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
