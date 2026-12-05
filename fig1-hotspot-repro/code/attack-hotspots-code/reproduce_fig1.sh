#!/bin/bash
# Reproduce the three panels of figs/academic/fig1 (hotspot summary figure).
#
#   (a) heap spraying dose-response      : run_spray_collect.sh + w_spray.c
#   (b) per-line paired effect (P+P set) : audited dma_runs_r004 -> canonical stats
#   (c) clean-environment candidates     : run_clean_hotspot.sh + classify_hotspots.py
#
# Usage:
#   ./reproduce_fig1.sh                     # all stages, paper-era dataset
#   ./reproduce_fig1.sh --panels a,c        # only panels a and c
#   ./reproduce_fig1.sh --stage build       # only build prerequisites
#   ./reproduce_fig1.sh --stage verify      # only check the three panels
#   ./reproduce_fig1.sh --dataset current   # use data/*.csv as-is (latest run)
#   ./reproduce_fig1.sh --recollect         # re-run (a)/(c) on the board
#   ./reproduce_fig1.sh --recollect-b       # re-measure (b) instead of re-analysing
#   ./reproduce_fig1.sh --force             # same as --recollect (re-run, overwrite)
#   ./reproduce_fig1.sh --dry-run           # print the commands only
#
# Dataset: by default the figure is rebuilt from the CSV set committed at git
# HEAD (the run it was drawn from).  The working tree may hold a later
# re-collection; --dataset current uses that, --recollect overwrites it.
#
# Requires: FPGA board reachable, hugepages, sudo -n, paramiko, numpy, matplotlib.
set -euo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
UPLOAD="${UPLOAD:-/home/riscv/paper/20250916-dma/upload}"
DATA="${DATA:-$UPLOAD/data}"
FIGDIR="${FIGDIR:-$UPLOAD/figs/academic}"
FDIR="${FDIR:-$UPLOAD/figs}"
WORK="${WORK:-/tmp/opencode}"
BOARD_HOST="${BOARD_HOST:-166.111.238.97}"
BOARD_USER="${BOARD_USER:-uisrc}"
BOARD_KEY="${BOARD_KEY:-/home/riscv/.ssh/id_ed25519_board}"
DMA_ROOT="${DMA_ROOT:-/home/riscv/nanoBench/data/attack-hotspots-code/dma_runs_r004}"

PANELS="a,b,c"
STAGE=""
FORCE=0
DRY=0
SKIP_BUILD=0
RECOLLECT_B=0
RECOLLECT=0
DATASET="paper"
SNAP="$WORK/fig1_canonical"
DDIR="$DATA"

# ---------------------------------------------------------------- helpers ---
c_ok="\033[32m"; c_warn="\033[33m"; c_err="\033[31m"; c_off="\033[0m"
log()  { printf "${c_ok}[%s]${c_off} %s\n" "$(date +%H:%M:%S)" "$*"; }
warn() { printf "${c_warn}[warn]${c_off} %s\n" "$*"; }
die()  { printf "${c_err}[fail]${c_off} %s\n" "$*" >&2; exit 1; }
run()  { if [ "$DRY" = 1 ]; then echo "    (dry) $*"; else "$@"; fi; }

usage() { sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 0; }

while [ $# -gt 0 ]; do
    case "$1" in
        --panels)     PANELS="$2"; shift 2 ;;
        --stage)      STAGE="$2"; shift 2 ;;
        --dataset)    DATASET="$2"; shift 2 ;;
        --force)      FORCE=1; RECOLLECT=1; DATASET=current; shift ;;
        --dry-run)    DRY=1; shift ;;
        --skip-build) SKIP_BUILD=1; shift ;;
        --recollect)  RECOLLECT=1; FORCE=1; DATASET=current; shift ;;
        --recollect-b) RECOLLECT_B=1; shift ;;
        -h|--help)    usage ;;
        *) die "unknown argument: $1" ;;
    esac
