#!/bin/bash
# One-click reproduction: 40 same-set addresses, CPU rdtscp vs PCIe DMA.
#
# Default: 12 hot + 28 cold, 20 fresh-state reps per address, 10 sequential scans.
# Produces:
#   probe40_out_hot12/fig_probe40_same_set.png/.pdf   (3-panel: per-address, overall, survival)
#   probe40_out_hot12/fig_probe40_hist.png/.pdf        (2-panel, Image-1 style)
#   probe40_out_hot12/summary.md
#   probe40_out_hot12/fresh_cpu.csv, fresh_dma.csv, scan_cpu.csv, scan_dma.csv
#
# Quick smoke test:
#   HOT=12 REPS=3 SCANS=2 OUT=/tmp/opencode/probe40_oneshot ./reproduce_probe40_12hot.sh
#
# The Python driver does the privileged setup/restore (1 GB hugepage, /dev/wbinvd,
# CPU governor, gb_prime_cpuhit, services) and calls the histogram plot at the end.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
HOT=${HOT:-12}
REPS=${REPS:-20}
SCANS=${SCANS:-10}
OUT=${OUT:-$HERE/probe40_out_hot12}

cd "$HERE"

echo "=== 40 same-set addresses: ${HOT} hot + $((40-HOT)) cold ==="
echo "    reps=${REPS} per address, scan_reps=${SCANS}, out=${OUT}"
echo

taskset -c 2 python3 "$HERE/probe40_same_set.py" \
  --hot "$HOT" --reps "$REPS" --scan-reps "$SCANS" --out-dir "$OUT"

echo
echo "=== done ==="
ls -lh \
  "$OUT/fig_probe40_same_set.png" \
  "$OUT/fig_probe40_hist.png" \
  "$OUT/summary.md" \
  "$OUT/per_address.csv"
