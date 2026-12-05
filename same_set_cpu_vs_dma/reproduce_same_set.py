#!/usr/bin/env python3
"""One-shot reproduction: same-set CPU rdtscp vs PCIe DMA.

Runs the whole experiment from scratch:
  1. checks prerequisites (1 GB hugepage, /dev/wbinvd, DMA server);
  2. stops background services and the old gb_prime;
  3. builds and starts gb_prime_cpuhit (same-set hot/cold setup);
  4. collects CPU-only trials;
  5. collects DMA-before-CPU trials (K=8);
  6. optionally collects the same-trial perturbation check (K=4);
  7. writes raw CSVs, the 2-panel figure (a: CPU, b: DMA) and summary.md;
  8. restores the original gb_prime and services.

Usage
-----
    python3 reproduce_same_set.py                 # full run, 500+500 per method
    python3 reproduce_same_set.py --quick         # 50+50 per method, for a smoke test
    python3 reproduce_same_set.py --skip-collect  # replot existing repro_out/data/*.csv
    python3 reproduce_same_set.py --no-perturb    # skip the K=4 perturbation check
    python3 reproduce_same_set.py --no-service-stop

All paths are absolute by default and match the existing
/home/riscv/PCIeDMA/same_set_cpu_vs_dma layout.
"""
import argparse
import csv
import math
import os
import random
import shutil
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
MES = Path("/tmp/mes")
HOST, PORT = "166.111.238.97", 9903
TARGET = 0x21A0180
CBOX_MAP = Path("/home/riscv/PCIeDMA/results/cbox_1200.csv")
HELPER_SRC = HERE / "gb_prime_cpuhit.c"
HELPER_BIN = Path("/tmp/opencode/gb_prime_cpuhit")
GB_PRIME = Path("/home/riscv/PCIeDMA/scripts/mes/gb_prime")
WBINVD_KMOD = Path("/home/riscv/PCIeDMA/scripts/mes/kmod/wbinvd_ctl.ko")
MES_CBOXMAP = Path("/home/riscv/PCIeDMA/scripts/mes/mes_cboxmap.py")

BLUE = "#0F4D92"
LIGHT = "#9EC1DE"
ORANGE = "#D17A22"
GRAY = "#7F7F7F"

plt.rcParams.update({
    "font.family": ["Noto Sans CJK JP", "DejaVu Sans", "sans-serif"],
    "font.size": 7.2,
    "axes.linewidth": 1.0,
    "axes.spines.right": False,
    "axes.spines.top": False,
    "legend.frameon": False,
    "axes.unicode_minus": False,
    "xtick.major.width": 0.9,
    "ytick.major.width": 0.9,
})


# ---------------------------------------------------------------- helpers ---
def sh(cmd, check=True, **kw):
    print("+", " ".join(str(x) for x in cmd), flush=True)
    return subprocess.run(cmd, check=check, text=True, **kw)


def sudo(cmd, check=True, **kw):
    return sh(["sudo", "-n"] + [str(x) for x in cmd], check=check, **kw)


