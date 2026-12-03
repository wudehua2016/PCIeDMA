# PCIe DMA probe semantics: repeated-read test

Minimal experiment: **does a DMA read of a missing line allocate it, and does
repeated measurement change the state?**

Per trial:

```text
holder hot: map 1 GB -> flush 256 same-set rows -> read H=B0 once -> DONE
board probe: read H hot_reads times, then C cold_reads times
```

- `H = evset[0] = B0` is hot (holder read it);
- `C = evset[cold-index]`, default `evset[20]`, is never touched by the holder;
- both H and C are verified with `pagemap_verify_one.py` before the DMA burst;
- every read checks that exactly 8 bytes were returned.

## Why H is needed

If C changes from 101 to 94, you need to know whether the hot/cold
discrimination itself was valid in that trial.  The last H read must be < 98
cycles; otherwise the trial is invalid.

## Interpretation

| C reads | meaning |
|---|---|
| all >= 98 | C stayed cold: no allocation/state change observed |
| first >= 98, later < 98 | DMA miss changed state/allocated C |
| all < 98 | C was not cold at the start, or board-side cache; trial invalid for this question |
| mixed | inconclusive; inspect timing/board state |

The analyzer counts these classes and writes `repeat_summary.json`,
`repeat_summary.md`, `repeat_rtt.png` and `hot_control.png`.

## Run

```bash
cd /home/riscv/nanoBench/microarch-repro-20261201/pcie_probe_semantics

# offline checks only
python3 -m py_compile *.py
python3 selftest_repeat.py
python3 run_repeat.py --mode dry-run

# real run: 30 trials x 10 C reads
python3 run_repeat.py --trials 30 --cold-reads 10

# analyze an existing run
python3 analyze_repeat.py --run out_YYYYmmdd_HHMMSS_xxxxxx
```

Useful options:

```text
--cold-index 20          evset index for C (must not be B0..B19)
--cold-reads 10          number of C reads per trial
--hot-reads 2            first H read warms the link, last H is the control
--trials 30
--post-done-delay-ms 0   extra wait before triggering the probe
```

## Safety / prerequisites

- SSH key only: `/home/riscv/.ssh/id_ed25519_board`;
- host `sudo -n`;
- 1 GB hugepage: `hugepages-1048576kB/free_hugepages == 1`;
- no stale `holder_r8` or `probe_wait`/`probe_repeat`;
- the runner checks host and board dmesg before/after each trial and aborts on
  new AER/fault lines;
- do not run two DMA experiments at the same time.

## What this does not prove

This test uses a **miss** (C is cold).  It cannot by itself prove that a DMA
**hit** leaves the replacement state unchanged.  If you need that, use the
victim test (DMA read a hot line, then insert a new line and see whether the
victim changes).  This directory intentionally keeps the minimal test only.
