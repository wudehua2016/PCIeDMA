#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

REPS="${REPS:-3}"
PREFIX="${SERIES_PREFIX:-timeseries6}"
DUR="${SERIES_DUR:-8}"
WORK="${WORK:-/tmp/opencode}"

# clean environment: stop well-known services
for s in nginx redis-server mysql; do
  if systemctl is-active --quiet "$s"; then
    echo "stopping $s"
    sudo -n systemctl stop "$s" || true
  fi
done
if pgrep -x mysqld >/dev/null || pgrep -x nginx >/dev/null || pgrep -x redis-server >/dev/null; then
  echo "background server is still running" >&2
  exit 1
fi
if pgrep -f 'ffmpeg|benign_py_alloc|/tmp/opencode/busy' >/dev/null; then
  echo "background application is still running" >&2
  exit 1
fi

for f in a_tcache a_fastbin a_unlink a_spirit a_largebin w_idle w_benign w_benign_fb \
         overflowme_hold libshim.so flush_prog; do
  [ -e "$WORK/$f" ] || { echo "missing $WORK/$f; run build_all.sh" >&2; exit 1; }
done

echo "== clean heap/control =="
SERIES_PREFIX="$PREFIX" SERIES_DUR="$DUR" python3 collect2.py \
  "tcache:$WORK/a_tcache:$REPS" \
  "fastbin:$WORK/a_fastbin:$REPS" \
  "unlink:$WORK/a_unlink:$REPS" \
  "spirit:$WORK/a_spirit:$REPS" \
  "largebin:$WORK/a_largebin:$REPS" \
  "idle:$WORK/w_idle:$REPS" \
  "benign:$WORK/w_benign:$REPS" \
  "benign_fb:$WORK/w_benign_fb:$REPS"

echo "== clean stack =="
SERIES_PREFIX="$PREFIX" SERIES_DUR="$DUR" python3 collect_stack.py \
  "stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:$REPS" \
  "stack02:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/02-overwrite-ret:easy02:$REPS" \
  "overflow1:$WORK/overflowme_hold:overflow1:$REPS"

echo "== busy / mmap controls =="
REPS="$REPS" SERIES_PREFIX="$PREFIX" python3 collect_busy.py

echo "== analyze =="
python3 analyze_clean6.py --prefix "$PREFIX"