done
case "$DATASET" in paper|current) ;; *) die "--dataset must be paper or current" ;; esac

has_panel() { case ",$PANELS," in *",$1,"*) return 0 ;; *) return 1 ;; esac; }

# ------------------------------------------------------------ 0. preflight ---
check_board() {
    log "checking FPGA board ($BOARD_USER@$BOARD_HOST)"
    [ "$DRY" = 1 ] && { echo "    (dry) ssh probe + /dev/zc_dma_mem_0"; return; }
    python3 - "$BOARD_HOST" "$BOARD_USER" "$BOARD_KEY" <<'PY'
import sys, paramiko
host, user, key = sys.argv[1], sys.argv[2], sys.argv[3]
c = paramiko.SSHClient(); c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(host, username=user, key_filename=key, timeout=8,
          allow_agent=False, look_for_keys=False)
_i, o, _e = c.exec_command('ls -l /dev/zc_dma_mem_0 && lsmod | grep zc_dma_mem')
out = o.read().decode().strip()
c.close()
if '/dev/zc_dma_mem_0' not in out:
    sys.exit('board device missing')
print('   ', out.splitlines()[0])
PY
}

check_host() {
    command -v python3 >/dev/null || die "python3 missing"
    python3 -c "import numpy, matplotlib, paramiko" 2>/dev/null || die "python deps missing (numpy/matplotlib/paramiko)"
    command -v gcc >/dev/null || die "gcc missing"
    log "host toolchain ok"
    if ! sudo -n true 2>/dev/null; then die "passwordless sudo required"; fi
    log "sudo -n ok"
}

check_hugepages() {
    local free
    free=$(awk '/HugePages_Free/{print $2}' /proc/meminfo)
    log "hugepages free: ${free:-0}"
    if [ "${free:-0}" -lt 70 ]; then
        warn "free hugepages < 70; trying to raise to 200"
        run sudo -n sysctl -w vm.nr_hugepages=200 >/dev/null || true
    fi
    if ! mountpoint -q /mnt/hugetlbfs; then
        warn "/mnt/hugetlbfs not mounted; mounting"
        run sudo -n mkdir -p /mnt/hugetlbfs
        run sudo -n mount -t hugetlbfs none /mnt/hugetlbfs
    fi
}

# ---------------------------------------------------------------- 1. build ---
make_wrappers() {
    # w_spray takes: <count> <obj_size> <heap|mmap> <addrfile> <gofile>
    mk() { # name count size mode [hold]
        local name="$1" n="$2" s="$3" m="$4" hold="${5:-}"
        {
            echo '#!/bin/sh'
            [ -n "$hold" ] && echo 'export HOLD=1'
            echo "exec $WORK/w_spray $n $s $m \"\$1\" \"\$2\""
        } > "$WORK/ws_$name"
        chmod +x "$WORK/ws_$name"
    }
    mk h1k_256   1000   256  heap
    mk h10k_256  10000  256  heap
    mk h100k_32  100000 32   heap
    mk h10k_4k   10000  4096 heap
    mk m1k_256   1000   256  mmap
    mk m10k_4k   10000  4096 mmap
    mk h10k_hold 10000  256  heap hold
    log "wrote 7 ws_* wrappers in $WORK"
}

stage_build() {
    log "stage: build"
    if [ "$SKIP_BUILD" = 1 ]; then log "  skipped (--skip-build)"; return; fi
    [ -x "$WORK/a_tcache" ] || { log "  running build_all.sh"; run bash "$HERE/build_all.sh"; }
    if [ ! -x "$WORK/w_spray" ]; then
        log "  building w_spray"
        run gcc -O1 -o "$WORK/w_spray" "$WORK/w_spray.c" -I"$WORK"
    fi
    make_wrappers
}

