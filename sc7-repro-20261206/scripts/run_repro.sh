#!/bin/bash
# Re-run the SC7 LLC-occupancy reproduction on this machine.
#
# This recreates the four CSVs read by plot_llc_timeline.py:
#   build.csv   current build_evset.py (attack construction)
#   new.csv     benign 128 MB "new" workload
#   stream.csv  benign 128 MB streaming workload
#   fit.csv     benign 32 MB LLC-fitting workload
#
# The benign commands are reconstructions, not the lost original commands.
# See ../README.md before comparing numbers with SC7_LLC_OCCUPANCY_RESULTS.md.

set -euo pipefail

BASE=/home/riscv/PCIeDMA/sc7-repro-20261206
RR=/home/riscv/nanoBench/reload_refresh
SCRIPTS="$BASE/scripts"
OUT="$BASE/llc_tl"
HUGETLB=/mnt/hugetlbfs
IMG="$HUGETLB/evset.img"
CPU=14

mkdir -p "$OUT" "$BASE/figs"

# 1. resctrl (RDT/CMT) must be mounted.
if ! mountpoint -q /sys/fs/resctrl; then
    sudo -n mount -t resctrl resctrl /sys/fs/resctrl
fi

# 2. build_evset.py needs a 128 MB hugetlbfs image.
if ! mountpoint -q "$HUGETLB"; then
    sudo -n sysctl -w vm.nr_hugepages=200
    sudo -n mount -t hugetlbfs none "$HUGETLB"
fi
sudo -n truncate -s 128M "$IMG"
sudo -n chmod 666 "$IMG"

# 3. Sample LLC occupancy at ~20 ms while each workload runs.
#    The build workload writes evset_offsets.txt / flush_offsets.txt in $RR.
sudo -n python3 "$SCRIPTS/llc_timeline.py" \
    build "$OUT/build.csv" 25 \
    "taskset -c $CPU python3 $RR/build_evset.py"

sudo -n python3 "$SCRIPTS/llc_timeline.py" \
    new "$OUT/new.csv" 6 \
    "taskset -c $CPU python3 $SCRIPTS/sc7_workload.py new 128 4"

sudo -n python3 "$SCRIPTS/llc_timeline.py" \
    stream "$OUT/stream.csv" 6 \
    "taskset -c $CPU python3 $SCRIPTS/sc7_workload.py stream 128 4"

sudo -n python3 "$SCRIPTS/llc_timeline.py" \
    fit "$OUT/fit.csv" 10 \
    "taskset -c $CPU python3 $SCRIPTS/sc7_workload.py fit 32 9"

# 4. Plot into this reproduction directory, never into the paper's figs/.
python3 "$SCRIPTS/plot_llc_timeline.py"

echo
echo "CSV:    $OUT"
echo "Figure: $BASE/figs/sc7_llc_occupancy_zh.png"
