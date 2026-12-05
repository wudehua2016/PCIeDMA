#!/bin/bash
# run_group.sh <rep> <idle|attack|control> <probe_seconds>
#
# One DMA batch for round 004.  Enforces the round-003 gate on every batch:
#   batch health -> verify-live -> emit-plan -> LLC flush -> stimulus ->
#   board probe (headerless plan.txt only) -> stop -> verify-live post ->
#   batch health post.
# No DMA address is ever taken from anywhere except the emitted plan.txt.
set -u
REP="${1:?rep}"; GROUP="${2:?group}"; DUR="${3:?seconds}"
W=/tmp/opencode/dma_measure_r005
R="$W/$REP"
D="$R/$GROUP"
GATE=/home/riscv/nanoBench/data/attack-hotspots-code/dma_addr_gate_r003.py
ATK=/home/riscv/nanoBench/data/attack-hotspots-code/attack_sync_s0
EV=/tmp/opencode/evset_r005.txt
FL=/tmp/opencode/flush_r005.txt
RR=/home/riscv/nanoBench/reload_refresh
IMG=/mnt/hugetlbfs/evset.img
BOARD=uisrc@166.111.238.97
BPLAN="/tmp/plan_r004_${REP}_${GROUP}.txt"
mkdir -p "$D" "$R/verify" "$R/plans"

log() { echo "[$(date -Is)] $*" | tee -a "$D/batch.log"; }
die() { log "ABORT: $*"; exit 9; }

[ -f "$R/gate/READY" ] || die "no READY for $REP"
if pgrep -f "attack_sync_s0|sender_sync" >/dev/null; then die "leftover attack/sender before batch"; fi

"$W/batch_health.sh" "${REP}_${GROUP}_pre" >/dev/null || die "pre health failed"

# --- gate layer 1: verify-live ---
sudo -n taskset -c 6 python3 "$GATE" verify-live --ready "$R/gate/READY" \
    --outdir "$R/verify/${GROUP}_pre" --max-age-seconds 3600 \
    > "$D/verify_pre.log" 2>&1 || die "verify-live pre DENY (see $D/verify_pre.log)"
grep -q "AUTHORIZATION: GRANTED" "$D/verify_pre.log" || die "verify-live pre did not grant"
log "verify-live pre ACCEPT"

# --- gate layer 2: emit-plan (runs verify-live again internally) ---
sudo -n taskset -c 6 python3 "$GATE" emit-plan --ready "$R/gate/READY" \
    --plan "$R/plans/plan_${GROUP}.txt" --audit-dir "$R/plans/audit_${GROUP}" \
    --max-age-seconds 3600 > "$D/emit_plan.log" 2>&1 || die "emit-plan REFUSE (see $D/emit_plan.log)"
grep -q "AUTHORIZATION: GRANTED" "$D/emit_plan.log" || die "emit-plan did not grant"
PLAN="$R/plans/plan_${GROUP}.txt"
PLAN_SHA=$(sha256sum "$PLAN" | awk '{print $1}')
log "emit-plan GRANTED plan_sha256=$PLAN_SHA rows=$(wc -l < "$PLAN")"

# --- cold baseline ---
taskset -c 6 "$W/flush_llc" 128 6 | tee -a "$D/batch.log" || die "flush failed"

# --- stimulus ---
SPID=""; APID=""; VPID=""
case "$GROUP" in
  idle) log "stimulus: none (idle)" ;;
  control)
    taskset -c 4 bash -c 'while :; do :; done' >/dev/null 2>&1 &
    SPID=$!
    log "stimulus: control busy loop pid=$SPID cpu=4 cmd='bash -c while :; do :; done'"
    ;;
  attack)
    cd "$D"
    LD_LIBRARY_PATH=$RR taskset -c 5 "$RR/sender_sync" 127.0.0.1 1350 \
        > sender.log 2>&1 &
    VPID=$!
    sleep 1
    kill -0 "$VPID" 2>/dev/null || die "victim failed to start"
    SC_IMG=$IMG SC_NOFLUSH=1 HOP_THRESH=200 LD_LIBRARY_PATH=$RR \
        taskset -c 4 stdbuf -oL "$ATK" pph "$EV" "$FL" 1000000 4 \
        > samples.csv 2> run.log &
    APID=$!
    sleep 1
    kill -0 "$APID" 2>/dev/null || die "attacker failed to start (see $D/run.log)"
    log "stimulus: attack victim=$VPID cpu=5 attacker=$APID cpu=4 samples_cap=1000000"
    ;;
  *) die "unknown group $GROUP" ;;
esac

