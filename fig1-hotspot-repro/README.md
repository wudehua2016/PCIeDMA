# Fig. 1 hotspot reproduction bundle

This bundle collects the code and scripts needed to reproduce the three-panel
hotspot figure:

```text
/home/riscv/paper/20250916-dma/upload/figs/academic/fig1_fixed.png
```

It is a **reproduction bundle**, not a new implementation. The original
scripts are copied from:

```text
/home/riscv/paper/20250916-dma/upload/data/attack-hotspots-code/
/home/riscv/paper/20250916-dma/upload/figs/academic/
```

The raw time-series CSVs and the audited DMA batches are intentionally **not**
copied here because they are large (hundreds of MB). The wrapper points at the
original locations by default.

---

## 1. What is in this bundle

```text
fig1-hotspot-repro/
├── README.md
├── run_repro.sh                         # wrapper; sets paths and calls reproduce_fig1.sh
├── code/
│   └── attack-hotspots-code/            # copied collectors + analyzers + C helpers
│       ├── reproduce_fig1.sh            # main reproduction driver (patched paths/key)
│       ├── collect2.py
│       ├── collect_stack.py
│       ├── collect_busy.py
│       ├── collect_benign.py
│       ├── collect_servers.py
│       ├── collect_s0.py
│       ├── collect_kernel.py
│       ├── analyze_clean6.py
│       ├── analyze_spray.py
│       ├── analyze_staged.py
│       ├── classify_hotspots.py
│       ├── classify_servers.py
│       ├── fpr_eval.py
│       ├── analyze_mixed.py
│       ├── analyze_mixed_precision.py
│       ├── plot_kernel.py
│       ├── probe_series2.py             # board-side sampler
│       ├── build_all.sh
│       ├── run_clean_hotspot.sh
│       ├── run_spray_collect.sh
│       ├── w_spray.c
│       ├── w_tcache.c / w_fastbin.c / ...
│       └── ...
├── figs/
│   ├── academic/
│   │   └── plot_fig1_summary.py         # plotting script; does NOT re-read CSV
│   └── ...                              # analysis figures are written here
├── expected/
│   ├── fig1_fixed.png                   # expected paper-era figure
│   ├── fig1_current.png                 # latest re-collection variant
│   ├── fig1_repro.png                   # faithful (old annotation) variant
│   ├── HOTSPOT_EXPERIMENTS_SUMMARY.md
│   ├── CLEAN_HOTSPOT_RESULTS.md
│   ├── SPRAY_RESULTS.md
│   ├── SC13_SOCKET0_RESULTS.md
│   ├── HOTSPOT_CLASSIFIER_RESULTS.md
│   ├── FPR_EVAL_RESULTS.md
│   ├── ATTACK_HOTSPOT_RESULTS.md
│   ├── stats_canonical.csv              # panel (b) canonical statistics
│   └── stats_canonical_summary.txt
├── data/
│   └── README.md                        # where raw data must live
└── MANIFEST.sha256
```

`reproduce_fig1.sh` is copied from the original tree and patched only for:

- configurable `UPLOAD`, `DATA`, `FIGDIR`, `FDIR`, `DMA_ROOT`;
- SSH key authentication instead of the original hard-coded board password.

The analysis logic is unchanged.

---

## 2. Quick start: analysis only, no board

This is the recommended first step. It re-analyzes the existing CSVs and
checks the figure values.

```bash
cd /home/riscv/PCIeDMA/fig1-hotspot-repro

# 1. Check the data and print matches figure (a/b/c): YES/NO
./run_repro.sh --stage verify

# 2. Rebuild all three figure variants
./run_repro.sh --stage plot

# 3. Full default path: re-analyze (a)/(c), re-analyze (b), then plot
./run_repro.sh
```

Outputs:

```text
figs/academic/fig1_repro.png
figs/academic/fig1_fixed.png
figs/academic/fig1_current.png
figs/*.png
```

Compare with:

```text
expected/fig1_fixed.png
expected/fig1_current.png
expected/fig1_repro.png
```

---

## 3. What each panel needs

| Panel | Data | Collector / analyzer | Expected check |
|---|---|---|---|
| (a) heap spray dose-response | `spray1_*.csv` | `run_spray_collect.sh` + `collect2.py` + `analyze_spray.py` | `matches figure (a): YES` |
| (b) per-line paired effect | `dma_runs_r004/rep*/{idle,attack,control}/probe.csv` + plans/analysis | `analyze_dma_r004_v2.py` | `matches figure (b): YES` |
| (c) clean candidate detection | `timeseries6_*.csv` | `run_clean_hotspot.sh` + `analyze_clean6.py` | `matches figure (c): YES` |
| figure | output of the above | `figs/academic/plot_fig1_summary.py` | visual/hash comparison |

Panel (b) canonical values:

```text
20 eviction lines, attack - idle : -6.18 tick
20 eviction lines, control - idle: -1.72 tick
net effect                       : -4.46 tick
ratio                            : 3.58x
target line                      : -2.71 tick
```

Panel (c) has two datasets:

```text
fig1_fixed.png   : paper-era  strict FP 3/15, excl mmap 0/12
fig1_current.png : latest      strict FP 4/15, excl mmap 1/12
```

Do not mix them. `fig1_fixed.png` is the paper-era variant.

---

## 4. Re-acquire raw data on the board

### 4.1 Prerequisites

Host:

```text
python3, numpy, matplotlib, paramiko, gcc, sudo -n
```

Board:

```text
uisrc@166.111.238.97
/dev/zc_dma_mem_0
zc_dma_mem loaded
hugepages available
```

SSH key:

```text
/home/riscv/.ssh/id_ed25519_board
```

The patched `reproduce_fig1.sh` uses this key by default. Override with:

```bash
BOARD_KEY=/path/to/key ./run_repro.sh ...
```

### 4.2 Re-collect panels (a) and (c)

```bash
./run_repro.sh --recollect
```

This runs:

```text
run_spray_collect.sh
run_clean_hotspot.sh
```

and then re-analyzes and plots.

### 4.3 Re-measure panel (b)

```bash
./run_repro.sh --recollect-b
```

This calls `collect_s0.py none attack`. Note: the audited figure also uses a
control window. `--recollect-b` alone only gives idle/attack; for the exact
control value, use the audited dataset and re-analysis:

```bash
./run_repro.sh --panels b
```

### 4.4 All three panels

```bash
./run_repro.sh --recollect --recollect-b
```

### 4.5 Dry run

```bash
./run_repro.sh --dry-run
```

Prints the commands without touching the board.

---

## 5. Data paths

Raw data is not bundled. Default locations:

```text
UPLOAD  = /home/riscv/paper/20250916-dma/upload
DATA    = $UPLOAD/data
FIGDIR  = <bundle>/figs/academic
FDIR    = <bundle>/figs
DMA_ROOT= /home/riscv/nanoBench/data/attack-hotspots-code/dma_runs_r004
```

Override with environment variables:

```bash
UPLOAD=/path/to/upload \
DATA=/path/to/upload/data \
FIGDIR=/path/to/output/figs/academic \
FDIR=/path/to/output/figs \
DMA_ROOT=/path/to/dma_runs_r004 \
./run_repro.sh
```

Expected raw-data prefixes:

```text
$DATA/spray1_*.csv
$DATA/timeseries6_*.csv
$DATA/timeseries3_*.csv
$DATA/timeseries4_*.csv
$DATA/timeseries5_*.csv
$DATA/blind1_*.csv
$DATA/meta1_*.csv
$DATA/sc*.csv
$DATA/k1_*.csv
$DATA/test22_*_rtt.csv
```

`dma_runs_r004` must contain the raw batches and `analysis/` files:

```text
dma_runs_r004/
├── rep1/{idle,attack,control}/probe.csv
├── rep2/...
├── rep3/...
├── rep*/plans/plan_*.txt
├── analysis/counts.txt
├── analysis/per_line.csv
├── analysis/offsets.csv
├── stats_canonical.csv
└── analyze_dma_r004_v2.py
```

If you move this bundle to another machine, copy the raw data and set the
environment variables accordingly.

---

## 6. Expected verification output

`./run_repro.sh --stage verify` should print:

```text
matches figure (a): YES
matches figure (b): YES
matches figure (c): YES
```

Panel (a) recomputed values:

```text
h1k_256   36.89   (figure 36.9)
h10k_256  81.00   (figure 81.0)
h100k_32  90.45   (figure 90.4)
h10k_4k   85.63   (figure 85.6)
h10k_hold  0.09   (figure 0.1)
m1k_256   93.94   (figure 93.9)
m10k_4k   78.71   (figure 78.7)
```

Panel (b) recomputed values:

```text
attack - idle : -6.179 tick
control - idle: -1.725 tick
net           : -4.455 tick
ratio         : 3.583x
target        : -2.708 tick
```

Panel (c) paper-era values:

```text
target 12/12, fastbin 3/3, stack 9/9
coarse 97.0%, fine 81.8%
strict FP 3/15, excluding mmap 0/12
```

---

## 7. Important caveats

1. **`plot_fig1_summary.py` does not read CSV.**  
   It contains hard-coded values from `HOTSPOT_EXPERIMENTS_SUMMARY.md`.
   It is a redraw/annotation script, not a data-reproduction script.
   The actual data verification is in `reproduce_fig1.sh`.

2. **Panel (c) has two datasets.**  
   `fig1_fixed.png` uses paper-era `3/15, 0/12`; the latest re-collection gives
   `4/15, 1/12` (see `expected/fig1_current.png` and
   `CLEAN_HOTSPOT_RESULTS.md`). Use the variant that matches your claim.

3. **Panel (b) raw data is large.**  
   The audited `dma_runs_r004` tree is about 125 MB and is referenced in place.
   Only `stats_canonical.csv` and summary files are copied to `expected/`.

4. **Board collection is not required for `--stage verify` or default
   re-analysis.**  
   Only `--recollect` and `--recollect-b` need the board.

5. **The original `reproduce_fig1.sh` used a hard-coded board password.**  
   The copied version uses the SSH key. Keep it key-only.

6. **This is a research prototype.**  
   It performs DMA reads of host physical addresses. Use only on the test
   machine and only with pagemap-validated addresses.

---

## 8. Source and integrity

Source code:

```text
/home/riscv/paper/20250916-dma/upload/data/attack-hotspots-code/
/home/riscv/paper/20250916-dma/upload/figs/academic/
/home/riscv/nanoBench/data/attack-hotspots-code/dma_runs_r004/
```

SHA256 manifest:

```text
MANIFEST.sha256
```

Check with:

```bash
cd /home/riscv/PCIeDMA/fig1-hotspot-repro
sha256sum -c MANIFEST.sha256
```

Expected figure hashes:

```text
fig1_fixed.png   62fb088cb794cdfee75225b3770aaca7142f39048a1e3abc6b8554c662a5f49d
fig1_current.png 5f668bcc6a47d7fad3f2d4abee023380092f2cebfb10ecca02c91338c7a5f49c
fig1_repro.png   a3d2ea2c382891c3f2d0374d55bdb593640ef6b316f7777fdf35ce3187c3164a
```
