# Clean6 reproduction (2026-12-06)

This directory reproduces the data behind `data/CLEAN_HOTSPOT_RESULTS.md`
and performs one fresh clean6 collection on the same host/board.

The paper's original files were not modified.

## 1. What was reproduced

Two things were done:

1. **Re-ran the analysis on the archived raw CSVs.**
   The archived `data/timeseries6_*.csv` (39 files, 13 cases × 3 reps,
   collected 2026-11-27) regenerate the checked-in `CLEAN_HOTSPOT_RESULTS.md`
   exactly:

   ```text
   target 12/12, fastbin 3/3, stack 9/9
   strict FP 4/15, excluding mmap 1/12
   ```

   The regenerated copy is in `data/CLEAN_HOTSPOT_RESULTS.md`;
   the original paper file was not touched.

2. **Re-collected the whole clean6 dataset on 2026-12-06.**
   Same protocol, same host and board, 3 repetitions per case, 8 s series.
   The new data are in `run_20261206/data/timeseries6_repro_*.csv`.

   The new result is:

   ```text
   target 12/12, fastbin 3/3, stack 9/9
   strict FP 5/15, excluding mmap 2/12
   ```

## 2. Where the original data came from

The archived raw files are:

```text
/home/riscv/paper/20250916-dma/upload/data/timeseries6_*.csv
```

They were written on 2026-11-27 between 20:55 and 21:01, by:

```text
data/attack-hotspots-code/run_clean_hotspot.sh
```

which calls:

- `collect2.py` for heap/control cases:
  `tcache`, `fastbin`, `unlink`, `spirit`, `largebin`,
  `idle`, `benign`, `benign_fb`;
- `collect_stack.py` for `stack01`, `stack02`, `overflow1`;
- `collect_busy.py` for `busy`, `busy_mmap`;
- `analyze_clean6.py` to produce `CLEAN_HOTSPOT_RESULTS.md`.

The collection path is:

```text
host riscv-desktop (166.111.238.139)
  -> start workload pinned to CPU 0
  -> make_targets2.py: resolve VA -> PA and emit label,class,pa
  -> ssh to Zynq board bionic-armhf (166.111.238.97)
  -> probe_series2.py: DMA reads /dev/zc_dma_mem_0, record RTT
  -> CSV: time,round,label,class,rtt
```

`make_targets2.py` selects the four semantic channels:

- `alloc`: libc allocator code pages (`malloc`, `int_malloc`, `free`, `int_free`);
- `bin`: the test binary's text pages (`bin_text0/1`);
- `heap`: heap chunk addresses exported by the workload (`chunk00...`);
- `target`: an out-of-heap target page exported by the workload;
- `cold`: cold code/data controls.

`probe_series2.py` probes every target in random order per round.
`analyze_clean6.py` computes, for each round, the cold-line median RTT `B`,
marks a sample resident when `B - RTT >= 5` ticks (80 ns), and aggregates
per-channel hot ratios over 0.5 s windows in 2.25–4.5 s.

## 3. How to reproduce

### 3.1 Re-run the analysis from the archived CSVs

```bash
cd /home/riscv/PCIeDMA/clean6-repro-20261206

python3 /home/riscv/paper/20250916-dma/upload/data/attack-hotspots-code/analyze_clean6.py \
  --prefix timeseries6 \
  --data-dir data \
  --fig-dir figs \
  --json analysis/clean6_check.json \
  --label "reproduced from archived timeseries6_*.csv (2026-11-27)"
```

This writes `data/CLEAN_HOTSPOT_RESULTS.md` and `figs/clean_hotspot_zh.*`
inside this reproduction directory, not into the paper directory.

### 3.2 Full re-collection

Prerequisites:

- host can `sudo -n` run the workloads and `make_targets2.py`;
- board `166.111.238.97` is reachable, with `/dev/zc_dma_mem_0`;
- `/tmp/opencode` contains the built workloads:
  `a_tcache`, `a_fastbin`, `a_unlink`, `a_spirit`, `a_largebin`,
  `w_idle`, `w_benign`, `w_benign_fb`, `busy`, `busy_mmap`,
  `overflowme_hold`, `libshim.so`, `flush_prog`,
  `probe_series2.py`, `make_targets2.py`;