# -------------------------------------------------- paper-era data snapshot --
materialize() {
    [ "$DATASET" = paper ] || return 0
    [ -f "$SNAP/.stamp" ] && { log "  using snapshot $SNAP"; return; }
    git -C "$UPLOAD" rev-parse --git-dir >/dev/null 2>&1 \
        || die "no git repository at $UPLOAD; use --dataset current"
    log "  materialising the paper-era CSVs from git HEAD into $SNAP"
    if [ "$DRY" = 1 ]; then
        echo "    (dry) git -C $UPLOAD archive HEAD 'data/*.csv' | tar -x -C $SNAP"
        return
    fi
    rm -rf "$SNAP"; mkdir -p "$SNAP"
    git -C "$UPLOAD" archive HEAD 'data/timeseries6_*.csv' 'data/spray1_*.csv' \
        | tar -x -C "$SNAP"
    [ -f "$SNAP/data/timeseries6_tcache_1.csv" ] \
        || die "git HEAD does not contain the timeseries6 CSVs"
    [ -f "$SNAP/data/spray1_h10k_hold_1.csv" ] \
        || die "git HEAD does not contain the spray1 CSVs"
    touch "$SNAP/.stamp"
}

resolve_dataset() {
    if [ "$RECOLLECT" = 1 ] || [ "$DATASET" = current ]; then
        DDIR="$DATA"; FDIR="${FDIR:-$UPLOAD/figs}"
    else
        materialize
        DDIR="$SNAP/data"; FDIR="${FDIR:-$SNAP/figs}"
    fi
}

c_label() {
    if [ "$DATASET" = paper ]; then
        echo "paper-era git HEAD snapshot"
    else
        echo "working tree data/ (latest collection)"
    fi
}

# ------------------------------------------------------------- 2. panel (c) --
verify_c() {
    python3 - "$WORK/clean6_summary.json" "$DATASET" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
mode = sys.argv[2]
print(f"  dataset       : {d['dataset']}")
print(f"  target        : {d['target_tp']}/{d['target_n']}")
print(f"  fastbin       : {d['fast_tp']}/{d['fast_n']}")
print(f"  stack         : {d['stack_tp']}/{d['stack_n']}")
print(f"  strict FP     : {d['strict_fp']}/{d['benign_n']}")
print(f"  excl mmap FP  : {d['strict_fp_no_mmap']}/{d['no_mmap_n']}")
# paper-era counts; the 2026-11-27 re-collection gives 4/15 and 1/12
exp = dict(target_tp=12, target_n=12, fast_tp=3, fast_n=3,
           stack_tp=9, stack_n=9, strict_fp=3, benign_n=15,
           strict_fp_no_mmap=0, no_mmap_n=12)
if mode == 'paper':
    ok = all(d[k] == v for k, v in exp.items())
    print('  matches figure (c):', 'YES' if ok else 'NO')
else:
    print('  current/fresh collection: counts may differ by run-to-run variance')
PY
}

stage_c() {
    log "stage: panel (c) clean-environment candidates  (~15 min if collected)"
    has_panel c || { log "  skipped"; return; }
    resolve_dataset
    if [ "$RECOLLECT" = 1 ]; then
        log "  re-collecting timeseries6 on the board"
        run bash "$HERE/run_clean_hotspot.sh"
    else
        log "  re-analysing $DDIR (no board needed)"
    fi
    run python3 "$HERE/analyze_clean6.py" --prefix timeseries6 \
        --data-dir "$DDIR" --fig-dir "$FDIR" --json "$WORK/clean6_summary.json" \
        --label "$(c_label)"
    if [ "$DRY" = 0 ]; then verify_c; fi
    run python3 "$HERE/classify_hotspots.py"
}

# ------------------------------------------------------------- 3. panel (a) --
stage_a() {
    log "stage: panel (a) heap spraying  (~10 min if collected)"
    has_panel a || { log "  skipped"; return; }
    resolve_dataset
    if [ "$RECOLLECT" = 1 ]; then
        log "  re-collecting spray1 on the board"
        run bash "$HERE/run_spray_collect.sh"
    else
        log "  re-analysing $DDIR (no board needed)"
    fi
    run python3 "$HERE/analyze_spray.py" --prefix spray1 \
        --data-dir "$DDIR" --fig-dir "$FDIR"
}