# --- board side: headerless plan.txt only ---
scp -i /home/riscv/.ssh/id_ed25519_board -q "$PLAN" "$BOARD:$BPLAN" || die "scp plan failed"
BOARD_SHA=$(ssh -i /home/riscv/.ssh/id_ed25519_board -o BatchMode=yes "$BOARD" "sha256sum $BPLAN" | awk '{print $1}')
[ "$BOARD_SHA" = "$PLAN_SHA" ] || die "board plan sha mismatch $BOARD_SHA != $PLAN_SHA"
log "board plan installed sha=$BOARD_SHA (headerless)"
head -1 "$PLAN" | grep -q '^label,' && die "plan has a header"

# --- measure ---
T0=$(date -Is)
ssh -i /home/riscv/.ssh/id_ed25519_board -o BatchMode=yes "$BOARD" "timeout $((DUR+60)) python3 /tmp/probe_series2.py $BPLAN $DUR 0" \
    > "$D/probe.csv" 2> "$D/probe.err" || die "board probe failed (see $D/probe.err)"
T1=$(date -Is)
log "probe done $T0 .. $T1 rc=0 rows=$(($(wc -l < "$D/probe.csv")-1)) $(cat "$D/probe.err" | tail -1)"
[ "$(($(wc -l < "$D/probe.csv")-1))" -gt 1000 ] || die "probe produced too few rows"

# --- stop stimulus ---
if [ -n "$APID" ]; then
  kill -0 "$APID" 2>/dev/null && ALIVE=1 || ALIVE=0
  echo "attack_alive_at_probe_end=$ALIVE" >> "$D/batch.log"
  kill -TERM "$APID" 2>/dev/null; sleep 0.5; kill -KILL "$APID" 2>/dev/null
fi
if [ -n "$VPID" ]; then kill -TERM "$VPID" 2>/dev/null; sleep 0.2; kill -KILL "$VPID" 2>/dev/null; fi
if [ -n "$SPID" ]; then kill -TERM "$SPID" 2>/dev/null; sleep 0.2; kill -KILL "$SPID" 2>/dev/null; fi
wait 2>/dev/null

# --- post gate + health ---
sudo -n taskset -c 6 python3 "$GATE" verify-live --ready "$R/gate/READY" \
    --outdir "$R/verify/${GROUP}_post" --max-age-seconds 3600 \
    > "$D/verify_post.log" 2>&1 || die "verify-live post DENY: holder did not stay valid across batch"
grep -q "AUTHORIZATION: GRANTED" "$D/verify_post.log" || die "verify-live post did not grant"
log "verify-live post ACCEPT (holder alive across batch)"
"$W/batch_health.sh" "${REP}_${GROUP}_post" >/dev/null || die "post health failed"

# --- per-batch meta ---
{
  echo "rep=$REP group=$GROUP probe_seconds=$DUR"
  echo "probe_start=$T0"
  echo "probe_end=$T1"
  echo "plan=$PLAN"
  echo "plan_sha256=$PLAN_SHA"
  echo "board_plan=$BPLAN"
  echo "board_plan_sha256=$BOARD_SHA"
  echo "probe_csv=$D/probe.csv"
  echo "probe_rows=$(($(wc -l < "$D/probe.csv")-1))"
  echo "holder_pid=$(grep '^pid=' "$R/gate/READY" | cut -d= -f2)"
  echo "holder_starttime=$(grep '^starttime=' "$R/gate/READY" | cut -d= -f2)"
  echo "boot_id=$(grep '^boot_id=' "$R/gate/READY" | cut -d= -f2)"
  echo "manifest_sha256=$(grep '^manifest_sha256=' "$R/gate/READY" | cut -d= -f2)"
  case "$GROUP" in
    idle) echo "stimulus_command=(none)" ;;
    control) echo "stimulus_command=taskset -c 4 bash -c 'while :; do :; done'" ;;
    attack) echo "stimulus_command=LD_LIBRARY_PATH=$RR taskset -c 5 $RR/sender_sync 127.0.0.1 1350 ; SC_IMG=$IMG SC_NOFLUSH=1 HOP_THRESH=200 LD_LIBRARY_PATH=$RR taskset -c 4 $ATK pph $EV $FL 1000000 4" ;;
  esac
  echo "attack_rows=$([ -f "$D/samples.csv" ] && wc -l < "$D/samples.csv" || echo 0)"
  echo "attack_sha256=$(sha256sum "$ATK" | awk '{print $1}')"
  echo "sender_sha256=$(sha256sum "$RR/sender_sync" | awk '{print $1}')"
  echo "evset_sha256=$(sha256sum "$EV" | awk '{print $1}')"
  echo "flushset_sha256=$(sha256sum "$FL" | awk '{print $1}')"
  echo "flush_llc_sha256=$(sha256sum "$W/flush_llc" | awk '{print $1}')"
  echo "probe_script_sha256=$(ssh -i /home/riscv/.ssh/id_ed25519_board -o BatchMode=yes "$BOARD" 'sha256sum /tmp/probe_series2.py' | awk '{print $1}')"
} > "$D/meta.txt"
log "batch complete -> $D"
