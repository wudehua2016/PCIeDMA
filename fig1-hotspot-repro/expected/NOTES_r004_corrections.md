# NOTES_r004_corrections.md — derived-statistics corrections (round 005)

Scope: repair the **derived statistics layer** of the round-004 DMA dataset
`data/attack-hotspots-code/dma_runs_r004/`. No DMA read was performed, no gate
or READY/manifest/verify/plan record was touched, and no raw `probe.csv` was
modified. `data/SC14_SOCKET0_ATTACK_FIX.md` and
`data/SC15_FINAL_VERDICT.md` were **not** written in this round.

## 1. What was wrong (round-004 audit findings)

### 1.1 `n/grp` printed the idle count for every group

`analyze_dma_r004.py` computes the correct per-group `n` into `summary.json`
and `per_line.csv`, but the text table printed only `s['idle']['n']` in a
single `n/grp` column. Result: all 21 rows said `12338` even though the raw
probe files contain

| group | pooled samples per label | per repetition (rep1 / rep2 / rep3) |
|---|---:|---|
| idle | **12 338** | 3 773 + 4 713 + 3 852 |
| attack | **11 826** | 3 773 + 3 968 + 4 085 |
| control | **12 247** | 4 246 + 3 831 + 4 170 |

`analysis/counts.txt` (rows per rep/group) and the raw `probe.csv` files were
always correct; only the rendering and the README sentence were wrong.

### 1.2 `control_definition.txt` said idle had "no process"

The old text said `idle = no experiment process at all on CPU 2-7`. That
contradicts `scripts/run_group.sh`: in **every** group, the fresh gate holder
keeps running (CPU 6) and `flush_llc 128 6` runs immediately before the probe
(CPU 6). What distinguishes idle is that **no CPU-4/CPU-5 stimulus** is
injected (no victim, no attacker, no busy loop). The corrected wording in
`control_definition.txt` now says exactly that and is consistent with
`plans/`, `meta.txt` and the verify logs.

**Frozen copies:** `rep1/control_definition.txt`, `rep2/control_definition.txt`
and `rep3/control_definition.txt` are byte-frozen copies written before each
repetition's control batch. They still contain the superseded "no experiment
process" sentence and are deliberately **not** edited: changing a
measurement-time record after the fact would falsify provenance, and those
copies must stay byte-identical to `/tmp/opencode/dma_measure_r004/repN/`.
They are deprecated as definitions; the authoritative, corrected definition is
the top-level `control_definition.txt` summarised here and in
`stats_canonical_summary.txt` §6.

### 1.3 Deprecated wording / values (kept only here and in `.orig`)

The following strings are **deprecated** and must not be consumed:

* `"每组 12 338"` / a single `n/grp = 12338` for all groups (wrong; use the
  per-group table above);
* `"idle = no experiment process at all on CPU 2-7"` / `"idle 无进程"` (wrong;
  idle = no injected CPU-4/CPU-5 stimulus, holder + flush still present);
* `data/SC14_SOCKET0_ATTACK_FIX.md` still contains `FPR 1.19 %`; that file is
  out of scope this round and the value is **not** used anywhere here. The
  audited P+P FPR source is round 001 (see §2).

## 2. rep1 attack-with-DMA FPR 100 % is not P+P evidence

`analysis/attack_metrics.csv` row `rep1,attack_with_dma` reports FPR = 1.0.
This is a **measurement-window observer effect**, not the P+P detector's
false-positive rate: the concurrent DMA probe inflated rep1's truth0
`slow_hops` (mean 4.68, max hop median 320 vs 124 without DMA), so the
`slow_hops` threshold is meaningless in that one window. It must **not** be
quoted as P+P performance.

P+P performance is quoted **only** from the audited round-001 five 20 000-sample
runs (`flushprime`, `rep2`, `rep3`, `repA`, `repB`):

* pooled `truth1 = 50 205`, `truth0 = 49 795`, **TPR = 100 %**, **FPR = 0.44 %**
  (tp = 50 205, fp = 220);
* per-run FPR 0.16 % / 0.22 % / 0.50 % / 0.52 % / 0.80 %;
* source: `/tmp/opencode/diag_round001/runs/fixed_real_20000_*/atk.csv`,
  `/tmp/opencode/diag_round001/run_summary.txt`,
  `/tmp/opencode/diag_round001/quantile_table.txt` (audited round 001).