# ------------------------------------------------------------- 4. panel (b) --
verify_b() {
    python3 - "$DMA_ROOT" <<'PY'
import csv, os, statistics, sys
root = sys.argv[1]
path = os.path.join(root, 'stats_canonical.csv')
if not os.path.exists(path):
    sys.exit('missing ' + path)
rows = list(csv.DictReader(open(path)))
D = {}
for r in rows:
    D.setdefault((r['label'], r['rep']), {})[r['group']] = float(r['mean'])
ev = sorted({l for (l, _) in D if l.startswith('ev')})
reps = sorted({rr for (_, rr) in D})
# per-line mean across reps, then median over the 20 lines (matches the report)
atk_l = [statistics.median([D[(l, r)]['attack'] - D[(l, r)]['idle'] for r in reps
                            if (l, r) in D and 'attack' in D[(l, r)]]) for l in ev]
ctl_l = [statistics.median([D[(l, r)]['control'] - D[(l, r)]['idle'] for r in reps
                            if (l, r) in D and 'control' in D[(l, r)]]) for l in ev]
atk, ctl = statistics.median(atk_l), statistics.median(ctl_l)
tg = [D[('target', r)]['attack'] - D[('target', r)]['idle']
      for r in reps if ('target', r) in D]
print(f'  ev lines      : {len(ev)}   (mean-based, as in the figure)')
print(f'  attack-idle   : median {atk:+.2f} tick')
print(f'  control-idle  : median {ctl:+.2f} tick')
print(f'  net effect    : {atk-ctl:+.2f} tick')
print(f'  ratio         : {atk/ctl:.2f}x')
print(f'  target        : {statistics.median(tg):+.2f} tick  (per-rep {[round(x,2) for x in tg]})')
exp = dict(atk=-6.18, ctl=-1.72, net=-4.46, ratio=3.58, target=-2.71)
ok = (abs(atk-exp['atk']) < .05 and abs(ctl-exp['ctl']) < .05
      and abs(statistics.median(tg)-exp['target']) < .1)
print('  matches figure (b):', 'YES' if ok else 'NO')
PY
}

stage_b() {
    log "stage: panel (b) per-line paired effect"
    has_panel b || { log "  skipped"; return; }
    if [ "$RECOLLECT_B" = 1 ]; then
        log "  fresh collection requested (socket 0)"
        [ -f /mnt/hugetlbfs/evset0.img ] || {
            run sudo -n truncate -s 128M /mnt/hugetlbfs/evset0.img
            run sudo -n chmod 666 /mnt/hugetlbfs/evset0.img
        }
        [ -x /home/riscv/nanoBench/reload_refresh/build_evset.py ] || die "build_evset.py not found"
        run sudo -n taskset -c 4 python3 /home/riscv/nanoBench/reload_refresh/build_evset.py \
            --image /mnt/hugetlbfs/evset0.img --cpu 4 --no-model \
            --out "$WORK/evset_s0.txt" --flush-out "$WORK/flush_s0.txt"
        run sudo -n SC_DUR=20 python3 "$HERE/collect_s0.py" none attack
        warn "fresh collection gives idle/attack only; the audited figure also uses a control window"
        return
    fi
    [ -d "$DMA_ROOT" ] || die "audited dataset not found: $DMA_ROOT (set DMA_ROOT=...)"
    log "  re-running canonical analysis on $DMA_ROOT"
    run bash -c "cd '$DMA_ROOT' && cp -f stats_canonical.csv stats_canonical.csv.bak 2>/dev/null || true"
    run python3 "$DMA_ROOT/analyze_dma_r004_v2.py" "$DMA_ROOT"
    if [ "$DRY" = 0 ]; then verify_b; fi
}

