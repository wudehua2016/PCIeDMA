#!/usr/bin/env python3
"""analyze_dma_r004_v2.py -- corrected statistics layer for dma_runs_r004.

Fixes the round-004 `analyze_dma_r004.py` summary defect: that script printed
the *idle* pooled n in the single `n/grp` column for all three groups, so
`analysis/summary.txt` and `README.md` reported one pooled count for all
groups while the raw probe files contain idle=12 338, attack=11 826,
control=12 247 samples per label.

This script reads ONLY the raw `repN/<group>/probe.csv` files plus the
class map in `repN/plans/plan_<group>.txt`. It never touches DMA, never calls
the board, and never rewrites a raw measurement file. It writes:

  stats_canonical.csv        3 reps x 3 groups x 21 labels = 189 data rows
  stats_canonical_summary.txt  human-readable canonical summary
  analysis/summary.txt       corrected per-group n columns
  analysis/summary_stdout.txt  identical copy of the above (it is the run log)

It also verifies (and refuses to finish if any check fails):

  * per-rep/per-group probe row counts == analysis/counts.txt
  * per-cell n/median/mean/sd/quantiles == analysis/per_line.csv
  * offsets == analysis/offsets.csv
  * per-group n in analysis/summary.json == raw recomputation

Usage:
    python3 analyze_dma_r004_v2.py <data-root>

`<data-root>` is this directory (or a byte-identical copy of it).
"""
import csv
import hashlib
import json
import os
import statistics as st
import sys
from collections import defaultdict

