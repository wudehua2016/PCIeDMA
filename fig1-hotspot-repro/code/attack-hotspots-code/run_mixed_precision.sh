#!/bin/bash
set -euo pipefail

cd "$(dirname "$0")"

MODE="${1:-all}"                 # collect | analyze | all
REPS="${REPS:-2}"
PREFIX="${SERIES_PREFIX:-timeseries5}"
DUR="${SERIES_DUR:-8}"
WORK="${WORK:-/tmp/opencode}"
STACK_BIN="${STACK_BIN:-/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64}"
BOARD_HOST="${BOARD_HOST:-166.111.238.97}"
BOARD_USER="${BOARD_USER:-uisrc}"
BOARD_PASS="${BOARD_PASS:-root}"

case "$MODE" in
  collect|analyze|all) ;;
  *) echo "usage: $0 [collect|analyze|all]" >&2; exit 2 ;;
esac

need_file() {
  [ -e "$1" ] || { echo "missing: $1" >&2; exit 1; }
}

check_python() {
  python3 - <<'PY'
import numpy, matplotlib, paramiko
PY
}

check_board() {
  python3 - <<PY
import sys, paramiko
c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("$BOARD_HOST", username="$BOARD_USER", password="$BOARD_PASS", timeout=8)
si, so, se = c.exec_command("test -c /dev/zc_dma_mem_0 && echo ok")
out = so.read().decode()
c.close()
if "ok" not in out:
    sys.exit(1)
PY
}

check_collect_env() {
  check_python
  check_board
  for f in a_tcache a_fastbin a_unlink a_spirit a_largebin w_idle w_benign \
           overflowme_hold libshim.so flush_prog; do
    need_file "$WORK/$f"
  done
  need_file "$WORK/nginx_bench.conf"
  need_file "$WORK/httpdir/big.bin"
  need_file "$WORK/benign_big.txt"
  need_file "$WORK/mysql-data"
  for c in nginx redis-server redis-benchmark mysqld mysqlslap curl; do
    command -v "$c" >/dev/null || { echo "missing command: $c" >&2; exit 1; }
  done
  need_file "$STACK_BIN/01-local-overflow"
  need_file "$STACK_BIN/02-overwrite-ret"
}

collect() {
  if [ "${DRY_RUN:-0}" = "1" ]; then
    echo "[dry-run] python3 start_bg.py"
    echo "[dry-run] SERIES_PREFIX=$PREFIX SERIES_DUR=$DUR python3 collect2.py ..."
    echo "[dry-run] SERIES_PREFIX=$PREFIX SERIES_DUR=$DUR python3 collect_stack.py ..."
    echo "[dry-run] python3 stop_bg.py"
    return
  fi

  check_collect_env
  cleanup() { python3 stop_bg.py >/dev/null 2>&1 || true; }
  trap cleanup EXIT INT TERM

  echo "== start background =="
  python3 start_bg.py

  echo "== collect heap attacks / controls =="
  SERIES_PREFIX="$PREFIX" SERIES_DUR="$DUR" python3 collect2.py \
    "tcache:$WORK/a_tcache:$REPS" \
    "fastbin:$WORK/a_fastbin:$REPS" \
    "unlink:$WORK/a_unlink:$REPS" \
    "spirit:$WORK/a_spirit:$REPS" \
    "largebin:$WORK/a_largebin:$REPS" \
    "idle:$WORK/w_idle:$REPS" \
    "benign:$WORK/w_benign:$REPS"

  echo "== collect stack attacks =="
  SERIES_PREFIX="$PREFIX" SERIES_DUR="$DUR" python3 collect_stack.py \
    "stack01:$STACK_BIN/01-local-overflow:easy01:$REPS" \
    "stack02:$STACK_BIN/02-overwrite-ret:easy02:$REPS" \
    "overflow1:$WORK/overflowme_hold:overflow1:$REPS"

  echo "== stop background =="
  python3 stop_bg.py
  trap - EXIT INT TERM
}

analyze() {
  check_python
  python3 analyze_mixed_precision.py --prefix "$PREFIX"
}

if [ "$MODE" = "collect" ] || [ "$MODE" = "all" ]; then
  collect
fi
if [ "$MODE" = "analyze" ] || [ "$MODE" = "all" ]; then
  analyze
fi
