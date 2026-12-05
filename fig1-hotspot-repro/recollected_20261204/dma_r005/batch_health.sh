#!/bin/bash
# batch_health.sh <tag> -- per-batch read-only health check (lspci/AER/CBox).
set -u
TAG="${1:?usage: batch_health.sh <tag>}"
W=/tmp/opencode/dma_measure_r005
OUT="$W/health/${TAG}.txt"
RAW="$W/health/${TAG}_raw"
mkdir -p "$RAW"
{
  echo "== tag =="; echo "$TAG"
  echo "== time =="; date -Is
  echo "== lspci 02:00.0 =="
  sudo -n lspci -vv -s 02:00.0 2>/dev/null | grep -E "LnkCap:|LnkSta:|DevSta:|CESta:|UESta:|NUMA node"
  echo "== dmesg AER count =="
  sudo -n dmesg 2>/dev/null | grep -c "AER"
  echo "== dmesg AER tail =="
  sudo -n dmesg 2>/dev/null | grep "AER" | tail -2
  echo "== slice_probe target (CPU4, socket0) =="
  sudo -n env LD_LIBRARY_PATH=/home/riscv/nanoBench/reload_refresh \
    taskset -c 4 /home/riscv/nanoBench/data/attack-hotspots-code/slice_probe_s0 \
    target 100000 "b${TAG}" > "$RAW/slice_probe_target.txt" 2>&1
  grep -E "argmax" "$RAW/slice_probe_target.txt" | tail -2
} | tee "$OUT"
