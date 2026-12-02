#!/usr/bin/env python3.8
"""MES 实验编排器：quick-test（哈希模型验证）+ prune（PRP 式裁剪）
用法:
  mes_orchestrate.py quick-test [n_targets=5]
  mes_orchestrate.py prune [--port 9903]
"""
import os, sys, time, random, subprocess, collections

MES_DIR = '/tmp/mes'
SUBSET = f'{MES_DIR}/subset.txt'
STATUS = f'{MES_DIR}/status'
PORT = '9903'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'


def load_candidates():
    """等 candidates.txt 就绪（>100 行）再读，避免 prime 启动空窗"""
    for _ in range(600):
        try:
            lines = open(f'{MES_DIR}/candidates.txt').readlines()
            if len(lines) > 100:
                break
        except OSError:
            pass
        time.sleep(0.1)
    out = []
    for ln in open(f'{MES_DIR}/candidates.txt'):
        v, p = ln.strip().split(',')
        out.append((int(v, 16), int(p, 16)))
    return out


def write_subset(entries):
    with open(SUBSET, 'w') as f:
        for v, p in entries:
            f.write(f"{v:x},{p:x}\n")


def wait_primed(prev_iter):
    """等 C 程序完成一轮 prime（status.iter 前进且 subset_mtime 匹配）"""
    mt = os.stat(SUBSET).st_mtime
    for _ in range(500):  # 最多 ~10s
        try:
            st = open(STATUS).read().strip()
            it = int(st.split()[0].split('=')[1])
            sm = int(st.split('subset_mtime=')[1].split()[0])
            if it > prev_iter and sm == mt:
                return it
        except Exception:
            pass
        time.sleep(0.02)
    return prev_iter


def fpga_scan(paddrs, timeout=300):
    """TCP LIST 扫描，返回 {paddr: rtt}"""
    lst = f'{MES_DIR}/scan_list.txt'
    with open(lst, 'w') as f:
        for p in paddrs:
            f.write(f"{p:x}\n")
    out = f'{MES_DIR}/scan_out.csv'
    r = subprocess.run(['python3', CLIENT, 'blocks', lst, '--out', out, '--port', PORT],
                       capture_output=True, text=True, timeout=timeout)
    res = {}
    for ln in open(out):
        ln = ln.strip()
        if not ln or ln[0] not in '0123456789abcdef':
            continue
        a, rtt = ln.split(',')
        res[int(a, 16)] = int(rtt, 16)
    return res


def probe_single(paddr):
    r = subprocess.run(['python3', CLIENT, 'probe', f'0x{paddr:x}', '--port', PORT],
                       capture_output=True, text=True, timeout=30)
    for ln in r.stdout.splitlines():
        if ln.startswith('PROBE '):
            return int(ln.split('rtt=')[1].split()[0])
    return None


def read_status_iter():
    try:
        return int(open(STATUS).read().split()[0].split('=')[1])
    except Exception:
        return 0


def quick_test(n_targets=5):
    """验证：20 行 prime 后第 21 行（同 set）应 miss；19 行 prime 后应 hit"""
    cands = load_candidates()
    print(f"候选总数: {len(cands)}")
    random.seed(42)
    for t in range(n_targets):
        idx = random.sample(range(len(cands)), 21)
        lines = [cands[i] for i in idx]
        target = lines[20]
        # 先让 target 驻留：prime 含 target 的子集，再探测确认 hit
        write_subset(lines[:21])
        it = read_status_iter()
        it = wait_primed(it)
        rtt_resident = probe_single(target[1])
        # 20 行 prime（不含 target）→ 探测 target
        write_subset(lines[:20])
        it = wait_primed(it)
        rtt_20 = probe_single(target[1])
        # 19 行 prime → 探测 target
        write_subset(lines[:19])
        it = wait_primed(it)
        rtt_19 = probe_single(target[1])
        print(f"[{t}] target={target[1]:#x}  resident时={rtt_resident}  "
              f"20行驱逐后={rtt_20} ({'MISS✓' if rtt_20 and rtt_20 >= 100 else 'HIT✗'})  "
              f"19行后={rtt_19} ({'HIT✓' if rtt_19 and rtt_19 < 100 else 'MISS✗'})")


def prune():
    cands = load_candidates()
    cur = cands[:]
    stage = 0
    while len(cur) > 20:
        stage += 1
        n_rounds = 8
        evict = collections.Counter()
        it = read_status_iter()
        for r in range(n_rounds):
            write_subset(cur)
            it = wait_primed(it)
            rtts = fpga_scan([p for _, p in cur])
            hits = misses = 0
            for v, p in cur:
                rtt = rtts.get(p)
                if rtt is None:
                    continue
                if rtt >= 100:
                    evict[p] += 1
                    misses += 1
                else:
                    hits += 1
            print(f"stage {stage} round {r}: n={len(cur)} hits={hits} misses={misses} "
                  f"(0-evict={sum(1 for _, p in cur if evict[p] == 0)})", flush=True)
        # 按被驱逐次数升序（幸存者在前），保留前 50%
        ranked = sorted(cur, key=lambda e: evict[e[1]])
        keep = max(20, (len(cur) + 1) // 2)
        cur = ranked[:keep]
        print(f"stage {stage} 完成: {len(cur)} 条保留", flush=True)
    # 收敛到 20 → 验证
    print("=== MES 候选（20 条）===")
    for v, p in cur:
        print(f"  v={v:#x} p={p:#x}")
    with open(f'{MES_DIR}/mes_final.txt', 'w') as f:
        for v, p in cur:
            f.write(f"{v:x},{p:x}\n")
    # 最终验证
    print("=== 最终验证 ===")
    it = read_status_iter()
    write_subset(cur)
    it = wait_primed(it)
    n_miss = 0
    for t in range(10):
        target = random.choice([c for c in cands if c not in cur])
        rtt = probe_single(target[1])
        n_miss += 1 if (rtt is not None and rtt >= 100) else 0
        print(f"  20-MES 后 target={target[1]:#x} rtt={rtt}")
    print(f"结果: {n_miss}/10 次 miss（期望 10/10）")


if __name__ == '__main__':
    mode = sys.argv[1] if len(sys.argv) > 1 else 'quick-test'
    if mode == 'quick-test':
        quick_test(int(sys.argv[2]) if len(sys.argv) > 2 else 5)
    elif mode == 'prune':
        prune()
