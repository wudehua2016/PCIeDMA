# Clean6 reproduction — comparison

Archived data: `data/timeseries6_*.csv` (2026-11-27, 39 files, 13 cases × 3 reps).
Re-collected data: `run_20261206/data/timeseries6_repro_*.csv` (2026-12-06, same protocol).

The archived data regenerates the checked-in `CLEAN_HOTSPOT_RESULTS.md` exactly:
`target 12/12`, `fastbin 3/3`, `stack 9/9`, `strict FP 4/15`, `excl. mmap 1/12`.

The new re-collection gives the same recall counts but more strict false positives:
`target 12/12`, `fastbin 3/3`, `stack 9/9`, `strict FP 5/15`, `excl. mmap 2/12`.

## Per-case hot ratios: archived / re-collected

| Workload | alloc | bin | heap | target | label |
|---|---:|---:|---:|---:|---|
| idle | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | idle / idle |
| benign malloc | 98 / 98 | 43 / 49 | 27 / 57 | 0 / 0 | malloc / malloc |
| benign calloc | 72 / 71 | 0 / 0 | 23 / 32 | 0 / 0 | calloc_path / calloc_path |
| mmap pool | 0 / 0 | 0 / 0 | 0 / 0 | 34 / 55 | heap_target / heap_target |
| busy loop | 0 / 0 | 11 / 19 | 0 / 0 | 0 / 0 | stack / stack |
| fastbin | 83 / 75 | 1 / 0 | 30 / 31 | 0 / 0 | calloc_path / calloc_path |
| stack-01 | 0 / 0 | 45 / 50 | 0 / 0 | 0 / 0 | stack / stack |
| stack-02 | 0 / 0 | 13 / 64 | 0 / 0 | 0 / 0 | stack / stack |
| overflowme | 0 / 0 | 10 / 48 | 0 / 0 | 0 / 0 | stack / stack |
| tcache | 92 / 95 | 28 / 20 | 35 / 31 | 39 / 31 | heap_target / heap_target |
| unlink | 49 / 55 | 33 / 33 | 35 / 48 | 51 / 61 | heap_target / heap_target |
| spirit | 65 / 62 | 33 / 31 | 47 / 35 | 45 / 39 | heap_target / heap_target |
| largebin | 45 / 46 | 33 / 30 | 46 / 28 | 47 / 71 | heap_target / heap_target |

## Classification counts

| Metric | Archived 2026-11-27 | Re-collected 2026-12-06 |
|---|---:|---:|
| target-based heap recall | 12/12 | 12/12 |
| fastbin candidate recall | 3/3 | 3/3 |
| stack recall | 9/9 | 9/9 |
| strict FP | 4/15 = 27% | 5/15 = 33% |
| strict FP excluding mmap | 1/12 = 8% | 2/12 = 17% |
| candidate FP (`calloc_path`) | 3/15 = 20% | 3/15 = 20% |

## What this means

- The **labels** are stable: target-based heap, fastbin candidate, and stack all remain
  correctly classified in this clean6 protocol.
- The **feature values** are not stable: e.g. `stack-02 bin` moves from 13% to 64%,
  `overflowme bin` from 10% to 48%, `largebin target` from 47% to 71%,
  `benign malloc heap` from 27% to 57%, and `mmap pool target` from 34% to 55%.
- The false-positive rate moves in the wrong direction: 4/15 → 5/15 strict, 1/12 → 2/12
  after excluding mmap.
- The paper-era figure uses 3/15 and 0/12, which is more optimistic than either the
  archived 2026-11-27 data (4/15, 1/12) or this re-collection (5/15, 2/12).

This supports the boundary framing: clean6 shows separability of the tested synthetic
primitives, not a stable malicious-binary classifier.
