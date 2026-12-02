#!/usr/bin/env python3
"""从 /proc/iomem 生成 2MB 块代表地址列表（论文方法：2MB 步长跳跃扫描）
用法: build_kernel_blocklist.py <lo_hex> <hi_hex> [--offset 0x580] > blocks.txt
"""
import subprocess, sys

def main():
    lo = int(sys.argv[1], 16)
    hi = int(sys.argv[2], 16)
    off = int(sys.argv[4], 16) if len(sys.argv) > 4 and sys.argv[3] == '--offset' else 0x0
    iomem = subprocess.run(['sudo', 'cat', '/proc/iomem'], capture_output=True, text=True).stdout
    ranges = []
    for ln in iomem.splitlines():
        if 'System RAM' in ln:
            a, b = ln.split(':')[0].strip().split('-')
            ranges.append((int(a, 16), int(b, 16)))
    BLK = 0x200000  # 2MB, KASLR 粒度
    out = []
    for a, b in ranges:
        base = (a + BLK - 1) // BLK * BLK
        while base + BLK - 1 <= b:
            if lo <= base <= hi:
                out.append(base + off)
            base += BLK
    for x in out:
        print(f"{x:x}")

if __name__ == '__main__':
    main()
