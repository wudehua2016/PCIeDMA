# Expected outputs

These files are reference outputs copied from the original upload tree. They
are used for visual or numeric comparison; `run_repro.sh` does not overwrite
them.

| File | Meaning |
|---|---|
| `fig1_fixed.png` | paper-era figure, corrected annotations (`3/15`, `0/12`) |
| `fig1_current.png` | latest re-collection variant (`4/15`, `1/12`) |
| `fig1_repro.png` | faithful older-annotation variant |
| `HOTSPOT_EXPERIMENTS_SUMMARY.md` | input summary used for the plotted values |
| `CLEAN_HOTSPOT_RESULTS.md` | panel (c) source report |
| `SPRAY_RESULTS.md` | panel (a) source report |
| `SC13_SOCKET0_RESULTS.md` | panel (b) source report |
| `HOTSPOT_CLASSIFIER_RESULTS.md` | classifier numbers |
| `FPR_EVAL_RESULTS.md` | false-positive numbers |
| `ATTACK_HOTSPOT_RESULTS.md` | attack-signature source report |
| `stats_canonical.csv` | panel (b) canonical statistics |
| `stats_canonical_summary.txt` | human-readable panel (b) summary |

Expected hashes:

```text
fig1_fixed.png   62fb088cb794cdfee75225b3770aaca7142f39048a1e3abc6b8554c662a5f49d
fig1_current.png 5f668bcc6a47d7fad3f2d4abee023380092f2cebfb10ecca02c91338c7a5f49c
fig1_repro.png   a3d2ea2c382891c3f2d0374d55bdb593640ef6b316f7777fdf35ce3187c3164a
```

Note: `fig1_fixed.png` is the paper-era variant. The latest re-collection
(`CLEAN_HOTSPOT_RESULTS.md`) gives strict FP `4/15` and `1/12` after excluding
the mmap pool, which is shown in `fig1_current.png`.
