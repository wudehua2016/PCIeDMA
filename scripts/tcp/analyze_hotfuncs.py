#!/usr/bin/env python3
"""64B 细扫数据 → 函数级热区排名（Case II 指纹）
用法: analyze_hotfuncs.py <sweeps_dir> [threshold=100]
"""
import glob, collections, bisect, subprocess, sys

OUTDIR = sys.argv[1] if len(sys.argv) > 1 else '/tmp/kernel_sweeps'
THRESH = int(sys.argv[2]) if len(sys.argv) > 2 else 100

kall = subprocess.run(['sudo', 'cat', '/proc/kallsyms'], capture_output=True, text=True).stdout
# 注: 物理基址随 KASLR 变化，用 /proc/iomem 计算
io = subprocess.run(['sudo', 'grep', 'Kernel code', '/proc/iomem'],
                    capture_output=True, text=True).stdout
phys_base = int(io.split('-')[0], 16)
virt_base = 0xffffffffb2200000  # 从 kallsyms _text 读取
for line in kall.splitlines():
    p = line.split()
    if len(p) >= 3 and p[2] == '_text':
        virt_base = int(p[0], 16)
        break
offset = phys_base - virt_base

syms = []
for line in kall.splitlines():
    p = line.split()
    if len(p) >= 3:
        v = int(p[0], 16)
        if 0xffffffffb0000000 < v < 0xffffffffc0000000:
            syms.append((v, p[2]))
syms.sort()
vs = [s[0] for s in syms]

line_hits = collections.Counter()
n_sweeps = 0
for f in sorted(glob.glob(f'{OUTDIR}/sweep_*.csv')):
    n_sweeps += 1
    with open(f) as fh:
        for row in fh:
            row = row.strip().split(',')
            if len(row) == 2 and row[0][0] in '0123456789abcdef':
                if int(row[1], 16) < THRESH:
                    line_hits[int(row[0], 16)] += 1

func_hot, func_lines = collections.Counter(), collections.Counter()
for addr, h in line_hits.items():
    i = bisect.bisect_right(vs, addr - offset) - 1
    s = syms[i][1] if i >= 0 else '?'
    func_lines[s] += 1
    if h == n_sweeps:
        func_hot[s] += 1

rank = sorted(func_hot.items(), key=lambda x: -x[1])
print(f"{'函数':45s} {'全命中行':>7s} {'扫描行':>7s} {'占比':>6s}")
for s, h4 in rank[:40]:
    tot = func_lines[s]
    print(f"{s:45s} {h4:7d} {tot:7d} {h4/tot*100:5.1f}%")
