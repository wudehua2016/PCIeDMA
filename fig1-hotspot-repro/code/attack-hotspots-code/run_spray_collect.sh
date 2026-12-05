#!/bin/bash
set -u
cd /tmp/opencode
export SERIES_PREFIX=spray1
export SERIES_DUR=8
python3 collect2.py \
  h1k_256:/tmp/opencode/ws_h1k_256:2 \
  h10k_256:/tmp/opencode/ws_h10k_256:2 \
  h100k_32:/tmp/opencode/ws_h100k_32:2 \
  h10k_4k:/tmp/opencode/ws_h10k_4k:2 \
  m1k_256:/tmp/opencode/ws_m1k_256:2 \
  m10k_4k:/tmp/opencode/ws_m10k_4k:2 \
  h10k_hold:/tmp/opencode/ws_h10k_hold:2
echo DONE
ls -l /home/riscv/paper/20250916-dma/upload/data/spray1_*.csv