GROUPS = ["idle", "attack", "control"]
EXPECTED_LABELS = ["target"] + [f"ev{i:02d}" for i in range(20)]
UNIT = "tick_16ns"
TOL = 1e-9
QUANT_TOL = 1e-9


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pct(v, p):
    v = sorted(v)
    k = (len(v) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def load_probe(path):
    d = defaultdict(list)
    order = []
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            lab = row["label"]
            if lab not in d:
                order.append(lab)
            d[lab].append(int(row["rtt"]))
    return d, order


def load_class_map(root):
    """Verify all nine plans agree and return {label: class}."""
    cmap = None
    for rep in ("rep1", "rep2", "rep3"):
        for g in GROUPS:
            p = os.path.join(root, rep, "plans", f"plan_{g}.txt")
            cur = {}
            with open(p, newline="") as f:
                for line in f:
                    line = line.rstrip("\n")
                    if not line:
                        continue
                    parts = line.split(",")
                    if len(parts) != 3:
                        raise SystemExit(f"FAIL plan row not label,class,pa: {p}: {line!r}")
                    cur[parts[0]] = parts[1]
            if cmap is None:
                cmap = cur
            elif cur != cmap:
                raise SystemExit(f"FAIL class map differs in {p}")
    if not cmap:
        raise SystemExit("FAIL empty class map")
    return cmap


def read_counts(root):
    out = {}
    with open(os.path.join(root, "analysis", "counts.txt"), newline="") as f:
        for line in f:
            parts = line.split()
            if len(parts) != 4 or not parts[2].startswith("rows="):
                raise SystemExit(f"FAIL unparsable counts.txt line: {line!r}")
            out[(parts[0], parts[1])] = (int(parts[2][5:]), int(parts[3].split("=")[1]))
    return out


def read_per_line(root):
    out = {}
    with open(os.path.join(root, "analysis", "per_line.csv"), newline="") as f:
        for row in csv.DictReader(f):
            out[(row["rep"], row["group"], row["label"])] = row
    return out


def read_offsets(root):
    out = {}
    with open(os.path.join(root, "analysis", "offsets.csv"), newline="") as f:
        for row in csv.DictReader(f):
            out[(row["rep"], row["label"])] = row
    return out


def main(root):
    root = os.path.abspath(root)
    script = os.path.abspath(__file__)
    cmap = load_class_map(root)
    counts = read_counts(root)
    per_line_csv = read_per_line(root)
    offsets_csv = read_offsets(root)
    summary_json = json.load(open(os.path.join(root, "analysis", "summary.json")))

    if set(cmap) != set(EXPECTED_LABELS):
        raise SystemExit(f"FAIL plan label set {sorted(cmap)} != expected 21 labels")

    cells = {}            # (rep, group, label) -> dict(n, median, mean, sd, p05..p95)
    raw = {}              # (label, group) -> pooled raw list
    rep_rows = {}         # (rep, group) -> (rows, nlabels)
    errors = []

    for rep in ("rep1", "rep2", "rep3"):
        for g in GROUPS:
            p = os.path.join(root, rep, g, "probe.csv")
            d, order = load_probe(p)
            if set(order) != set(EXPECTED_LABELS):
                raise SystemExit(f"FAIL label set in {p}: {sorted(order)}")
            tot = sum(len(v) for v in d.values())
            rep_rows[(rep, g)] = (tot, len(d))
            for lab in EXPECTED_LABELS:
                v = d[lab]
                cells[(rep, g, lab)] = dict(
                    n=len(v), median=st.median(v), mean=st.mean(v),
                    sd=st.stdev(v), psd=st.pstdev(v), p05=pct(v, .05),
                    p25=pct(v, .25), p75=pct(v, .75), p95=pct(v, .95))
                raw.setdefault((lab, g), []).extend(v)

    # ---- check 1: counts.txt ----
    for key, (tot, nlab) in sorted(rep_rows.items()):
        if key not in counts:
            errors.append(f"counts.txt missing {key}")
        elif counts[key] != (tot, nlab):
            errors.append(f"counts.txt {key}: file={counts[key]} raw=({tot},{nlab})")

    # ---- check 2: per_line.csv (n/median/mean/sd/quantiles, pstdev there) ----
    checked_pl = 0
    for key, c in cells.items():
        rep, g, lab = key
        row = per_line_csv.get(key)
        if row is None:
            errors.append(f"per_line.csv missing {key}")
            continue
        checked_pl += 1
        pairs = [("n", c["n"], int(row["n"])),
                 ("median", c["median"], float(row["median"])),
                 ("mean", c["mean"], float(row["mean"])),
                 ("sd", c["psd"], float(row["sd"])),
                 ("p05", c["p05"], float(row["p05"])),
                 ("p25", c["p25"], float(row["p25"])),
                 ("p75", c["p75"], float(row["p75"])),
                 ("p95", c["p95"], float(row["p95"]))]
        for name, got, exp in pairs:
            if abs(got - exp) > TOL:
                errors.append(f"per_line.csv {key} {name}: file={exp} raw={got}")
    if len(per_line_csv) != 189:
        errors.append(f"per_line.csv has {len(per_line_csv)} rows, expected 189")

    # ---- check 3: offsets.csv ----
    checked_off = 0
    for rep in ("rep1", "rep2", "rep3"):
        for lab in EXPECTED_LABELS:
            row = offsets_csv.get((rep, lab))
            if row is None:
                errors.append(f"offsets.csv missing {(rep, lab)}")
                continue
            checked_off += 1
            for g in GROUPS:
                got = cells[(rep, g, lab)]["median"]
                exp = float(row[g])
                if abs(got - exp) > TOL:
                    errors.append(f"offsets.csv {(rep, lab)} {g}: file={exp} raw={got}")
                gotm = cells[(rep, g, lab)]["mean"]
                expm = float(row[f"{g}_mean"])
                if abs(gotm - expm) > TOL:
                    errors.append(f"offsets.csv {(rep, lab)} {g}_mean: file={expm} raw={gotm}")
            exp_ai = cells[(rep, "attack", lab)]["median"] - cells[(rep, "idle", lab)]["median"]
            if abs(exp_ai - float(row["attack_minus_idle"])) > TOL:
                errors.append(f"offsets.csv {(rep, lab)} attack_minus_idle mismatch")
            exp_ci = cells[(rep, "control", lab)]["median"] - cells[(rep, "idle", lab)]["median"]
            if abs(exp_ci - float(row["control_minus_idle"])) > TOL:
                errors.append(f"offsets.csv {(rep, lab)} control_minus_idle mismatch")
    if len(offsets_csv) != 63:
        errors.append(f"offsets.csv has {len(offsets_csv)} rows, expected 63")

    # ---- check 4: summary.json per-group n ----
    for lab in EXPECTED_LABELS:
        for g in GROUPS:
            got = len(raw[(lab, g)])
            exp = summary_json["summary"][lab][g]["n"]
            if got != exp:
                errors.append(f"summary.json {lab} {g} n: file={exp} raw={got}")

    if errors:
        print("VERIFICATION FAILED", file=sys.stderr)
        for e in errors:
            print("  " + e, file=sys.stderr)
        raise SystemExit(2)

    # ---- write canonical CSV (189 rows) ----
    csv_path = os.path.join(root, "stats_canonical.csv")
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["label", "class", "group", "rep", "n", "median", "sd",
                    "mean", "p05", "p25", "p75", "p95", "unit"])
        for rep in ("rep1", "rep2", "rep3"):
            for g in GROUPS:
                for lab in EXPECTED_LABELS:
                    c = cells[(rep, g, lab)]
                    w.writerow([lab, cmap[lab], g, rep, c["n"],
                                f"{c['median']:.6f}", f"{c['sd']:.6f}",
                                f"{c['mean']:.6f}", f"{c['p05']:.6f}",
                                f"{c['p25']:.6f}", f"{c['p75']:.6f}",
                                f"{c['p95']:.6f}", UNIT])

    # ---- aggregate helpers ----
    def across_reps(lab, g, field):
        vals = [cells[(rep, g, lab)][field] for rep in ("rep1", "rep2", "rep3")]
        return st.median(vals), st.stdev(vals), vals

    def per_rep_offset(lab, field):
        a = [cells[(rep, "attack", lab)][field] - cells[(rep, "idle", lab)][field]
             for rep in ("rep1", "rep2", "rep3")]
        c = [cells[(rep, "control", lab)][field] - cells[(rep, "idle", lab)][field]
             for rep in ("rep1", "rep2", "rep3")]
        return a, c

    # ---- summary.txt (corrected per-group n) ----
    pooled_n = {g: len(raw[("target", g)]) for g in GROUPS}
    L = []
    L.append("reps=['rep1', 'rep2', 'rep3']")
    L.append("unit: rtt = board driver tick (16 ns/tick), NOT cycles; see NOTES_r004_corrections.md")
    L.append("pooled n per line: idle=%d attack=%d control=%d"
             % (pooled_n["idle"], pooled_n["attack"], pooled_n["control"]))
    L.append("%-8s %6s %6s %6s | %9s %9s %9s | %9s %6s | %9s %6s"
             % ("label", "n_idle", "n_att", "n_ctrl",
                "idle med", "att med", "ctrl med", "att-idle", "sd", "ctrl-idle", "sd"))
    for lab in EXPECTED_LABELS:
        im, isd, _ = across_reps(lab, "idle", "median")
        am, asd, _ = across_reps(lab, "attack", "median")
        cvm, cvsd, _ = across_reps(lab, "control", "median")
        a, c = per_rep_offset(lab, "median")
        L.append("%-8s %6d %6d %6d | %9.2f %9.2f %9.2f | %9.3f %6.3f | %9.3f %6.3f"
                 % (lab, pooled_n["idle"], pooled_n["attack"], pooled_n["control"],
                    im, am, cvm, st.median(a), st.stdev(a), st.median(c), st.stdev(c)))
    L.append("")
    L.append("mean-based offsets (supplementary; medians are integer-quantised)")
    L.append("%-8s | %9s %9s %9s | %9s %6s | %9s %6s"
             % ("label", "idle mean", "att mean", "ctrl mean",
                "att-idle", "sd", "ctrl-idle", "sd"))
    for lab in EXPECTED_LABELS:
        im, _, _ = across_reps(lab, "idle", "mean")
        am, _, _ = across_reps(lab, "attack", "mean")
        cvm, _, _ = across_reps(lab, "control", "mean")
        a, c = per_rep_offset(lab, "mean")
        L.append("%-8s | %9.3f %9.3f %9.3f | %9.3f %6.3f | %9.3f %6.3f"
                 % (lab, im, am, cvm, st.median(a), st.stdev(a),
                    st.median(c), st.stdev(c)))
    text = "\n".join(L) + "\n"
    for name in ("summary.txt", "summary_stdout.txt"):
        with open(os.path.join(root, "analysis", name), "w") as f:
            f.write(text)

    # ---- stats_canonical_summary.txt ----
    S = []
    S.append("dma_runs_r004 canonical statistics (corrected, round 005)")
    S.append("=" * 72)
    S.append("data root : %s" % root)
    S.append("generator : analyze_dma_r004_v2.py  sha256=%s" % sha256(script))
    S.append("generated : %s" % __import__("datetime").datetime.now().isoformat(timespec="seconds"))
    S.append("recompute : python3 analyze_dma_r004_v2.py %s" % root)
    S.append("raw input : repN/{idle,attack,control}/probe.csv (columns time,round,label,class,rtt)")
    S.append("unit      : rtt is the board driver's 16 ns tick (%s in stats_canonical.csv)." % UNIT)
    S.append("            No 'cycles' conversion is asserted anywhere in this layer.")
    S.append("labels    : target (class code) + ev00..ev19 (class data) from repN/plans/plan_*.txt")
    S.append("csv fields: label,class,group,rep,n,median,sd,mean,p05,p25,p75,p95,unit")
    S.append("            median/mean/quantiles = that cell's raw RTT values (ticks);")
    S.append("            sd = sample standard deviation (ddof=1) of that cell's raw values.")
    S.append("")
    S.append("Sample accounting (rows per repetition/group; every label has the same n)")
    S.append("-" * 72)
    S.append("%-6s %-8s %8s %10s" % ("rep", "group", "rows", "rows/label"))
    for rep in ("rep1", "rep2", "rep3"):
        for g in GROUPS:
            tot, nlab = rep_rows[(rep, g)]
            S.append("%-6s %-8s %8d %10d" % (rep, g, tot, tot // nlab))
    S.append("")
    S.append("pooled rows/label: idle=%d  attack=%d  control=%d"
             % (pooled_n["idle"], pooled_n["attack"], pooled_n["control"]))
    S.append("cross-check      : analysis/counts.txt and raw probe.csv agree 9/9 batches,")
    S.append("                   analysis/summary.json per-group n agrees 63/63 cells.")
    S.append("")
    S.append("1. Per-line medians per repetition and per group (ticks)")
    S.append("-" * 72)
    hdr = "%-8s %-6s" % ("label", "class")
    for rep in ("rep1", "rep2", "rep3"):
        hdr += " | %-6s %5s %5s %5s" % (rep, "idl", "att", "ctl")
    hdr += " | %8s %8s %8s" % ("poolidle", "poolatt", "poolctl")
    S.append(hdr)
    for lab in EXPECTED_LABELS:
        row = "%-8s %-6s" % (lab, cmap[lab])
        for rep in ("rep1", "rep2", "rep3"):
            row += " | %-6s %5.0f %5.0f %5.0f" % (
                "", cells[(rep, "idle", lab)]["median"],
                cells[(rep, "attack", lab)]["median"],
                cells[(rep, "control", lab)]["median"])
        row += " | %8.0f %8.0f %8.0f" % (
            st.median(raw[(lab, "idle")]), st.median(raw[(lab, "attack")]),
            st.median(raw[(lab, "control")]))
        S.append(row)
    S.append("")
    S.append("2. Canonical baseline and offsets, median-based")
    S.append("   value = median over the 3 independent reps of that rep's per-line median;")
    S.append("   sd    = sample sd over the same 3 values (not the within-probe sample sd).")
    S.append("-" * 72)
    S.append("%-8s %-6s | %15s %15s %15s | %15s %15s"
             % ("label", "class", "idle med+-sd", "att med+-sd", "ctrl med+-sd",
                "att-idle+-sd", "ctrl-idle+-sd"))
    for lab in EXPECTED_LABELS:
        im, isd, _ = across_reps(lab, "idle", "median")
        am, asd, _ = across_reps(lab, "attack", "median")
        cvm, cvsd, _ = across_reps(lab, "control", "median")
        a, c = per_rep_offset(lab, "median")
        S.append("%-8s %-6s | %7.2f +- %5.2f %7.2f +- %5.2f %7.2f +- %5.2f | %7.2f +- %5.2f %7.2f +- %5.2f"
                 % (lab, cmap[lab], im, isd, am, asd, cvm, cvsd,
                    st.median(a), st.stdev(a), st.median(c), st.stdev(c)))
    S.append("")
    S.append("3. Canonical offsets, mean-based (finer than integer medians)")
    S.append("   per-rep offset = mean(rtt_attack) - mean(rtt_idle) on the same rep;")
    S.append("   table value   = median over the 3 reps, sd = sample sd over the 3 reps.")
    S.append("-" * 72)
    S.append("%-8s %-6s | %15s %15s %15s | %15s | %15s"
             % ("label", "class", "idle mean+-sd", "att mean+-sd", "ctrl mean+-sd",
                "att-idle+-sd", "ctrl-idle+-sd"))
    for lab in EXPECTED_LABELS:
        im, isd, _ = across_reps(lab, "idle", "mean")
        am, asd, _ = across_reps(lab, "attack", "mean")
        cvm, cvsd, _ = across_reps(lab, "control", "mean")
        a, c = per_rep_offset(lab, "mean")
        S.append("%-8s %-6s | %7.3f +- %5.3f %7.3f +- %5.3f %7.3f +- %5.3f | %7.3f +- %5.3f | %7.3f +- %5.3f"
                 % (lab, cmap[lab], im, isd, am, asd, cvm, cvsd,
                    st.median(a), st.stdev(a), st.median(c), st.stdev(c)))
    S.append("")
    S.append("4. Target and 20-line eviction-set summary")
    S.append("-" * 72)
    ev = [f"ev{i:02d}" for i in range(20)]
    ai_mean = [st.median(per_rep_offset(lab, "mean")[0]) for lab in ev]
    ci_mean = [st.median(per_rep_offset(lab, "mean")[1]) for lab in ev]
    ai_sd = [st.stdev(per_rep_offset(lab, "mean")[0]) for lab in ev]
    ci_sd = [st.stdev(per_rep_offset(lab, "mean")[1]) for lab in ev]
    ai_med = [st.median(per_rep_offset(lab, "median")[0]) for lab in ev]
    ci_med = [st.median(per_rep_offset(lab, "median")[1]) for lab in ev]
    S.append("target cT[1350] (class=%s):" % cmap["target"])
    S.append("  median-based offsets: attack-idle %+.3f +- %.3f ; control-idle %+.3f +- %.3f"
             % (st.median(per_rep_offset("target", "median")[0]),
                st.stdev(per_rep_offset("target", "median")[0]),
                st.median(per_rep_offset("target", "median")[1]),
                st.stdev(per_rep_offset("target", "median")[1])))
    S.append("  mean-based offsets  : attack-idle %+.3f +- %.3f ; control-idle %+.3f +- %.3f"
             % (st.median(per_rep_offset("target", "mean")[0]),
                st.stdev(per_rep_offset("target", "mean")[0]),
                st.median(per_rep_offset("target", "mean")[1]),
                st.stdev(per_rep_offset("target", "mean")[1])))
    S.append("20 eviction lines (ev00..ev19, class=data):")
    S.append("  mean-based attack-idle per-line values: median %+.3f, min %+.3f, max %+.3f"
             % (st.median(ai_mean), min(ai_mean), max(ai_mean)))
    S.append("  mean-based control-idle per-line values: median %+.3f, min %+.3f, max %+.3f"
             % (st.median(ci_mean), min(ci_mean), max(ci_mean)))
    S.append("  per-line across-rep sd: attack-idle max %.3f, control-idle max %.3f"
             % (max(ai_sd), max(ci_sd)))
    S.append("  median-based attack-idle per-line values: median %+.3f (range %+.3f .. %+.3f)"
             % (st.median(ai_med), min(ai_med), max(ai_med)))
    S.append("  median-based control-idle per-line values: median %+.3f (range %+.3f .. %+.3f)"
             % (st.median(ci_med), min(ci_med), max(ci_med)))
    S.append("  lines with attack-idle < 0: %d/20 ; lines with |attack-idle| > |control-idle|: %d/20"
             % (sum(1 for v in ai_mean if v < 0),
                sum(1 for a, c in zip(ai_mean, ci_mean) if abs(a) > abs(c))))
    S.append("  lines with attack-idle < control-idle (more negative): %d/20"
             % sum(1 for a, c in zip(ai_mean, ci_mean) if a < c))
    S.append("")
    S.append("5. Verification performed by this run (all passed before writing)")
    S.append("-" * 72)
    S.append("  raw probe rows -> counts.txt      : 9/9 batches")
    S.append("  raw probe cells -> per_line.csv   : %d/189 rows (n,median,mean,sd,p05,p25,p75,p95)" % checked_pl)
    S.append("  raw probe cells -> offsets.csv    : %d/63 rows (medians and means)" % checked_off)
    S.append("  raw probe cells -> summary.json   : 63/63 per-group n")
    S.append("  no DMA read performed by this script; no raw file rewritten.")
    S.append("")
    S.append("6. Control group definition")
    S.append("-" * 72)
    S.append("  control = one `taskset -c 4 bash -c 'while :; do :; done'` busy loop on the")
    S.append("  attacker's socket-0 core, under the same fresh holder, cold-LLC flush and DMA")
    S.append("  probe as the other groups; it never touches evset0.img or the target line.")
    S.append("  idle    = no injected CPU-4/CPU-5 stimulus, but the fresh gate holder (CPU 6)")
    S.append("            and the pre-probe flush_llc sweep (CPU 6) are present, as in every group.")
    S.append("  See control_definition.txt.")
    text2 = "\n".join(S) + "\n"
    with open(os.path.join(root, "stats_canonical_summary.txt"), "w") as f:
        f.write(text2)

    print(text2)
    print("WROTE %s" % csv_path)
    print("WROTE %s" % os.path.join(root, "stats_canonical_summary.txt"))
    print("WROTE %s" % os.path.join(root, "analysis", "summary.txt"))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: analyze_dma_r004_v2.py <data-root>")
    main(sys.argv[1])
