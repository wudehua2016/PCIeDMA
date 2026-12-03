#!/bin/bash
# repro_fig3.sh — 一键复现 fig3_repro.png（论文 Fig.3 的"位置命中"实验）
#
# 协议（gb_prime 的 repro3 模式）：
#   clflush 全部目标行与新鲜行 → 顺序访问 B0..B${FILLS-1} 填满
#   → settle → 命中 B${HIT} 一次 → 灌入 N 条新鲜行 → 逐条 DMA 探测
#
# 用法：
#   ./repro_fig3.sh                     # fill 14、N=0..40、200 trials、命中 B4
#   ./repro_fig3.sh --nmax 20 --trials 100
#   ./repro_fig3.sh --wbinvd 1          # 每轮先 wbinvd（需 /dev/wbinvd）
#   ./repro_fig3.sh --start             # gb_prime 没跑时自动启动（sudo）
#
set -uo pipefail

MES=/tmp/mes
RES=/home/riscv/PCIeDMA/results
DIR=/home/riscv/PCIeDMA/scripts/mes
PORT=9903

FILLS=14
NMAX=40
TRIALS=2000
HIT=4
DELAY=200000      # 填充与命中之间的 settle（cycles）；不加会把提升测成 0
WBINVD=1          # 默认用 wbinvd 清场；--wbinvd 0 可退回只 clflush
CONTROL=0         # 0=全部命中；2=同批交替（命中/不命中对照组）
START=0

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --fills)  FILLS=$2;  shift 2 ;;
    --nmax)   NMAX=$2;   shift 2 ;;
    --trials) TRIALS=$2; shift 2 ;;
    --hit)    HIT=$2;    shift 2 ;;
    --delay)  DELAY=$2;  shift 2 ;;
    --wbinvd) WBINVD=$2; shift 2 ;;
    --control) CONTROL=$2; shift 2 ;;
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

sudo mkdir -p "$MES" 2>/dev/null && sudo chmod 777 "$MES" 2>/dev/null || fail "$MES 不可写"

if pgrep -x gb_prime >/dev/null; then
  echo "gb_prime   : running (pid $(pgrep -x gb_prime))"
elif [ "$START" = 1 ]; then
  ( sudo ./gb_prime 2 3 > "$MES/gb_prime.log" 2>&1 & ); sleep 3
  pgrep -x gb_prime >/dev/null || { cat "$MES/gb_prime.log"; fail "gb_prime 启动失败"; }
  echo "gb_prime   : started"
else
  fail "gb_prime 未运行；加 --start 自动启动"
fi

python3 /home/riscv/PCIeDMA/scripts/tcp/dma_client.py ping --port "$PORT" 2>/dev/null \
  | grep -q PONG || fail "FPGA 板卡服务无响应（端口 $PORT）"
echo "DMA 板卡   : PONG"

[ -f "$MES/gb_page.txt" ] || fail "缺少 $MES/gb_page.txt"
pbase=$(head -1 "$MES/gb_page.txt" | cut -d, -f2)
echo "1GB 大页   : pbase=0x$pbase"

pf=$(sudo rdmsr -p 3 0x1a4 2>/dev/null)
[ "$pf" = "f" ] && echo "预取器     : 已关闭" || echo "预取器     : 0x1a4=$pf（建议 sudo wrmsr -a 0x1a4 15）"

if [ "$WBINVD" = 1 ]; then
  [ -e /dev/wbinvd ] || fail "缺少 /dev/wbinvd（先 insmod kmod/wbinvd_ctl.ko）"
  echo "wbinvd     : 启用"
else
  echo "wbinvd     : 关闭（只 clflush 我们的行）"
fi

# ------------------------------------- 1. 池地址的 slice 表（pbase 变了必须重扫）
step "1. 池地址的 slice 表"

POOL_MAP="$RES/cbox_1200.csv"
REC="$RES/.pbase_1200"
recorded=$(cat "$REC" 2>/dev/null || echo none)

if [ "$pbase" != "$recorded" ] || [ ! -f "$POOL_MAP" ]; then
  echo "pbase 与记录不一致（$recorded → $pbase），重扫 1200 个偏移…"
  python3 mes_cboxmap.py --n 1200 --iters 8000 --out "$POOL_MAP" || fail "mes_cboxmap.py 失败"
  echo "$pbase" > "$REC"
else
  echo "pbase 未变，复用 $POOL_MAP"
fi

need=$((FILLS + NMAX))
nsame=$(python3 - "$POOL_MAP" "$need" <<'PY'
import sys, collections
path = sys.argv[1]
d = {}
for ln in open(path):
    if ln.startswith('#') or ln.startswith('offset,'):
        continue
    p = ln.strip().split(',')
    d[int(p[0], 16)] = int(p[1])
T = 0x21a0180
c = d.get(T)
if c is None:
    print(0)
else:
    print(sum(1 for v in d.values() if v == c))
PY
)
echo "同 slice 候选: $nsame 条（本次需要 $need 条：$FILLS 目标 + $NMAX 新鲜）"
[ "$nsame" -ge "$need" ] || fail "同 slice 行不够（$nsame < $need），请扩大扫描范围（--n 更大）"

# --------------------------------------------------------------- 2. 测量
step "2. 测量（fill $FILLS, 命中 B$HIT, N=0..$NMAX, $TRIALS trials/点, settle $DELAY）"

if [ "$CONTROL" = 0 ]; then
  OUT_CSV="$RES/fig3_f${FILLS}_n${NMAX}.csv"
else
  OUT_CSV="$RES/fig3_control_f${FILLS}_n${NMAX}.csv"
fi
LOG="$MES/repro_fig3.log"
python3 mes_repro_fig3.py --fills "$FILLS" --nmax "$NMAX" --trials "$TRIALS" \
        --hit "$HIT" --delay "$DELAY" --wbinvd "$WBINVD" --control "$CONTROL" \
        --pool-map "$POOL_MAP" --out "$OUT_CSV" 2>&1 | tee "$LOG"
rc=${PIPESTATUS[0]}
[ "$rc" = 0 ] || fail "测量失败（rc=$rc）"

# --------------------------------------------------------------- 3. 出图
if [ "$CONTROL" = 0 ]; then
  step "3. 生成 fig3_repro.png"
  PLOT_OUT=$(python3 plot_fig3.py "$OUT_CSV" "$RES/fig3_repro.png" "$HIT") || fail "绘图失败"
else
  step "3. 生成 fig3_control.png（命中 vs 不命中）"
  PLOT_OUT=$(python3 plot_fig3_control.py "$OUT_CSV" "$RES/fig3_control.png" "$HIT") || fail "绘图失败"
fi
echo "$PLOT_OUT"

# --------------------------------------------------------------- 4. 汇总
step "4. 结果"
echo "$PLOT_OUT" | sed 's/^/  /'
echo
if [ "$CONTROL" = 0 ]; then echo "图   : $RES/fig3_repro.png"; else echo "图   : $RES/fig3_control.png"; fi
echo "数据 : $OUT_CSV"
echo
echo "判读：B$HIT 若从未跌破 50%，说明保护超过 $NMAX 个位置；"
echo "      若有具体交点，可与模型预测比对（W≈17-18 时 M1≈20-22, M2≈24-26）。"