- `easy-linux-pwn` stack binaries exist.

Run:

```bash
bash /home/riscv/PCIeDMA/clean6-repro-20261206/scripts/run_clean6_repro.sh
```

The script:

1. stops `nginx`, `redis-server`, `mysql` (and restarts only those that were active);
2. runs 8 heap/control cases × 3 reps;
3. runs 3 stack cases × 3 reps;
4. runs `busy` and `busy_mmap` × 3 reps;
5. runs `analyze_clean6.py` on the new prefix `timeseries6_repro`;
6. writes to `run_20261206/`.

It takes roughly 8–10 minutes.

## 4. Results

### 4.1 Per-case hot ratios

Archived 2026-11-27 / re-collected 2026-12-06:

| Workload | alloc | bin | heap | target |
|---|---:|---:|---:|---:|
| idle | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| benign malloc | 98 / 98 | 43 / 49 | 27 / 57 | 0 / 0 |
| benign calloc | 72 / 71 | 0 / 0 | 23 / 32 | 0 / 0 |
| mmap pool | 0 / 0 | 0 / 0 | 0 / 0 | 34 / 55 |
| busy loop | 0 / 0 | 11 / 19 | 0 / 0 | 0 / 0 |
| fastbin | 83 / 75 | 1 / 0 | 30 / 31 | 0 / 0 |
| stack-01 | 0 / 0 | 45 / 50 | 0 / 0 | 0 / 0 |
| stack-02 | 0 / 0 | 13 / 64 | 0 / 0 | 0 / 0 |
| overflowme | 0 / 0 | 10 / 48 | 0 / 0 | 0 / 0 |
| tcache | 92 / 95 | 28 / 20 | 35 / 31 | 39 / 31 |
| unlink | 49 / 55 | 33 / 33 | 35 / 48 | 51 / 61 |
| spirit | 65 / 62 | 33 / 31 | 47 / 35 | 45 / 39 |
| largebin | 45 / 46 | 33 / 30 | 46 / 28 | 47 / 71 |

### 4.2 Classification counts

| Metric | Archived 2026-11-27 | Re-collected 2026-12-06 |
|---|---:|---:|
| target-based heap recall | 12/12 | 12/12 |
| fastbin candidate recall | 3/3 | 3/3 |
| stack recall | 9/9 | 9/9 |
| strict FP | 4/15 = 27% | 5/15 = 33% |
| strict FP excluding mmap | 1/12 = 8% | 2/12 = 17% |
| candidate FP (`calloc_path`) | 3/15 = 20% | 3/15 = 20% |

### 4.3 The paper-era figure is the most optimistic of the three

| Dataset | strict FP | excl. mmap |
|---|---:|---:|
| paper-era figure (Panel c) | 3/15 = 20% | 0/12 = 0% |
| archived `timeseries6_*` | 4/15 = 27% | 1/12 = 8% |
| this re-collection | 5/15 = 33% | 2/12 = 17% |

The labels stay stable, but the feature values and false-positive rate move
between collections. In particular:

- `stack-02 bin`: 13% → 64%;
- `overflowme bin`: 10% → 48%;
- `largebin target`: 47% → 71%;
- `benign malloc heap`: 27% → 57%;
- `mmap pool target`: 34% → 55%;
- `busy loop bin`: 11% → 19%.

This is why the figure should not present only the paper-era clean6 numbers as
a stable result.

## 5. Figures

The main single-figure version is the per-case signature heatmap:

```text
figs/clean6_signature_heatmap.png/.pdf
```

It directly encodes the table:

- rows: tcache, unlink, spirit, largebin, fastbin, stack-01, stack-02,
  overflowme, benign, busy, mmap pool;
- columns: `alloc`, `bin`, `heap`, `target`;
- cell values: mean hot ratio (%);
- row groups: target heap / fastbin / stack / benign controls.

