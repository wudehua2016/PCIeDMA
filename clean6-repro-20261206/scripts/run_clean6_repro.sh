#!/bin/bash
# Re-collect the clean6 dataset on the local host + Zynq board.
# Writes to /home/riscv/PCIeDMA/clean6-repro-20261206/run_20261206.
set -euo pipefail

RUN=/home/riscv/PCIeDMA/clean6-repro-20261206/run_20261206
WORK=${WORK:-/tmp/opencode}
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"
PREFIX=timeseries6_repro
REPS=3
DUR=8

mkdir -p "$RUN/data" "$RUN/figs" "$RUN/analysis"

# Remember which services were active; restore only those afterwards.
SERVICES=""
for s in nginx redis-server mysql; do
    if systemctl is-active --quiet "$s"; then
        SERVICES="$SERVICES $s"
    fi
done
echo "services to restore:$SERVICES"

cleanup() {
    rc=$?
    echo "cleanup: restarting services"
    for s in $SERVICES; do
        sudo -n systemctl start "$s" 2>/dev/null || true
    done
    exit $rc
}
trap cleanup EXIT

for s in nginx redis-server mysql; do
    sudo -n systemctl stop "$s" 2>/dev/null || true
done
sleep 2

if pgrep -x mysqld >/dev/null || pgrep -x nginx >/dev/null || pgrep -x redis-server >/dev/null; then
    echo "background server still running" >&2
    exit 1
fi
if pgrep -f 'ffmpeg|benign_py_alloc|/tmp/opencode/busy' >/dev/null; then
    echo "background application still running" >&2
    exit 1
fi

cd /home/riscv/paper/20250916-dma/upload

echo "== clean heap/control =="
SERIES_PREFIX="$PREFIX" SERIES_DUR="$DUR" python3 "$SCRIPTS/collect2.py" \
  "tcache:$WORK/a_tcache:$REPS" \
  "fastbin:$WORK/a_fastbin:$REPS" \
  "unlink:$WORK/a_unlink:$REPS" \
  "spirit:$WORK/a_spirit:$REPS" \
  "largebin:$WORK/a_largebin:$REPS" \
  "idle:$WORK/w_idle:$REPS" \
  "benign:$WORK/w_benign:$REPS" \
  "benign_fb:$WORK/w_benign_fb:$REPS"

echo "== clean stack =="
SERIES_PREFIX="$PREFIX" SERIES_DUR="$DUR" python3 "$SCRIPTS/collect_stack.py" \
  "stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:$REPS" \
  "stack02:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/02-overwrite-ret:easy02:$REPS" \
  "overflow1:$WORK/overflowme_hold:overflow1:$REPS"

echo "== busy / mmap controls =="
SERIES_PREFIX="$PREFIX" REPS="$REPS" python3 "$SCRIPTS/collect_busy.py"

echo "== analyze =="
python3 "$SCRIPTS/analyze_clean6.py" \
  --prefix "$PREFIX" \
  --data-dir "$RUN/data" \
  --fig-dir "$RUN/figs" \
  --json "$RUN/analysis/clean6_repro.json" \
  --label "re-collected 2026-12-06 (clean6 protocol, 3 reps)"

echo "done: $RUN"
