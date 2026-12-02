#!/bin/bash
# 继续扩池: R14 区域 k=418..800 找 slice0-set6 行（追加模式）
cd /home/riscv/nanoBench/pmutest
OUT=/tmp/mes/pool_set6.txt
R14BASE=$(grep -oP 'Physical address \(page 0\): 0x\K[0-9a-f]+' /sys/nb/r14_size)
R14_SHIFTED=$(( (16#$R14BASE >> 6) & 0x7FF ))
R14_BASE_OFF=$(( ((6 - R14_SHIFTED) & 0x7FF) << 6 ))
COUNT=$(wc -l < $OUT)
for k in $(seq 418 800); do
  off=$((R14_BASE_OFF + k*0x20000))
  r=$(sudo timeout 60 ./r14_probe $off 2>/dev/null | grep -o "argmax=CBox_0" | head -1)
  if [ -n "$r" ]; then
    printf '0x%x\n' $off >> $OUT
    COUNT=$((COUNT+1))
    echo "[$COUNT] slice0-set6: R14 off=$(printf '0x%x' $off) (k=$k)"
  fi
  [ $COUNT -ge 80 ] && break
done
echo "DONE: 池总计 $COUNT 行"