The summary-bar and four-panel versions remain available as supplementary
material:

```text
figs/clean6_table_summary.png/.pdf
figs/clean6_repro_summary.png/.pdf
figs/clean6_repro_summary_singlecol.png/.pdf
```

Plot scripts:

```bash
python3 scripts/plot_clean6_signature_heatmap.py  # main single heatmap
python3 scripts/plot_clean6_table_summary.py      # summary bars
python3 scripts/plot_clean6_repro_summary.py      # 4-panel supplement
```

Inputs:

```text
analysis/signature_archived.csv
analysis/per_case_comparison.csv
analysis/summary_metrics.csv
```

## 6. Caveats

1. **The re-collection is not a perfectly clean machine.**
   `gb_prime` was running on CPU 3 during the run, and the OpenCode/agent
   processes were present. The clean6 protocol only stops nginx/redis/mysql
   and checks a small set of named background processes. CPU 0 was pinned for
   the workloads, but the LLC is shared.
2. **One re-collection only.** The 2026-11-27 archive and this 2026-12-06 run
   are two samples, not a distribution.
3. **These are synthetic microbenchmarks**, not real applications:
   `w_idle`, `w_benign`, `w_benign_fb`, `busy`, `busy_mmap`, and CTF-style
   heap/stack primitives. The benchmark is designed to expose boundaries,
   not to estimate real-world FPR.
4. **`CLEAN_HOTSPOT_RESULTS.md` in the paper directory is the latest archived
   analysis (4/15, 1/12), not the paper-era figure (3/15, 0/12).**
   The figure's `faithful` variant uses the older paper-era numbers.
5. **The 100% recall numbers are clean-environment, same-source results.**
   They do not mean the classifier is a general malicious-binary detector.

## 7. File map

```text
clean6-repro-20261206/
├── data/                               archived CSVs + re-run analysis
│   ├── timeseries6_*.csv               copied from paper data (39 files)
│   └── CLEAN_HOTSPOT_RESULTS.md        regenerated copy
├── analysis/
│   ├── clean6_check.json               archived analysis summary
│   ├── clean6_analyze.log              analysis log
│   ├── comparison.md                   old/new comparison
│   ├── signature_archived.csv          main heatmap input (11 rows)
│   ├── per_case_comparison.csv         plot input: per-case hot ratios
│   └── summary_metrics.csv             plot input: FP/recall counts
├── figs/
│   ├── clean_hotspot_zh.png/.pdf       archived-data analysis figure
│   ├── clean6_signature_heatmap.png/.pdf  main single-figure signature heatmap
│   ├── clean6_table_summary.png/.pdf   summary-bar version
│   └── clean6_repro_summary*.png/.pdf  supplementary comparison figures
├── run_20261206/
│   ├── data/                           new raw CSVs + new markdown
│   ├── figs/                           new figures
│   └── analysis/clean6_repro.json      new summary
└── scripts/
    ├── run_clean6_repro.sh             full re-collection runner
    ├── collect2.py / collect_stack.py / collect_busy.py
    ├── analyze_clean6.py
    ├── plot_clean6_signature_heatmap.py  main single heatmap
    ├── plot_clean6_table_summary.py      summary-bar chart
    └── plot_clean6_repro_summary.py      supplementary 4-panel chart
```

## 8. Bottom line

Yes, the data can be reproduced.

- Re-running the analysis on the archived CSVs reproduces
  `CLEAN_HOTSPOT_RESULTS.md` exactly.
- A fresh clean6 collection reproduces the same **qualitative** classification
  result: target-based heap 12/12, fastbin candidate 3/3, stack 9/9.
- But the **quantitative feature values** and the **false-positive rate** move:
  strict FP goes from 4/15 to 5/15, and excluding mmap from 1/12 to 2/12.
- The paper-era figure (3/15, 0/12) is more optimistic than both the archived
  data and the new run.

This supports the "ruler, not judge" framing: clean6 shows that the tested
synthetic primitives are separable in a controlled setting, not that LLC
hotspots provide a stable malicious-binary classifier.
