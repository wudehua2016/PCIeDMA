#!/bin/bash
set -u
cd /tmp/opencode
export SERIES_PREFIX=meta1
export SERIES_DUR=8
python3 collect_meta.py \
  tcache:/tmp/opencode/a_tcache:heap:2 \
  fastbin:/tmp/opencode/a_fastbin:heap:2 \
  unlink:/tmp/opencode/a_unlink:heap:2 \
  spirit:/tmp/opencode/a_spirit:heap:2 \
  largebin:/tmp/opencode/a_largebin:heap:2 \
  benign:/tmp/opencode/w_benign:heap:2 \
  benign_fb:/tmp/opencode/w_benign_fb:heap:2 \
  idle:/tmp/opencode/w_idle:heap:2 \
  stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:2 \
  stack02:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/02-overwrite-ret:easy02:2
echo DONE
ls -l /home/riscv/paper/20250916-dma/upload/data/meta1_*.csv
