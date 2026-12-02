#!/bin/bash
# 为 3 个组找第 22 行：小 k 区 [1..25] + 大 k 区 [285..320]
cd /home/riscv/nanoBench/pmutest
for spec in "0 0xafc0" "1 0x5a40" "2 0x200"; do
  set -- $spec; sl=$1; base=$2; found=""
  for k in $(seq 1 25) $(seq 285 320); do
    off=$(printf '0x%x' $((base + k*0x20000)))
    r=$(sudo timeout 90 ./uncore-pmu-monitor --probe --hugepage --offset $off -c 0 -a -n 200000 --repeat 1 2>/dev/null | grep "WINNING SLICE" | grep -o "CBox[0-9][0-9]*")
    if [ "$r" = "CBox0$sl" ]; then found=$off; echo ">> slice=$sl 第22行: $off (k=$k)"; break; fi
  done
  [ -z "$found" ] && echo "slice=$sl: 全部范围无命中"
done