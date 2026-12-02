#!/bin/bash
# 1GB 大页 slice0-set6 扩池（物理连续，offset 算术可靠）
# 探测 k=271..1600，收集 slice-0 行到 /tmp/mes/pool_gb_set6.txt
cd /home/riscv/nanoBench/pmutest
OUT=/tmp/mes/pool_gb_set6.txt
: > $OUT
# 已有行（CSV 19 + 2 补充）不重复收集
KNOWN="0x180 0x260180 0x4c0180 0x6a0180 0x840180 0x880180 0xae0180 0xc40180 0xcc0180 0xe20180 0x1100180 0x1360180 0x13a0180 0x15c0180 0x17a0180 0x1980180 0x1be0180 0x1d40180 0x1f20180 0x2160180 0x21a0180"
COUNT=0
for k in $(seq 271 1600); do
  off=$((0x180 + k*0x20000))
  r=$(sudo timeout 30 ./r14_probe_gb $(printf '0x%x' $off) 2>/dev/null | grep -o "argmax=CBox_0" | head -1)
  if [ -n "$r" ]; then
    printf '0x%x\n' $off >> $OUT
    COUNT=$((COUNT+1))
    echo "[$COUNT] slice0-set6: 1GB off=$(printf '0x%x' $off) (k=$k)"
  fi
  [ $COUNT -ge 55 ] && break
done
echo "DONE: $COUNT 个新行 → $OUT"