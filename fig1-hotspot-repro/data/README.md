# Raw data for the Fig. 1 reproduction

The raw time-series CSVs are **not copied into this bundle** because they are
large (the upload data directory is roughly 500 MB, and `dma_runs_r004` is
roughly 125 MB).

The wrapper `run_repro.sh` points to the original locations by default:

```text
DATA     = /home/riscv/paper/20250916-dma/upload/data
DMA_ROOT = /home/riscv/nanoBench/data/attack-hotspots-code/dma_runs_r004
```

## Required raw CSV prefixes

For the three panels:

```text
spray1_*.csv          # panel (a)
timeseries6_*.csv     # panel (c), paper-era clean data
```

For the broader hotspot experiments (if you run the other analysis scripts):

```text
timeseries3_*.csv
timeseries4_*.csv
timeseries5_*.csv
timeseries5b_*.csv
blind1_*.csv
meta1_*.csv
sc2_*.csv ... sc13_*.csv
k1_*.csv
test22_hit_rtt.csv
test22_miss_rtt.csv
```

## Panel (b) audited dataset

`reproduce_fig1.sh` expects:

```text
$DMA_ROOT/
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

If you move the bundle, either copy that tree here or set:

```bash
DMA_ROOT=/path/to/dma_runs_r004 ./run_repro.sh
```

## Notes

- The `data/` directory in this bundle only contains this README.
- `run_repro.sh` writes analysis figures to `../figs/`, not back into the
  original upload tree.
- Do not modify the original upload tree; all outputs are directed to this
  bundle.