The `rep1/attack_nodma` 20 000-sample run (FPR 0.15 %) is a same-binary sanity
run showing the attack still works without DMA; like rep2/rep3 `attack_nodma`
it is **not** part of the five-run audited P+P figure.

## 3. RTT unit: 16 ns tick, not cycles

The board's `/tmp/probe_series2.py` prints the driver's raw RTT counter. One
count is **16 ns**, so the raw `rtt` values are ticks, not cycles. All canonical
files therefore use `unit = tick_16ns` and assert no cycle conversion. If a
report ever converts to cycles it must state the clock used and show the raw
tick values next to the converted ones. Do not silently relabel ticks as
"cycles".

## 4. AER count is a line count, not an event count

`grep -c AER` on dmesg returns **10 lines** before, during and after round 004.
Ten lines are not ten events: they are the two pre-session events at dmesg
timestamps `459621` and `493749`, with multi-line AER output. Reports must say
"10 AER log lines" (or "no new AER lines") and never "10 AER events".

## 5. `scratch/` pilots are excluded

These three pilot directories under `/tmp/opencode/dma_measure_r004/scratch/`
are **not** part of the dataset and were not read by the canonical analysis:

* `rep1_explore`
* `rep1_aborted_attack`
* `rep1_control_pilot`

Only `rep1/{idle,attack,control}/probe.csv`, `rep2/...`, `rep3/...` and their
gate/verify/plan records are consumed. Nothing from `scratch/` is copied into
`dma_runs_r004/`.

## 6. Files changed in round 005 (with before/after sha256)

Before editing, the pre-correction files were copied to `*.orig` (these are the
only places where the old text survives besides this note):

| file | sha256 (`.orig`, pre-correction) | sha256 (corrected) |
|---|---|---|
| `analysis/summary.txt` | `993e1eb9b79799f3491ee3845c1b47d092c826cb0c50d0597dc50bec1efd4b52` | `3ad2f333f43c2e311c11b62395e3dc1e5ee1e19e321fe01c4b178b5bd24d9924` |
| `analysis/summary_stdout.txt` | `a3e6400ccd7811731cb343a55ca2e0472911537ebd94035b3462811b09e6cad9` | `3ad2f333f43c2e311c11b62395e3dc1e5ee1e19e321fe01c4b178b5bd24d9924` |
| `README.md` | `17af8f9386afcf5e73509909f35d1f21b5c5844bf153c7177bcc2512f622c370` | `e6d4df96e7d07da60cd2165cfa750a05e461b1917ce7e2f9cbc2af697eec5635` |
| `control_definition.txt` | `967b2a1b4bbee8b08a46f128a698b436b8176bb4801d47c58c5ab47d1aef06c4` | `a271464a0b8da005b6a09fcd8646ade0d293f4143511e4c9a45528c3e2fa2940` |

New files:

| file | sha256 |
|---|---|
| `analyze_dma_r004_v2.py` | `505a978c7ed14296eecafb8060de5fb0d439d1c97d5709601a5d9e1e068042cc` |
| `stats_canonical.csv` | see `sha256sums.txt` (regenerated after this note) |
| `stats_canonical_summary.txt` | see `sha256sums.txt` (regenerated after this note) |
| `NOTES_r004_corrections.md` | this file |

Unchanged derived files (verified byte-identical to the pre-round snapshot):
`analysis/per_line.csv` `8c10a227…dedca`, `analysis/offsets.csv`
`81f2e0dc…2214e`, `analysis/counts.txt` `199c5bc4…c23a`,
`analysis/summary.json` `4dcda8e0…2712`, `analysis/attack_metrics.csv`
`7226ddbd…70fe`. Their values were recomputed from raw `probe.csv` and matched.

### Change log

1. **`analyze_dma_r004_v2.py` (new).** Reads only raw `probe.csv` and the
   `label,class,pa` plans; verifies `counts.txt` (9/9 batches),
   `per_line.csv` (189/189 rows), `offsets.csv` (63/63 rows) and
   `summary.json` (63/63 per-group `n`); writes `stats_canonical.csv`,
   `stats_canonical_summary.txt`, and the corrected
   `analysis/summary.txt` / `analysis/summary_stdout.txt`. It exits non-zero
   without writing if any check fails.
