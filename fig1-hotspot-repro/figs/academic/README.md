# Academic figures output directory

`plot_fig1_summary.py` is copied here from:

```text
/home/riscv/paper/20250916-dma/upload/figs/academic/plot_fig1_summary.py
```

It writes the three variants into this directory:

```text
fig1_repro.png
fig1_fixed.png
fig1_current.png
```

It is a plotting/annotation script with hard-coded values from
`HOTSPOT_EXPERIMENTS_SUMMARY.md`; it does not read the raw CSV files. The
data-level reproduction is driven by `code/attack-hotspots-code/reproduce_fig1.sh`.

Expected copies are in `../../expected/`.
