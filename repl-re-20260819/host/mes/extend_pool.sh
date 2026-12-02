#!/bin/bash
# 为 (slice0, set6) 扩池：R14 区域 stride 候选中探测 slice-0 行，直到 34 个新行
cd /home/riscv/nanoBench/pmutest
OUT=/tmp/mes/pool_set6.txt
: > $OUT
R14BASE=$(grep -oP 'Physical address \(page 0\): 0x\K[0-9a-f]+' /sys/nb/r14_size)
R14_SHIFTED=$(( (16#$R14BASE >> 6) & 0x7FF ))
R14_BASE_OFF=$(( ((6 - R14_SHIFTED) & 0x7FF) << 6 ))
echo "R14 base=$R14BASE shifted=$R14_SHIFTED set6 base_off=$(printf '0x%x' $R14_BASE_OFF)"

COUNT=0
for k in $(seq 0 800); do
  off=$((R14_BASE_OFF + k*0x20000))
  r=$(sudo timeout 60 ./r14_probe $off 2>/dev/null | grep -o "argmax=CBox_0" | head -1)
  if [ -n "$r" ]; then
    printf '0x%x\n' $off >> $OUT
    COUNT=$((COUNT+1))
    echo "[$COUNT] slice0-set6 新行: R14 off=$(printf '0x%x' $off) (k=$k)"
  fi
  [ $COUNT -ge 34 ] && break
done
echo "DONE: $COUNT 个新行 → /tmp/mes/pool_set6.txt"