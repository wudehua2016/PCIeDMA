#!/bin/bash
# Wrapper for fig1 hotspot reproduction.
#
# It keeps the original paper-era data and the audited dma_runs_r004 dataset
# outside this bundle (they are hundreds of MB), but writes all analysis
# figures into this bundle.
set -euo pipefail

BUNDLE=$(cd "$(dirname "$0")" && pwd)

# Original upload tree (contains data/ and figs/). Override if moved.
export UPLOAD="${UPLOAD:-/home/riscv/paper/20250916-dma/upload}"
export DATA="${DATA:-$UPLOAD/data}"

# Figures produced by this bundle.
export FIGDIR="${FIGDIR:-$BUNDLE/figs/academic}"
export FDIR="${FDIR:-$BUNDLE/figs}"

# Audited canonical DMA dataset for panel (b).
export DMA_ROOT="${DMA_ROOT:-/home/riscv/nanoBench/data/attack-hotspots-code/dma_runs_r004}"

# SSH key only; the original script used a hard-coded password.
export BOARD_KEY="${BOARD_KEY:-/home/riscv/.ssh/id_ed25519_board}"

exec bash "$BUNDLE/code/attack-hotspots-code/reproduce_fig1.sh" "$@"