# --------------------------------------------------------------- 5. figure ---
stage_plot() {
    log "stage: regenerate figures"
    [ -f "$FIGDIR/plot_fig1_summary.py" ] || die "plot_fig1_summary.py missing"
    for v in faithful fixed current; do
        run python3 "$FIGDIR/plot_fig1_summary.py" --variant "$v"
    done
}

# ------------------------------------------------------------ 6. verify (a) --
verify_a() {
    python3 - "${1:-$DATA}" <<'PY'
import csv, statistics, sys
from pathlib import Path
DATA = Path(sys.argv[1])
CASES = ['h1k_256', 'h10k_256', 'h100k_32', 'h10k_4k', 'h10k_hold', 'm1k_256', 'm10k_4k']
def hot(p):
    br, rt = {}, {}
    for r in csv.DictReader(open(p)):
        k = int(r['round']); rt[k] = float(r['time'])
        br.setdefault(k, []).append((r['label'], r['class'], int(r['rtt'])))
    v = []
    for k, s in br.items():
        cold = [x[2] for x in s if x[1].startswith('cold')]
        if not cold: continue
        b = statistics.median(cold)
        for l, c, rtt in s:
            if l.startswith('chunk') and 2.25 <= rt[k] < 4.5:
                v.append(1 if (b - rtt) >= 5 else 0)
    return 100 * sum(v) / len(v) if v else float('nan')
exp = dict(h1k_256=36.9, h10k_256=81.0, h100k_32=90.4, h10k_4k=85.6,
           h10k_hold=0.1, m1k_256=93.9, m10k_4k=78.7)
print('  case          heap hot%')
got = {}
for c in CASES:
    ps = sorted(DATA.glob(f'spray1_{c}_[0-9]*.csv'))
    if not ps: continue
    vals = [hot(p) for p in ps]
    got[c] = statistics.mean(vals)
    print(f'  {c:12s} {got[c]:6.1f}   (runs: ' +
          ', '.join(f'{x:.1f}' for x in vals) + ')')
ok = all(abs(got.get(c, 1e9) - v) < .15 for c, v in exp.items())
print('  matches figure (a):', 'YES' if ok else 'NO')
PY
}

# ------------------------------------------------------------------- main ---
needs_hw() { [ "$RECOLLECT" = 1 ] || [ "$RECOLLECT_B" = 1 ]; }

main() {
    log "reproduce fig1  |  panels=$PANELS  dataset=$DATASET  work=$WORK"
    case "$STAGE" in
        build) check_host; stage_build; exit 0 ;;
        c)
            check_host
            if needs_hw; then check_board; check_hugepages; stage_build; fi
            stage_c; exit 0 ;;
        a)
            check_host
            if needs_hw; then check_board; check_hugepages; stage_build; fi
            stage_a
            if [ "$DRY" = 0 ]; then verify_a "$DDIR"; fi
            exit 0 ;;
        b)
            check_host
            if [ "$RECOLLECT_B" = 1 ]; then check_board; check_hugepages; fi
            stage_b; exit 0 ;;
        plot)  stage_plot; exit 0 ;;
        verify)
            resolve_dataset
            verify_a "$DDIR"; verify_b
            if [ "$DRY" = 0 ]; then
                python3 "$HERE/analyze_clean6.py" --prefix timeseries6 \
                    --data-dir "$DDIR" --check-only \
                    --json "$WORK/clean6_summary.json" >/dev/null
                verify_c
            fi
            exit 0 ;;
    esac

    check_host
    if needs_hw; then check_board; check_hugepages; stage_build; fi

    if has_panel c; then stage_c; fi
    if has_panel a; then stage_a; fi
    if has_panel b; then stage_b; fi

    stage_plot
    if [ "$DRY" = 0 ]; then
        log "verification"
        if has_panel a; then verify_a "$DDIR"; fi
        if has_panel b; then verify_b; fi
    fi
    log "done. figures: $FIGDIR/fig1_repro.png / fig1_fixed.png / fig1_current.png"
}

main
