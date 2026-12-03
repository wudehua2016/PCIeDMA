#!/bin/bash
# run_prp.sh — 一键：环境检查 → PRP vs Probe+Prune → 出图
#
# 用法：
#   ./run_prp.sh                 # 池 60、每判定 4 次重复
#   ./run_prp.sh --pool 90 --reps 6
#
set -uo pipefail

DIR=/home/riscv/PCIeDMA/prp
MES=/tmp/mes
PORT=9903
POOL=60
REPS=4
RANK=3
MAXR=250

while [ $# -gt 0 ]; do
  case "$1" in
    --pool) POOL=$2; shift 2 ;;
    --reps) REPS=$2; shift 2 ;;
    --rank-rounds) RANK=$2; shift 2 ;;
    --max-rounds) MAXR=$2; shift 2 ;;
    -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "未知参数: $1"; exit 2 ;;
  esac
done

step() { printf '\n=== %s ===\n' "$*"; }
fail() { printf '\n!! %s\n' "$*" >&2; exit 1; }

cd "$DIR" || fail "进不去 $DIR"
mkdir -p results

step "0. 环境检查"
pgrep -x gb_prime >/dev/null || fail "gb_prime 未运行（sudo ./gb_prime 2 3 &）"
echo "gb_prime   : running"
python3 /home/riscv/PCIeDMA/scripts/tcp/dma_client.py ping --port "$PORT" 2>/dev/null \
  | grep -q PONG || fail "FPGA 板卡服务无响应（$PORT）"
echo "DMA 板卡   : PONG"
[ -f "$MES/gb_page.txt" ] || fail "缺少 $MES/gb_page.txt"
[ -f /home/riscv/PCIeDMA/results/cbox_1200.csv ] || fail "缺少 cbox_1200.csv"
echo "池表       : cbox_1200.csv"

step "1. 运行 PRP 与基线（池 $POOL 条，每判定 $REPS 次）"
python3 prp.py --pool "$POOL" --reps "$REPS" --rank-rounds "$RANK" \
        --max-rounds "$MAXR" --out results/prp.csv || fail "prp.py 失败"

step "2. 出图"
python3 plot_timing.py results/prp.csv results/timing.png || fail "绘图失败"

step "3. 结果"
echo "图   : $DIR/results/timing.png"
echo "数据 : $DIR/results/prp.csv"
