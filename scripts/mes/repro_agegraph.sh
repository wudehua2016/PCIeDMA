#!/bin/bash
# repro_agegraph.sh — 一键复现 agegraph.png 的 A/B 面板
#
# A 与 B 使用同一批数据：只跑一次 `--phase sharp`（r=0..3 交错），
# 其中 r=0 就是"无命中"的年龄曲线（图 A），r=1..3 是命中提升曲线（图 B）。
#
# 用法：
#   ./repro_agegraph.sh                 # 默认 50 trials/点，k=0..40
#   ./repro_agegraph.sh --trials 100 --kmax 60
#   ./repro_agegraph.sh --wbinvd 0      # 退回只 clflush（默认用 wbinvd 清场）
#   ./repro_agegraph.sh --start         # gb_prime 没跑时自动启动（需要 sudo）
#
set -uo pipefail

MES=/tmp/mes
RES=/home/riscv/PCIeDMA/results
DIR=/home/riscv/PCIeDMA/scripts/mes
PORT=9903

TRIALS=50
KMAX=40
START=0
WBINVD=1     # 默认用 wbinvd 清场；--wbinvd 0 退回只 clflush

usage() {
  sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --trials) TRIALS=$2; shift 2 ;;
    --kmax)   KMAX=$2;   shift 2 ;;
    --wbinvd) WBINVD=$2; shift 2 ;;
    --start)  START=1;   shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "未知参数: $1"; usage; exit 2 ;;
  esac
done

step() { printf '\n=== %s ===\n' "$*"; }
fail() { printf '\n!! %s\n' "$*" >&2; exit 1; }

cd "$DIR" || fail "进不去 $DIR"

# ---------------------------------------------------------------- 0. 环境
step "0. 环境检查"

sudo mkdir -p "$MES" 2>/dev/null && sudo chmod 777 "$MES" 2>/dev/null \
  || fail "$MES 不可写"

if pgrep -x gb_prime >/dev/null; then
  echo "gb_prime      : running (pid $(pgrep -x gb_prime))"
else
  if [ "$START" = 1 ]; then
    ( sudo ./gb_prime 2 3 > "$MES/gb_prime.log" 2>&1 & )
    sleep 3
    pgrep -x gb_prime >/dev/null || { cat "$MES/gb_prime.log"; fail "gb_prime 启动失败"; }
    echo "gb_prime      : started"
  else
    fail "gb_prime 未运行；加 --start 自动启动（sudo ./gb_prime 2 3 &）"
  fi
fi

python3 /home/riscv/PCIeDMA/scripts/tcp/dma_client.py ping --port "$PORT" 2>/dev/null \
  | grep -q PONG || fail "FPGA 板卡服务无响应（端口 $PORT）"
echo "DMA 板卡      : PONG"

[ -f "$MES/gb_page.txt" ] || fail "缺少 $MES/gb_page.txt"
vbase=$(head -1 "$MES/gb_page.txt" | cut -d, -f1)
pbase=$(head -1 "$MES/gb_page.txt" | cut -d, -f2)
echo "1GB 大页      : vbase=0x$vbase pbase=0x$pbase"

pf=$(sudo rdmsr -p 3 0x1a4 2>/dev/null)
if [ "$pf" != "f" ]; then
  echo "预取器        : 0x1a4=$pf （建议 sudo wrmsr -a 0x1a4 15）"
else
  echo "预取器        : 0x1a4=f (已关闭)"
fi

# ------------------------------------------------- 1. slice 表（pbase 变了要重扫）
step "1. 池地址的 slice 表"

POOL_MAP="$RES/cbox_400.csv"
REC="$RES/.pbase_400"
recorded=$(cat "$REC" 2>/dev/null || echo none)

if [ "$pbase" != "$recorded" ] || [ ! -f "$POOL_MAP" ]; then
  echo "pbase 与记录不一致（$recorded → $pbase），重扫 400 个偏移…"
  python3 mes_cboxmap.py --n 400 --iters 10000 --out "$POOL_MAP" \
    || fail "mes_cboxmap.py 失败"
  echo "$pbase" > "$REC"
else
  echo "pbase 未变，复用 $POOL_MAP"
fi

# --------------------------------------------------------------- 2. 测量
step "2. 同批测量 r=0..3（k=0..$KMAX，$TRIALS trials/点，wbinvd=$WBINVD）"

if [ "$WBINVD" = 1 ] && [ ! -e /dev/wbinvd ]; then
  fail "缺少 /dev/wbinvd（先 insmod kmod/wbinvd_ctl.ko）"
fi
LOG="$MES/repro_agegraph.log"
python3 mes_agegraph.py --phase sharp --trials "$TRIALS" --kmin 0 --kmax "$KMAX" \
        --wbinvd "$WBINVD" --out "$RES/sharp40" 2>&1 | tee "$LOG"
rc=${PIPESTATUS[0]}
[ "$rc" = 0 ] || fail "测量失败（rc=$rc）"

# --------------------------------------------------------------- 3. 出图
step "3. 生成 agegraph.png"
python3 plot_agegraph.py || fail "plot_agegraph.py 失败"

# --------------------------------------------------------------- 4. 汇总
step "4. 结果"
grep -E '^  r=[0-9] ' "$LOG" | sed 's/^/  /'
echo
echo "图   : $RES/agegraph.png"
echo "数据 : $RES/sharp40/agegraph_sharp_r{0..3}.csv"
echo
echo "说明：A 面板 = r=0（同批），B 面板 = r=0..3；两者必然自洽。"
echo "      位移（相对 r=0）应在 ±0.5 内——即空集语境下命中不改变寿命。"
