#!/usr/bin/env python3.8
"""哈希模型校准：对每个假设，取 (set=85, slice=0) 的候选组 ~500 行，
prime + FPGA 扫描，统计命中数。正确模型 → 命中 ≈ 20-40（单/双真实 set）。
"""
import os, time, subprocess, collections
import numpy as np

MES_DIR = '/tmp/mes'
SUBSET = f'{MES_DIR}/subset.txt'
STATUS = f'{MES_DIR}/status'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'

HYPOTHESES = [
    ('H1 set10 sl20', lambda l: ((l & 0x3FF), (l ^ (l >> 10) ^ (l >> 15)) % 20)),
    ('H2 set11 sl14', lambda l: ((l & 0x7FF), (l ^ (l >> 11) ^ (l >> 16)) % 14)),
    ('H3 set11 sl20', lambda l: ((l & 0x7FF), (l ^ (l >> 11) ^ (l >> 16)) % 20)),
    ('H4 set10 sl14', lambda l: ((l & 0x3FF), (l ^ (l >> 10) ^ (l >> 15)) % 14)),
    ('H5 set11 sl14b', lambda l: ((l & 0x7FF), (l ^ (l >> 11) ^ (l >> 17)) % 14)),
    ('H6 set11 sl14c', lambda l: ((l & 0x7FF), (l ^ (l >> 11) ^ (l >> 16) ^ (l >> 21)) % 14)),
    ('H7 set11 sl16', lambda l: ((l & 0x7FF), (l ^ (l >> 11) ^ (l >> 16)) % 16)),
]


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
    pages = []
    for ln in open(f'{MES_DIR}/pages.txt'):
        v, p = ln.strip().split(',')
        pages.append((int(v, 16), int(p, 16)))
    print(f"大页数: {len(pages)}")
    # 预计算每页的行号数组（物理地址>>6）
    page_lines = []
    for v, p in pages:
        base = p >> 6
        page_lines.append((v, base + np.arange(32768, dtype=np.uint64)))
    print("开始校准（每个假设 ~500 行 × prime+扫描）")
    for name, h in HYPOTHESES:
        cands = []
        for v, lines in page_lines:
            s = h(lines)
            sel = (s[0] == 85) & (s[1] == 0)
            idx = np.nonzero(sel)[0]
            for i in idx[:1]:  # 每页最多取 1 条，保证组内行来自不同页
                cands.append((v + int(i) * 64, (int(lines[i])) << 6))
            if len(cands) > 500:
                break
        if len(cands) < 30:
            print(f"{name}: 候选不足 ({len(cands)})")
            continue
        write_subset(cands[:500])
        it = wait_primed(read_iter())
        rtts = scan([p for _, p in cands[:500]])
        hits97 = sum(1 for _, p in cands if rtts.get(p, 999) <= 97)
        hits99 = sum(1 for _, p in cands if rtts.get(p, 999) < 100)
        print(f"{name}: n={len(cands[:500])} hits(<=97)={hits97} hits(<100)={hits99}")
        time.sleep(0.5)


if __name__ == '__main__':
    main()
