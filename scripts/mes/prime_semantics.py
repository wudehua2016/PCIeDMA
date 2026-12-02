#!/usr/bin/env python3.8
"""priming 语义诊断：prime N 行后探测全部 N 行，看驻留分布模式"""
import os, time, subprocess, sys

MES_DIR = '/tmp/mes'
SUBSET = f'{MES_DIR}/subset.txt'
STATUS = f'{MES_DIR}/status'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'


def wait_primed(prev_iter):
    mt = os.stat(SUBSET).st_mtime
    for _ in range(500):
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


def read_iter():
    try:
        return int(open(STATUS).read().split()[0].split('=')[1])
    except Exception:
        return 0


def write_subset(entries):
    with open(SUBSET, 'w') as f:
        for v, p in entries:
            f.write(f"{v:x},{p:x}\n")


def scan(paddrs):
    lst = f'{MES_DIR}/scan_list.txt'
    with open(lst, 'w') as f:
        for p in paddrs:
            f.write(f"{p:x}\n")
    out = f'{MES_DIR}/scan_out.csv'
    subprocess.run(['python3', CLIENT, 'blocks', lst, '--out', out, '--port', PORT],
                   capture_output=True, text=True, timeout=120)
    res = {}
    for ln in open(out):
        ln = ln.strip()
        if ln and ln[0] in '0123456789abcdef':
            a, r = ln.split(',')
            res[int(a, 16)] = int(r, 16)
    return res


def main():
    N = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    cands = []
    for ln in open(f'{MES_DIR}/candidates.txt'):
        v, p = ln.strip().split(',')
        cands.append((int(v, 16), int(p, 16)))
    sub = cands[:N]
    write_subset(sub)
    it = wait_primed(read_iter())
    rtts = scan([p for _, p in sub])
    hits = [(i, rtts.get(p)) for i, (v, p) in enumerate(sub) if rtts.get(p, 999) < 100]
    print(f"prime {N} 行后: hits={len(hits)}/{N}")
    print("命中行索引:", [i for i, _ in hits])
    print("命中行索引范围: 前30:", [i for i, _ in hits if i < 30], " 后30:", [i for i, _ in hits if i >= N - 30])


if __name__ == '__main__':
    main()
