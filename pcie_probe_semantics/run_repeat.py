#!/usr/bin/env python3
"""Minimal repeated-read experiment: does a DMA miss allocate/perturb state?

Per trial:
  1. holder (mode hot) maps 1 GB, flushes all 256 same-set rows, reads B0 once;
  2. host verifies H=B0 and C=evset[cold-index] with per-address pagemap gates;
  3. board probe reads H hot_reads times, then C cold_reads times;
  4. trial records H_rtts and C_rtts.

If C is non-allocating/non-perturbing, all C reads stay at the cold RTT
(~101).  If the first C read is cold and later reads become hot (~94), the
DMA read changed the state.

This is intentionally separate from the age-graph runner because it uses only
one cold line and does not need controls or 20 curves.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "dma_agegraph_user"))
import run_agegraph as ag  # noqa: E402

PROBE = os.path.join(HERE, "probe_repeat.py")
PAGEMAP_ONE = os.path.join(ROOT, "dma_agegraph_user", "pagemap_verify_one.py")
EV = ag.EV
HOT_INDEX = 0          # holder mode hot reads B0 = evset[0]
COLD_INDEX = 20        # first fresh line; not touched by holder hot mode


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def read_offsets():
    return [int(x, 16) for x in open(EV, "r", encoding="utf-8").read().split()]


def verify_one(run_dir, tag, holder, offset, label):
    outdir = os.path.join(run_dir, "pagemap", tag, label)
    if os.path.exists(outdir):
        import shutil
        shutil.rmtree(outdir)
    va = holder["va"] + offset
    pa = ag.BASE + offset
    p = subprocess.run(["sudo", "-n", "python3", PAGEMAP_ONE,
                        str(holder["pid"]), hex(va), hex(pa), outdir, label],
                       capture_output=True, text=True, timeout=60)
    summary = ""
    sp = os.path.join(outdir, "summary.txt")
    if os.path.exists(sp):
        summary = open(sp, "r", encoding="utf-8").read()
    if p.returncode != 0 or "RESULT PASS" not in summary:
        raise RuntimeError("pagemap gate failed for %s/%s: %s" %
                           (tag, label, (p.stdout + p.stderr)[-1000:]))
    return {"dir": outdir, "pa": "0x%x" % pa, "offset": "0x%x" % offset}


def parse_probe_output(text):
    meta = {}
    rows = []
    for line in text.splitlines():
        if line.startswith("# META "):
            key, _, val = line[len("# META "):].partition("=")
            meta[key] = val
            continue
        if line.startswith("#") or not line:
            continue
        if line.startswith("seq,"):
            continue
        f = line.split(",")
        if len(f) != 4:
            continue
        try:
            rows.append({"seq": int(f[0]), "label": f[1], "pa": f[2],
                         "rtt": int(f[3])})
        except ValueError:
            continue
    return meta, rows


def run_trial(run_dir, board, remote_root, trial, cold_index, hot_reads,
              cold_reads, probe_timeout, post_done_delay_ms):
    tag = "trial_%03d" % trial
    remote_dir = "%s/%s" % (remote_root, tag)
    trigger = remote_dir + "/measure.trigger"
    ready = remote_dir + "/ready"
    board.rm_rf(remote_dir)
    board.mkdir(remote_dir)

    offsets = read_offsets()
    hot_off = offsets[HOT_INDEX]
    cold_off = offsets[cold_index]
    hot_pa = ag.BASE + hot_off
    cold_pa = ag.BASE + cold_off

    remote_probe = remote_root + "/probe_repeat.py"
    probe_cmd = (
        "python3 %s --hot-pa 0x%x --cold-pa 0x%x --hot-reads %d "
        "--cold-reads %d --trigger %s --ready %s --timeout %.1f" %
        (remote_probe, hot_pa, cold_pa, hot_reads, cold_reads,
         shlex.quote(trigger), shlex.quote(ready), probe_timeout))
    chan = board.client.get_transport().open_session()
    chan.settimeout(5)
    probe_pid = None
    probe_finished = False
    holder = None
    try:
        chan.exec_command(probe_cmd)
        if not board.wait_remote_file(ready, 20, chan, "probe ready"):
            _o, err, rc = ag.read_channel(chan, 1)
            raise RuntimeError("probe did not become ready (rc=%s): %s" %
                               (rc, err[-800:]))
        ready_text = board.read_text(ready)
        m = re.search(r"pid=(\d+)", ready_text)
        probe_pid = int(m.group(1)) if m else None

        holder = ag.launch_holder("hot", 0, run_dir, tag)
        gate_h = verify_one(run_dir, tag, holder, hot_off, "H")
        gate_c = verify_one(run_dir, tag, holder, cold_off, "C")

        t_go = time.time()
        with open(holder["go"], "w") as f:
            f.write("GO\n")
        if not ag.wait_file(holder["done"], 30):
            raise RuntimeError("holder DONE timeout for %s" % tag)
        done = ag.read_kv_when(holder["done"],
                               ["DONE_TS_EPOCH ", "TARGET_ACCESS_STOPPED 1"],
                               timeout=5)
        if done is None:
            raise RuntimeError("holder DONE incomplete for %s" % tag)
        t_done = time.time()
        if post_done_delay_ms > 0:
            time.sleep(post_done_delay_ms / 1000.0)
        board.touch(trigger)
        t_trigger = time.time()
        out, err, rc = ag.read_channel(chan, 30)
        if rc is not None:
            probe_finished = True
        if rc != 0:
            raise RuntimeError("board probe rc=%s: %s" % (rc, err[-1000:]))
        meta, rows = parse_probe_output(out)
        hr = [r["rtt"] for r in rows if r["label"] == "H"]
        cr = [r["rtt"] for r in rows if r["label"] == "C"]
        if len(hr) != hot_reads:
            raise RuntimeError("expected %d H reads, got %d" % (hot_reads, len(hr)))
        if len(cr) != cold_reads:
            raise RuntimeError("expected %d C reads, got %d" % (cold_reads, len(cr)))
        if [r["seq"] for r in rows] != list(range(hot_reads + cold_reads)):
            raise RuntimeError("probe sequence mismatch")
        rec = {
            "trial": trial, "tag": tag,
            "hot_index": HOT_INDEX, "cold_index": cold_index,
            "hot_offset": "0x%x" % hot_off, "cold_offset": "0x%x" % cold_off,
            "hot_pa": "0x%x" % hot_pa, "cold_pa": "0x%x" % cold_pa,
            "hot_rtts": hr, "cold_rtts": cr,
            "probe_meta": meta,
            "timing": {
                "go_epoch": t_go, "done_epoch": t_done,
                "trigger_epoch": t_trigger,
                "done_to_trigger_ms": (t_trigger - t_done) * 1000.0,
                "post_done_delay_ms": post_done_delay_ms,
            },
            "pagemap": {"H": gate_h, "C": gate_c},
            "holder": {"pid": holder["pid"], "va": hex(holder["va"]),
                       "base": hex(holder["base"])},
        }
        return rec
    finally:
        if not probe_finished:
            ag.kill_remote_pid(board, probe_pid)
            ag.kill_remote_pattern(board, remote_dir)
        try:
            chan.close()
        except Exception:
            pass
        if holder is not None:
            ag.stop_holder(holder)
        board.rm_rf(remote_dir)


def dry_run(run_dir):
    checks = []
    ok = True

    def check(name, cond, detail=""):
        nonlocal ok
        checks.append({"check": name, "pass": bool(cond), "detail": str(detail)})
        ok = ok and bool(cond)

    for name, path in (("holder", ag.HOLDER), ("wrapper", ag.WRAPPER),
                       ("seq", ag.SEQ), ("evset", EV), ("probe", PROBE),
                       ("pagemap_one", PAGEMAP_ONE)):
        check(name + "_exists", os.path.exists(path), path)
    offs = read_offsets()
    check("evset_256", len(offs) == 256, len(offs))
    check("hot_index_zero", HOT_INDEX == 0, HOT_INDEX)
    check("cold_index_valid", 0 <= COLD_INDEX < len(offs), COLD_INDEX)
    check("cold_differs_from_hot", COLD_INDEX != HOT_INDEX, COLD_INDEX)
    check("base_1g", (ag.BASE & ((1 << 30) - 1)) == 0, hex(ag.BASE))
    doc = {"kind": "pcie_probe_semantics dry-run", "ts": ag.iso(),
           "all_pass": ok, "checks": checks, "board_contacted": False,
           "dma_reads": 0, "run_dir": run_dir}
    print(json.dumps(doc, indent=2))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=None,
                    help="run directory (default: out_YYYYmmdd_HHMMSS)")
    ap.add_argument("--trials", type=int, default=30)
    ap.add_argument("--cold-reads", type=int, default=10)
    ap.add_argument("--hot-reads", type=int, default=2)
    ap.add_argument("--cold-index", type=int, default=COLD_INDEX,
                    help="evset index for C; must not be touched by holder")
    ap.add_argument("--post-done-delay-ms", type=float, default=0.0)
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--board", default=ag.BOARD)
    ap.add_argument("--user", default=ag.USER)
    ap.add_argument("--key", default=ag.KEY)
    ap.add_argument("--mode", choices=("run", "dry-run"), default="run")
    args = ap.parse_args(argv)

    if args.trials < 1:
        ap.error("--trials must be >= 1")
    if args.cold_reads < 1:
        ap.error("--cold-reads must be >= 1")
    if args.hot_reads < 1:
        ap.error("--hot-reads must be >= 1")
    if args.cold_index == HOT_INDEX:
        ap.error("--cold-index must differ from hot index 0")
    if not (0 <= args.cold_index < 256):
        ap.error("--cold-index must be 0..255")
    if args.post_done_delay_ms < 0:
        ap.error("--post-done-delay-ms must be >= 0")

    if args.out is None:
        args.out = os.path.join(
            HERE, "out_%s_%s" % (time.strftime("%Y%m%d_%H%M%S"),
                                 uuid.uuid4().hex[:6]))
    run_dir = os.path.abspath(args.out)
    args.out = run_dir

    if args.mode == "dry-run":
        return dry_run(run_dir)
    if os.path.exists(run_dir) and os.listdir(run_dir):
        sys.exit("STOP: run directory is not empty: %s" % run_dir)
    os.makedirs(run_dir, exist_ok=True)

    cfg = {
        "ts": ag.iso(), "run_dir": run_dir,
        "trials": args.trials, "cold_reads": args.cold_reads,
        "hot_reads": args.hot_reads, "cold_index": args.cold_index,
        "post_done_delay_ms": args.post_done_delay_ms,
        "base": hex(ag.BASE), "hot_pa": "0x%x" % (ag.BASE + read_offsets()[HOT_INDEX]),
        "cold_pa": "0x%x" % (ag.BASE + read_offsets()[args.cold_index]),
        "sha256": {"probe": sha256_file(PROBE),
                   "pagemap_one": sha256_file(PAGEMAP_ONE),
                   "evset": sha256_file(EV),
                   "holder": sha256_file(ag.HOLDER)},
    }
    write_json(os.path.join(run_dir, "run_config.json"), cfg)

    board = ag.Board(args.board, args.user, args.key)
    run_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:8]
    remote_root = "%s/repeat_%s" % (ag.REMOTE_ROOT, run_id)
    try:
        board.mkdir(remote_root)
        board.upload(PROBE, remote_root + "/probe_repeat.py")
        want = sha256_file(PROBE)
        got = board.sha256_remote(remote_root + "/probe_repeat.py")
        if want != got:
            raise RuntimeError("probe upload hash mismatch")
        host_pre = ag.local_faults()
        board_pre = board.dmesg_faults()
        csv_path = os.path.join(run_dir, "repeat.csv")
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["trial", "seq", "label", "pa", "rtt"])
        for trial in range(1, args.trials + 1):
            rec = run_trial(run_dir, board, remote_root, trial,
                            args.cold_index, args.hot_reads,
                            args.cold_reads, args.timeout,
                            args.post_done_delay_ms)
            write_json(os.path.join(run_dir, "trials",
                                    "trial_%03d.json" % trial), rec)
            with open(csv_path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                for i, rtt in enumerate(rec["hot_rtts"]):
                    w.writerow([trial, i, "H", rec["hot_pa"], rtt])
                for i, rtt in enumerate(rec["cold_rtts"]):
                    w.writerow([trial, args.hot_reads + i, "C",
                                rec["cold_pa"], rtt])
            cur_h = ag.local_faults()
            cur_b = board.dmesg_faults()
            nh = ag.new_lines(host_pre, cur_h)
            nb = ag.new_lines(board_pre, cur_b)
            host_pre, board_pre = cur_h, cur_b
            if nh or nb:
                write_json(os.path.join(run_dir, "AER_FAIL_trial_%03d.json" % trial),
                           {"trial": trial, "host": nh, "board": nb})
                raise RuntimeError("new AER/fault lines after trial %d" % trial)
            print("trial %03d H=%s C=%s" %
                  (trial, rec["hot_rtts"], rec["cold_rtts"]), flush=True)
    finally:
        try:
            board.rm_rf(remote_root)
        finally:
            board.close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print("STOP: %s" % e, file=sys.stderr)
        sys.exit(2)