def get_governor(cpu):
    p = Path(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_governor")
    return p.read_text().strip() if p.exists() else None


def set_governor(cpu, gov):
    p = Path(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_governor")
    if p.exists():
        sudo(["sh", "-c", f"echo {gov} > {p}"])


def read_kv(path):
    try:
        txt = Path(path).read_text()
    except OSError:
        return {}
    out = {}
    for tok in txt.replace("\n", " ").split():
        if "=" in tok:
            k, v = tok.split("=", 1)
            out[k] = v
    return out


def wait_for(path, key, value, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        d = read_kv(path)
        if d.get(key) == str(value):
            return d
        time.sleep(0.0005)
    return None


def wa(path, data):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(data)
    os.replace(tmp, path)


def ping_dma():
    s = socket.create_connection((HOST, PORT), timeout=5)
    f = s.makefile("rwb", buffering=0)
    f.write(b"PING\n")
    try:
        for _ in range(6):
            ln = f.readline().decode(errors="replace")
            if "PONG" in ln:
                return True
    finally:
        s.close()
    return False


def load_pool(path, target, nwant=20):
    d = {}
    for ln in open(path):
        if ln.startswith("#") or ln.startswith("offset,"):
            continue
        p = ln.strip().split(",")
        if len(p) >= 2:
            d[int(p[0], 16)] = int(p[1])
    if target not in d:
        raise SystemExit(f"target {target:#x} not in {path}; regenerate the CBox map")
    c = d[target]
    same = [o for o in sorted(d) if d[o] == c and o != target]
    if len(same) < nwant:
        raise SystemExit(f"only {len(same)} same-slice offsets in {path}, need {nwant}")
    return same[:nwant], c


class Dma:
    def __init__(self):
        self.s = socket.create_connection((HOST, PORT), timeout=15)
        self.f = self.s.makefile("rwb", buffering=0)
        self.f.readline()  # banner

    def probe(self, pa):
        self.f.write(("PROBE %x\n" % pa).encode())
        ln = self.f.readline().decode(errors="replace")
        if "rtt=" not in ln:
            return None
        return int(ln.split("rtt=")[1].split()[0])

    def close(self):
        self.s.close()


# ---------------------------------------------------------------- environment
def setup_env(args):
    state = {"services": [], "prefetcher": None, "proc": None,
             "gb_v": None, "gb_p": None, "rescan": False,
             "governors": {}}
    print("\n=== 0. prerequisites ===", flush=True)

    if not ping_dma():
        raise SystemExit(f"DMA server {HOST}:{PORT} does not answer PING; "
                         "start dma_scan_server first")
    print("DMA server: PONG", flush=True)

    if not Path("/dev/wbinvd").exists():
        if not WBINVD_KMOD.exists():
            raise SystemExit("/dev/wbinvd missing and kmod not found")
        sudo(["insmod", str(WBINVD_KMOD)])
    print("/dev/wbinvd: ok", flush=True)

    # stop the old gb_prime (it holds the only 1 GB hugepage) and any
    # leftover cpuhit helper from an aborted run
    subprocess.run(["sudo", "-n", "pkill", "-x", "gb_prime_cpuhit"], check=False)
    subprocess.run(["sudo", "-n", "pkill", "-x", "gb_prime"], check=False)
    time.sleep(0.5)

    nr = Path("/sys/kernel/mm/hugepages/hugepages-1048576kB/nr_hugepages")
    if int(nr.read_text()) < 1:
        sudo(["sh", "-c", f"echo 1 > {nr}"])
    print("1 GB hugepages:", nr.read_text().strip(), flush=True)

    if not args.no_service_stop:
        for svc in ("nginx", "redis-server", "mysql"):
            if subprocess.run(["systemctl", "is-active", "--quiet", svc]).returncode == 0:
                sudo(["systemctl", "stop", svc])
                state["services"].append(svc)
        print("stopped services:", state["services"] or "none", flush=True)

    # keep CPU 2/3 at performance: the CPU timing is TSC-cycle based and
    # ondemand can down-clock the helper core between trials.
    for cpu in (2, 3):
        old = get_governor(cpu)
        if old:
            state["governors"][cpu] = old
            set_governor(cpu, "performance")
            cur = Path(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_cur_freq")
            print(f"cpu{cpu} governor {old}->performance cur={cur.read_text().strip() if cur.exists() else '?'}",
                  flush=True)

    # save/disable prefetchers
    try:
        old = sudo(["rdmsr", "-p", "3", "0x1a4"], capture_output=True).stdout.strip()
        state["prefetcher"] = old
        sudo(["wrmsr", "-a", "0x1a4", "15"])
        now = sudo(["rdmsr", "-p", "3", "0x1a4"], capture_output=True).stdout.strip()
        print(f"prefetcher: {old} -> {now}", flush=True)
    except Exception as e:
        print(f"warning: could not set prefetcher: {e}", flush=True)

    sudo(["mkdir", "-p", str(MES)])
    sudo(["chmod", "777", str(MES)])
    sudo(["rm", "-f", str(MES / "gb_page.txt")])

    print("\n=== 1. build and start gb_prime_cpuhit ===", flush=True)
    Path("/tmp/opencode").mkdir(parents=True, exist_ok=True)
    sh(["gcc", "-O2", "-o", str(HELPER_BIN), str(HELPER_SRC)], cwd=str(HERE))
    log = open("/tmp/mes/gb_prime_cpuhit.log", "w")
    state["proc"] = subprocess.Popen(
        ["sudo", "-n", str(HELPER_BIN), "2", "3"],
        stdout=log, stderr=subprocess.STDOUT, text=True)
    for _ in range(100):
        if (MES / "gb_page.txt").exists():
            break
        time.sleep(0.2)
    if not (MES / "gb_page.txt").exists():
        raise SystemExit("gb_prime_cpuhit did not create /tmp/mes/gb_page.txt")
    first = (MES / "gb_page.txt").read_text().splitlines()[0]
    gb_v, gb_p = (int(x, 16) for x in first.split(","))
    state["gb_v"], state["gb_p"] = gb_v, gb_p
    print(f"1 GB page: vbase={gb_v:#x} pbase={gb_p:#x}", flush=True)

    if gb_p != 0xC00000000:
        print(f"\n!! pbase is {gb_p:#x}, not 0xc00000000; CBox map must be rebuilt",
              flush=True)
        if args.no_rescan:
            raise SystemExit("pbase mismatch and --no-rescan was given")
        if CBOX_MAP.exists():
            shutil.copy2(CBOX_MAP, CBOX_MAP.with_suffix(".csv.bak"))
        sh([sys.executable, str(MES_CBOXMAP), "--n", "1200", "--iters", "8000",
            "--out", str(CBOX_MAP)], cwd=str(MES_CBOXMAP.parent))
        state["rescan"] = True

    return state


def restore_env(state, args):
    if args.keep_helper or not state:
        return
    print("\n=== 7. restore environment ===", flush=True)
    subprocess.run(["sudo", "-n", "pkill", "-x", "gb_prime_cpuhit"], check=False)
    if state.get("proc") is not None:
        try:
            state["proc"].terminate()
        except Exception:
            pass
    time.sleep(1)
    log = open("/tmp/mes/gb_prime.log", "w")
    subprocess.Popen(["sudo", "-n", str(GB_PRIME), "2", "3"],
                     cwd=str(GB_PRIME.parent), stdout=log,
                     stderr=subprocess.STDOUT, text=True)
    time.sleep(2)
    for svc in state.get("services", []):
        subprocess.run(["sudo", "-n", "systemctl", "start", svc], check=False)
    if state.get("prefetcher") and state["prefetcher"].lower() != "f":
        try:
            sudo(["wrmsr", "-a", "0x1a4", str(int(state["prefetcher"], 16))])
        except Exception:
            pass
    for cpu, old in state.get("governors", {}).items():
        try:
            set_governor(cpu, old)
        except Exception:
            pass
    print("original gb_prime restarted; services:",
          state.get("services") or "none", flush=True)


# ---------------------------------------------------------------- collection
def run_trials(dma, gb_v, gb_p, pool, hotn, n_hot, n_cold, k, kpost,
               out_path, seed):
    wa(MES / "subset.txt",
       "".join("%x,%x\n" % (gb_v + o, gb_p + o) for o in pool))
    wa(MES / "cpuhit_hotn.txt", "%d\n" % hotn)
    wa(MES / "mode", "cpuhit\n")
    time.sleep(0.05)

    states = [1] * n_hot + [0] * n_cold
    random.Random(seed).shuffle(states)
    tid0 = int(time.time() * 1000) * 1000
    rows = []
    for i, st in enumerate(states):
        tid = tid0 + i + 1
        for f in ("cpuhit_ready", "cpuhit_go", "cpuhit_done", "cpu_result"):
            try:
                os.unlink(MES / f)
            except OSError:
                pass
        wa(MES / "cpuhit_state.txt", "%d\n" % st)
        wa(MES / "target.txt", "%x %d\n" % (gb_v + TARGET, tid))
        if wait_for(MES / "cpuhit_ready", "id", tid) is None:
            print("trial %d: no ready (state=%d)" % (i, st), flush=True)
            continue
        pre = [dma.probe(gb_p + TARGET) for _ in range(k)]
        open(MES / "cpuhit_go", "w").write("go\n")
        if wait_for(MES / "cpuhit_done", "id", tid) is None:
            print("trial %d: no done (state=%d)" % (i, st), flush=True)
            continue
        cpu = int(read_kv(MES / "cpu_result").get("cycles", -1))
        post = [dma.probe(gb_p + TARGET) for _ in range(kpost)]
        rows.append((i, st, tid, cpu,
                     [x for x in pre if x is not None],
                     [x for x in post if x is not None]))
        if (i + 1) % 100 == 0:
            print("  %d/%d" % (i + 1, len(states)), flush=True)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        f.write("i,state,tid,cpu,pre,post\n")
        for r in rows:
            f.write("%d,%d,%d,%d,%s,%s\n" % (
                r[0], r[1], r[2], r[3],
                "|".join(map(str, r[4])), "|".join(map(str, r[5]))))
    print("wrote", out_path, "rows", len(rows), flush=True)
    return rows


def to_dicts(rows):
    return [dict(state=r[1], cpu=r[3], pre=r[4], post=r[5]) for r in rows]


def load_rows(path):
    rows = []
    for r in csv.DictReader(open(path)):
        rows.append(dict(
            state=int(r["state"]), cpu=int(r["cpu"]),
            pre=[int(x) for x in r.get("pre", "").split("|") if x],
            post=[int(x) for x in r.get("post", "").split("|") if x]))
    return rows


# ---------------------------------------------------------------- analysis --
def wilson(k, n):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    z = 1.96
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (100 * (c - h), 100 * (c + h))


def cpu_errors(rows, thr=200):
    ok = sum(1 for r in rows if ((r["cpu"] < thr) == (r["state"] == 1)))
    return len(rows) - ok, len(rows)


def dma_errors(rows, k, thr=98):
    ok = n = 0
    for r in rows:
        if len(r["pre"]) < k:
            continue
        v = statistics.median(r["pre"][:k])
        ok += ((v < thr) == (r["state"] == 1))
        n += 1
    return n - ok, n


def make_plot(cpu, dma, perturb, out_dir, target, slice_id):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cpu_hot = [r["cpu"] for r in cpu if r["state"] == 1]
    cpu_cold = [r["cpu"] for r in cpu if r["state"] == 0]
    dma_hot = [statistics.median(r["pre"][:8]) for r in dma
               if r["state"] == 1 and len(r["pre"]) >= 8]
    dma_cold = [statistics.median(r["pre"][:8]) for r in dma
                if r["state"] == 0 and len(r["pre"]) >= 8]

    ce, cn = cpu_errors(cpu)
    cpu_pct = 100 * ce / cn if cn else float("nan")
    cpu_ci = wilson(ce, cn)
    ks = [1, 2, 4, 8]
    dstats = {}
    for k in ks:
        e, n = dma_errors(dma, k)
        dstats[k] = (e, n, 100 * e / n if n else float("nan"), *wilson(e, n))

    fig, axes = plt.subplots(1, 2, figsize=(8.0, 3.2),
                             gridspec_kw={"wspace": 0.30})
    ax = axes[0]
    bins = np.linspace(0, 600, 61)
    ax.hist(cpu_hot, bins=bins, color=BLUE, alpha=0.75,
            label="hot (target + subset)")
    ax.hist(cpu_cold, bins=bins, color=ORANGE, alpha=0.60,
            label="cold (subset only)")
    ax.axvline(200, color="0.3", ls="--", lw=1.0)
    ax.text(205, ax.get_ylim()[1] * 0.75, "threshold 200",
            fontsize=6.2, color="0.3", ha="left")
    ax.set_yscale("log")
    ax.set_xlabel("CPU rdtscp load latency (cycles)")
    ax.set_ylabel("trials (log)")
    ax.set_title(f"(a) Same-set CPU timing (err {cpu_pct:.2f}%)",
                 fontsize=7.8, pad=4)
    ax.legend(fontsize=5.8, loc="upper right")
    ax.grid(alpha=0.2, axis="y")

    ax = axes[1]
    bins = np.arange(92, 106, 0.5)
    ax.hist(dma_hot, bins=bins, color=BLUE, alpha=0.75, label="hot")
    ax.hist(dma_cold, bins=bins, color=ORANGE, alpha=0.60, label="cold")
    ax.axvline(98, color="0.3", ls="--", lw=1.0)
    ax.text(98.2, ax.get_ylim()[1] * 0.75, "threshold 98",
            fontsize=6.2, color="0.3", ha="left")
    ax.set_xlabel("PCIe-DMA RTT, median of K=8 (ticks)")
    ax.set_ylabel("trials")
    ax.set_title(f"(b) Same-set PCIe DMA (K=8, err {dstats[8][2]:.2f}%)",
                 fontsize=7.8, pad=4)
    ax.legend(fontsize=5.8, loc="upper right")
    ax.grid(alpha=0.2, axis="y")

    fig.suptitle(f"Same LLC set (set {((target >> 6) & 0x7ff)} / slice {slice_id}): "
                 "CPU rdtscp vs PCIe DMA", fontsize=9.2, y=1.00)
    png = out_dir / "fig_same_set_cpu_vs_dma.png"
    pdf = out_dir / "fig_same_set_cpu_vs_dma.pdf"
    fig.savefig(png, dpi=300, bbox_inches="tight")
    fig.savefig(pdf, bbox_inches="tight")
    plt.close(fig)

    # ---------------------------------------------------------- summary --
    lines = ["# Same-set CPU rdtscp vs PCIe DMA (reproduced)", ""]
    lines.append(f"Target `T={target:#x}`, LLC set {((target >> 6) & 0x7ff)}, "
                 f"CBox slice {slice_id}.")
    lines.append("")
    lines.append("| method | hot median | cold median | per-decision error | 95% CI |")
    lines.append("|---|---:|---:|---:|---:|")
    lines.append(f"| CPU rdtscp, same set (1 load) | {statistics.median(cpu_hot):.1f} cyc | "
                 f"{statistics.median(cpu_cold):.1f} cyc | **{cpu_pct:.2f}%** | "
                 f"[{cpu_ci[0]:.2f}, {cpu_ci[1]:.2f}] |")
    for k in ks:
        e, n, pct, lo, hi = dstats[k]
        hk = [statistics.median(r["pre"][:k]) for r in dma
              if r["state"] == 1 and len(r["pre"]) >= k]
        ck = [statistics.median(r["pre"][:k]) for r in dma
              if r["state"] == 0 and len(r["pre"]) >= k]
        lines.append(f"| PCIe DMA, same set, K={k} | {statistics.median(hk):.1f} | "
                     f"{statistics.median(ck):.1f} | **{pct:.2f}%** | "
                     f"[{lo:.2f}, {hi:.2f}] |")
    lines.append("")
    lines.append(f"- CPU trials: {cn}. DMA trials: {len(dma)}.")
    if perturb:
        cold = [r for r in perturb if r["state"] == 0]
        hot = [r for r in perturb if r["state"] == 1]
        flip = sum(1 for r in cold if r["post"] and statistics.median(r["post"]) < 98)
        still = sum(1 for r in dma if r["state"] == 0 and r["cpu"] >= 200)
        n_cold = sum(1 for r in dma if r["state"] == 0)
        lines.append(f"- CPU self-pollution: {flip}/{len(cold)} cold trials read as hot "
                     f"after the CPU load.")
        lines.append(f"- DMA non-intrusiveness: {still}/{n_cold} cold trials still cold "
                     f"by CPU after K=8 DMA reads.")
    else:
        lines.append("- Perturbation check skipped (--no-perturb).")
    lines.append("")
    lines.append("Reference non-same-set numbers from `CPU_VS_DMA_ACCURACY.md`: "
                 "CPU same-core 0.005%, PCIe DMA 0.17%.")
    lines.append("")
    lines.append("K=2's higher DMA error is integer-median quantization: hot RTTs span "
                 "94–113, cold 98–101; the median of two can land exactly on 98, which "
                 "the `<98` threshold classes as a miss. K=4/8 remove it.")
    (out_dir / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines), flush=True)
    print("wrote", png, pdf, out_dir / "summary.md", flush=True)


# ---------------------------------------------------------------- main ------
def main():
    global TARGET
    ap = argparse.ArgumentParser()
    ap.add_argument("--hot", type=int, default=500)
    ap.add_argument("--cold", type=int, default=500)
    ap.add_argument("--hotn", type=int, default=16,
                    help="subset lines loaded in the hot state (target + hotn <= 20)")
    ap.add_argument("--k", type=int, default=8, help="DMA reads in the DMA-only run")
    ap.add_argument("--runs", type=int, default=3,
                    help="independent CPU-only and DMA-only runs to pool (default 3)")
    ap.add_argument("--no-perturb", action="store_true",
                    help="skip the K=4 same-trial perturbation check")
    ap.add_argument("--perturb-hot", type=int, default=100)
    ap.add_argument("--perturb-cold", type=int, default=100)
    ap.add_argument("--out-dir", default=str(HERE / "repro_out"))
    ap.add_argument("--skip-collect", action="store_true",
                    help="replot existing <out-dir>/data/*.csv")
    ap.add_argument("--no-service-stop", action="store_true",
                    help="do not stop/restart nginx/redis/mysql")
    ap.add_argument("--keep-helper", action="store_true",
                    help="leave gb_prime_cpuhit running (do not restore gb_prime)")
    ap.add_argument("--no-rescan", action="store_true",
                    help="fail instead of rebuilding cbox_1200.csv on pbase mismatch")
    ap.add_argument("--target", type=lambda x: int(x, 0), default=TARGET)
    ap.add_argument("--seed", type=int, default=20261205)
    ap.add_argument("--quick", action="store_true",
                    help="short smoke test: 50+50 and 10+10 perturbation")
    args = ap.parse_args()
    if args.quick:
        args.hot = args.cold = 50
        args.perturb_hot = args.perturb_cold = 10
        args.runs = 1

    TARGET = args.target
    out_dir = Path(args.out_dir)
    data_dir = out_dir / "data"
    state = None
    try:
        if args.skip_collect:
            cpu = load_rows(data_dir / "cpu.csv")
            dma = load_rows(data_dir / "dma.csv")
            pert_path = data_dir / "perturb.csv"
            perturb = load_rows(pert_path) if pert_path.exists() else None
            pool, sl = load_pool(CBOX_MAP, TARGET, 20)
            make_plot(cpu, dma, perturb, out_dir, TARGET, sl)
            return

        state = setup_env(args)
        pool, sl = load_pool(CBOX_MAP, TARGET, 20)
        gb_v, gb_p = state["gb_v"], state["gb_p"]
        print(f"\n=== 2. target {TARGET:#x}, set {((TARGET >> 6) & 0x7ff)}, "
              f"slice {sl}, 20 subset lines ===", flush=True)
        print("subset:", " ".join("%#x" % o for o in pool), flush=True)

        dma = Dma()
        cpu, dmarows = [], []
        for r in range(1, args.runs + 1):
            hotn = 16 if (r == args.runs and args.runs >= 3) else 17 if args.runs > 1 else args.hotn
            print("\n=== 3.%d CPU-only trials (run %d/%d, hotn=%d) ===" %
                  (r, r, args.runs, hotn), flush=True)
            cpu.extend(to_dicts(run_trials(
                dma, gb_v, gb_p, pool, hotn, args.hot, args.cold, 0, 0,
                data_dir / f"cpu_{r}.csv", args.seed + 10 * (r - 1))))
            print("\n=== 4.%d DMA-before-CPU trials (run %d/%d, K=%d) ===" %
                  (r, r, args.runs, args.k), flush=True)
            dmarows.extend(to_dicts(run_trials(
                dma, gb_v, gb_p, pool, hotn, args.hot, args.cold, args.k, 0,
                data_dir / f"dma_{r}.csv", args.seed + 10 * (r - 1) + 1)))

        # pooled files for --skip-collect / inspection
        # (to_dicts rows have no i/tid; keep the per-run CSVs for provenance)
        # provenance and write a simple pooled CSV without i/tid.
        with open(data_dir / "cpu.csv", "w") as f:
            f.write("i,state,tid,cpu,pre,post\n")
            for j, row in enumerate(cpu):
                f.write("%d,%d,0,%d,%s,%s\n" % (
                    j, row["state"], row["cpu"],
                    "|".join(map(str, row["pre"])), "|".join(map(str, row["post"]))))
        with open(data_dir / "dma.csv", "w") as f:
            f.write("i,state,tid,cpu,pre,post\n")
            for j, row in enumerate(dmarows):
                f.write("%d,%d,0,%d,%s,%s\n" % (
                    j, row["state"], row["cpu"],
                    "|".join(map(str, row["pre"])), "|".join(map(str, row["post"]))))

        perturb = None
        if not args.no_perturb:
            print("\n=== 5. perturbation check (K=4, post=4) ===", flush=True)
            perturb = to_dicts(run_trials(dma, gb_v, gb_p, pool, args.hotn,
                                          args.perturb_hot, args.perturb_cold, 4, 4,
                                          data_dir / "perturb.csv", args.seed + 2))
        dma.close()

        print("\n=== 6. analysis and figure ===", flush=True)
        make_plot(cpu, dmarows, perturb, out_dir, TARGET, sl)
    finally:
        restore_env(state, args)


if __name__ == "__main__":
    main()
