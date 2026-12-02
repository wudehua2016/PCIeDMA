#!/usr/bin/env python3
"""283 轮 2MB 块扫描结果分析（论文图 8 口径：majority vote 命中块统计）
用法: analyze_blocks.py <rounds_dir> [threshold=100]
输出: 命中率排序 + 内核段标注 + 论文口径统计
"""
import csv, glob, collections, sys, subprocess

OUTDIR = sys.argv[1] if len(sys.argv) > 1 else '/tmp/kernel_blocks'
THRESH = int(sys.argv[2]) if len(sys.argv) > 2 else 100

blocks = collections.defaultdict(lambda: [0, 0])
n_rounds = 0
for f in sorted(glob.glob(f'{OUTDIR}/round_*.csv')):
    n_rounds += 1
    with open(f) as fh:
        for row in csv.reader(fh):
            if len(row) == 2 and row[0][0] in '0123456789abcdef':
                a, rtt = int(row[0], 16), int(row[1], 16)
                blocks[a][0 if rtt < THRESH else 1] += 1

ratios = {a: h / (h + m) for a, (h, m) in blocks.items()}
hot = sorted(ratios.items(), key=lambda x: -x[1])

print(f"轮数={n_rounds} 块数={len(blocks)}")
print("\nTOP 20 热块:")
for a, r in hot[:20]:
    h, m = blocks[a]
    print(f"  {a:#x}  {h}/{h+m}  {r*100:.1f}%")

hotb = [a for a, r in hot if r > 0.5]
print(f"\nTotal cache hit blocks: {len(hotb)} ({len(hotb)/len(blocks)*100:.2f}%)")

# 内核段标注（当前 boot 从 /proc/iomem 取）
io = subprocess.run(['sudo', 'grep', 'Kernel code', '/proc/iomem'],
                    capture_output=True, text=True).stdout
if io:
    lo = int(io.split('-')[0], 16)
    hi = int(io.split('-')[1].split()[0], 16)
    print(f"\n内核代码段: {lo:#x}-{hi:#x}")
    for a in sorted(lo // 0x200000 * 0x200000 for _ in [0]) if False else \
             [b for b in range(lo & ~0x1FFFFF, hi | 0x1FFFFF, 0x200000)]:
        h, m = blocks.get(a, (0, 0))
        if h + m:
            print(f"  {a:#x}  {h}/{h+m}  {h/(h+m)*100:.1f}%")

# 全范围 ASCII 热图（1 字符 = 1 块）
print("\nASCII 热图 (4GB→30GB, '#'=100%, '*'>=50%, '.'<50%, ' '=0%):")
allb = sorted(blocks)
for a in allb:
    r = ratios[a]
    c = '#' if r >= 0.99 else '*' if r >= 0.5 else '.' if r > 0 else ' '
    print(c, end='')
    if (allb.index(a) + 1) % 256 == 0:
        print()
print()
