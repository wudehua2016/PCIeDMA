#!/usr/bin/env python3.8
"""实证推导真实 set 索引函数：按不同位模式分组（各 500 行），淹没后测 T 的 flush+reload。
能驱逐 T 的模式 = 与 T 同 set 的位模式。500 行足够小，避免 L3 颠簸假信号。
"""
import os, time, random, sys
import numpy as np

MES_DIR = '/tmp/mes'
SUBSET = f'{MES_DIR}/subset.txt'
TARGET = f'{MES_DIR}/target.txt'
MODE = f'{MES_DIR}/mode'
RESULT = f'{MES_DIR}/cpu_result'

TEST_ID = [0]


def write_atomic(path, data):
    with open(path + '.tmp', 'w') as f:
        f.write(data)
    os.replace(path + '.tmp', path)


def cpu_test(target, subset):
    TEST_ID[0] += 1
    tid = TEST_ID[0]
    write_atomic(MODE, 'cputest\n')
    write_atomic(TARGET, f"{target[0]:x} {tid}\n")
    write_atomic(SUBSET, ''.join(f"{v:x},{p:x}\n" for v, p in subset))
    for _ in range(400):
        time.sleep(0.005)
        try:
            st = open(RESULT).read().strip()
            if f'test_id={tid}' in st:
                return int(st.split()[0].split('=')[1])
        except Exception:
            pass
    return None


def main():
    pages = []
    for ln in open(f'{MES_DIR}/pages.txt'):
        v, p = ln.strip().split(',')
        pages.append((int(v, 16), int(p, 16)))
    # 全行表：(vaddr, paddr) 每页 32768 行
    T = None
    all_lines = []
    for v, p in pages:
        base_l = p >> 6
        ls = base_l + np.arange(32768, dtype=np.uint64)
        for i in range(0, 32768, 64):  # 稀疏取 1/64 行（512 行/页），够分组用
            va = v + i * 64
            pa = int(ls[i]) << 6
            all_lines.append((va, pa))
            if T is None:
                T = (va, pa)
    print(f"行表: {len(all_lines)} 行（每页 512 行）")
    print(f"目标 T: v={T[0]:#x} p={T[1]:#x}")

    def group(mask, pattern):
        """行 line==pa>>6 满足 (line & mask)==pattern 且 paddr>=4GB"""
        out = []
        for va, pa in all_lines:
            if pa >= 0x100000000 and ((pa >> 6) & mask) == pattern:
                out.append((va, pa))
        return out

    t_line = T[1] >> 6
    hyp = [
        ('G1 bits6-16==T', 0x7FF, t_line & 0x7FF),
        ('G2 bits6-17==T', 0x3FFF, t_line & 0x3FFF),
        ('G3 bits6-18==T', 0x1FFFF, t_line & 0x1FFFF),
        ('G4 bits6-15==T(旧模型)', 0x3FF, t_line & 0x3FF),
        ('G5 bits12-17==T', 0x3F << 6, t_line & (0x3F << 6)),
        ('G6 bits6-16+bit20', 0x7FF | (1 << 14), t_line & (0x7FF | (1 << 14))),
    ]
    random.seed(1)
    print("=== 分组驱逐测试（各 500 行，3 次投票）===")
    for name, mask, pat in hyp:
        g = group(mask, pat)
        if len(g) < 30:
            print(f"{name}: 行数不足 ({len(g)})")
            continue
        sample = random.sample(g, min(500, len(g)))
        r = [cpu_test(T, sample) for _ in range(3)]
        ev = sum(1 for x in r if x is not None and x > 864)
        print(f"{name}: 共{len(g)}行 测{r} → 驱逐 {ev}/3")


if __name__ == '__main__':
    main()
