# SC7 LLC occupancy reproduction (2026-12-06)

This directory recreates the four `llc_occupancy` traces consumed by

```
/home/riscv/paper/20250916-dma/upload/data/attack-hotspots-code/plot_llc_timeline.py
```

The original CSVs (`build.csv`, `new.csv`, `stream.csv`, `fit.csv`) and the
exact commands for the two benign workloads are not in the paper repository.
The traces here are real RDT/CMT measurements, but the benign workloads are
**reconstructions**, not bit-exact replays of the lost commands.

The paper's original figure and data were not modified.

## Output

```
llc_tl/build.csv     attack construction, current build_evset.py
llc_tl/new.csv       benign 128 MB "new allocation" reconstruction
llc_tl/stream.csv    benign 128 MB "streaming" reconstruction
llc_tl/fit.csv       benign 32 MB "fitting LLC" reconstruction
figs/sc7_llc_occupancy_zh.png/.pdf
scripts/             sampler, workload generator, patched plot script
```

Plot:

![reproduced SC7 occupancy](figs/sc7_llc_occupancy_zh.png)

## Measurement method

- Host supports `cqm_llc` / `cqm_occup_llc`; `resctrl` was mounted at
  `/sys/fs/resctrl`.
- Every workload was launched as
  `echo $$ > /sys/fs/resctrl/grp_<label>/tasks; exec <command>` so the whole
  process lifetime is charged to one RMID.
- `llc_timeline.py` samples `mon_data/mon_L3_*/llc_occupancy` every ~20 ms.
- The build workload is the current
  `/home/riscv/nanoBench/reload_refresh/build_evset.py` (default options).
  `--no-model` was measured separately but is not used in the figure.

## Reconstructed workloads

All three benign workloads use `scripts/sc7_workload.py`:

| CSV | Command | What it does |
|---|---|---|
| `new.csv` | `sc7_workload.py new 128 4` | Touch every 4 KB page of a 128 MB anonymous mapping, then cycle over every 64 B line for 4 s. |
| `stream.csv` | `sc7_workload.py stream 128 4` | Touch every 4 KB page, then repeatedly write one byte per 4 KB page for 4 s. |
| `fit.csv` | `sc7_workload.py fit 32 9` | Touch every 4 KB page of a 32 MB mapping, then cycle over every 64 B line for 9 s. |

Important: the first version of `new` only touched the pages and then slept.
LLC occupancy collapsed immediately, so it did not represent a held allocation.
The version used here keeps the mapping resident by cycling its lines. This is
a deliberate reconstruction choice, not the original workload definition.

## Commands

The full sequence is in `scripts/run_repro.sh`. The core sampler calls were:

```bash
sudo -n python3 scripts/llc_timeline.py build  llc_tl/build.csv  25 \
  'taskset -c 14 python3 /home/riscv/nanoBench/reload_refresh/build_evset.py'

sudo -n python3 scripts/llc_timeline.py new    llc_tl/new.csv     6 \
  'taskset -c 14 python3 scripts/sc7_workload.py new 128 4'

sudo -n python3 scripts/llc_timeline.py stream llc_tl/stream.csv  6 \
  'taskset -c 14 python3 scripts/sc7_workload.py stream 128 4'

sudo -n python3 scripts/llc_timeline.py fit    llc_tl/fit.csv    10 \
  'taskset -c 14 python3 scripts/sc7_workload.py fit 32 9'

python3 scripts/plot_llc_timeline.py
```

`build_evset.py` needs a 128 MB hugetlbfs image at
`/mnt/hugetlbfs/evset.img` and writes `evset_offsets.txt` /
`flush_offsets.txt` under `reload_refresh/`.

## Results

Reference values are from
`data/SC7_LLC_OCCUPANCY_RESULTS.md` (RDT/CMT, ~20 ms sampling).
Durations are the time above 10 MB.

| Workload | Reproduced peak | Reference peak | Reproduced >10 MB | Reference >10 MB |
|---|---:|---:|---:|---:|
| build / attack construction | 35.32 MB | 36.2 MB | 2.12 s | 4.9 s |
| benign 128 MB new | 34.00 MB | 35.6 MB | 5.86 s | 5.3 s |
| benign 128 MB streaming | 34.58 MB | 35.6 MB | 2.12 s | 2.8 s |
| benign 32 MB fitting LLC | 31.37 MB | 34.3 MB | 9.82 s | 8.8 s |

All four curves rise to roughly the LLC capacity, and the benign workloads
stay above 10 MB for comparable or longer periods than the reproduced build
run. The qualitative comparison in Table 2 therefore holds: peak occupancy
overlaps, while the durations and shapes differ.

The numbers are not identical to the SC7 reference:

- The build curve no longer shows the reference's 12--15 MB plateau for about
  6 s. The current `build_evset.py` performs one 128 MB `memset` and then only
  probes a small number of candidate lines. Most of the 128 MB footprint is
  therefore evicted within ~2.5 s, leaving a low residual occupancy. The
  reference build was probably produced by an earlier build/scan variant.
- `fit.csv` peaks at 31.37 MB rather than 34.3 MB, and its maximum appears
  around 5.2 s, because occupancy is sampled while the 32 MB buffer is being
  cycled rather than immediately after the initial touch.
- The benign commands are reconstructions. In particular, `stream` writes one
  byte per 4 KB page, not a full sequential byte stream, and `new` keeps the
  mapping active instead of leaving it untouched.

Do not treat these CSVs as replacements for the original SC7 data without
stating these caveats. They are suitable for checking the trend and for
reproducing the plotting pipeline, not for claiming the exact published
numbers.

## Cleanup

After a run, the reproduction leaves the resctrl mount, a hugetlbfs mount, and
the `evset.img` file in place. To restore the machine:

```bash
sudo -n sh -c 'for d in /sys/fs/resctrl/grp_*; do rmdir "$d" 2>/dev/null || true; done'
sudo -n umount /sys/fs/resctrl 2>/dev/null || true
sudo -n rm -f /mnt/hugetlbfs/evset.img
sudo -n umount /mnt/hugetlbfs 2>/dev/null || true
sudo -n sysctl -w vm.nr_hugepages=0
```