2. **`analysis/summary.txt` + `analysis/summary_stdout.txt` (regenerated).**
   The single `n/grp` column is replaced by `n_idle`, `n_att`, `n_ctrl`
   (12 338 / 11 826 / 12 247). A unit line states rtt = 16 ns tick. The
   median-based and mean-based tables keep the old cross-rep convention.
3. **`README.md` (corrected).** "12 338 per group" replaced by the per-group
   counts; layout now lists the canonical files; reproduce section points at
   `analyze_dma_r004_v2.py`; ticks explicitly 16 ns; AER wording fixed.
4. **`control_definition.txt` (corrected).** idle is defined by the absence of
   CPU-4/CPU-5 stimulus, not by the absence of processes; holder and flush are
   acknowledged for all groups.
5. **`stats_canonical.csv` (new).** 189 data rows = 3 reps × 3 groups × 21
   labels. Columns: `label,class,group,rep,n,median,sd,mean,p05,p25,p75,p95,unit`.
   `median`/`mean`/quantiles in 16 ns ticks; `sd` is the **sample** standard
   deviation (ddof = 1) of that cell's raw RTT values.
6. **`stats_canonical_summary.txt` (new).** Sample accounting (rows per
   rep/group), per-rep per-line medians, canonical median-based baseline and
   offsets, mean-based offsets, target + 20-line aggregate, and the list of
   verification checks.

## 7. Canonical numbers this layer produces (ticks)

Median-based (median over the 3 reps of each rep's per-line median; sd = sample
sd over those 3 values):

* target `cT[1350]`: idle 100.00 ± 0.00, attack 98.00 ± 0.00,
  control 98.00 ± 0.00; attack−idle −2.00 ± 0.00, control−idle −2.00 ± 0.00;
* 20 eviction lines: attack−idle −5.00 (per-line range −6.00 … −5.00),
  control−idle −2.00 (per-line range −2.00 … −1.00).

Mean-based (per-rep mean difference, then median/sd over the 3 reps):

* target: attack−idle **−2.708 ± 0.058**, control−idle **−1.628 ± 0.112**;
* 20 eviction lines: attack−idle per-line values **median −6.179**, range
  −6.439 … −5.109, max per-line across-rep sd 0.571; control−idle **median
  −1.725**, range −1.905 … −1.594, max sd 0.192;
* all 20 lines have attack−idle < 0 (20/20), |attack−idle| > |control−idle|
  (20/20) and attack−idle more negative than control−idle (20/20).

These are the only numbers the next round may quote from this dataset; every
row is recomputable with the command in §8.

## 8. Reproduce / verify

```bash
cd /home/riscv/nanoBench/data/attack-hotspots-code/dma_runs_r004

# 1) regenerate canonical stats (verifies counts/per_line/offsets/summary.json
#    against raw probe.csv first, exits non-zero on any mismatch)
python3 analyze_dma_r004_v2.py .

# 2) refresh and check the persisted hashes
find . -type f ! -name sha256sums.txt -print0 | sort -z | xargs -0 sha256sum > sha256sums.txt
sha256sum -c sha256sums.txt

# 3) confirm the temporary and persisted trees are still byte-identical
for r in rep1 rep2 rep3; do diff -r "$r" "/tmp/opencode/dma_measure_r004/$r"; done
```

Raw files are never written by the script; step 1 is read-only with respect to
`repN/*/probe.csv`, gate/READY/manifest/verify/plan records.

Round-005 read-only health snapshots are kept in `health/round005_pre.txt`,
`health/round005_post.txt` and the two `health/round005_*_slice_probe.txt`
files. No DMA read was issued for them. The "processes" section of the pre
snapshot contains one line that is the health shell command matching its own
command line in `pgrep -af`; the post snapshot uses `pgrep -x` and shows no
`sender_sync` / `attack_sync_s0` / holder. Both snapshots show the link at
`2.5GT/s x1 (ok)`, the same 10 AER log lines (no new lines), `schemata`
unchanged, `HugePages_Total=200`, and `slice_probe` argmax `s0_cbox1`.
