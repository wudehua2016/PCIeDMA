#!/bin/bash
# Fresh collection for the blind test. New ASLR/PA layout, 2 reps per case.
set -u
cd /tmp/opencode

export SERIES_PREFIX=blind1
export SERIES_DUR=8

echo "=== heap / control ==="
python3 collect2.py \
  tcache:/tmp/opencode/a_tcache:2 \
  fastbin:/tmp/opencode/a_fastbin:2 \
  unlink:/tmp/opencode/a_unlink:2 \
  spirit:/tmp/opencode/a_spirit:2 \
  largebin:/tmp/opencode/a_largebin:2 \
  h_tcache:/tmp/opencode/w_tcache:2 \
  h_fastbin:/tmp/opencode/w_fastbin:2 \
  idle:/tmp/opencode/w_idle:2 \
  benign:/tmp/opencode/w_benign:2 \
  benign_fb:/tmp/opencode/w_benign_fb:2

echo "=== stack ==="
python3 collect_stack.py \
  stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:2 \
  stack02:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/02-overwrite-ret:easy02:2 \
  overflow1:/tmp/opencode/overflowme_hold:overflow1:2

echo "=== busy controls ==="
REPS=2 python3 collect_busy.py

echo "=== done ==="
ls -l /home/riscv/paper/20250916-dma/upload/data/blind1_*.csv
