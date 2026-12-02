#!/usr/bin/env python3.8
"""MES 最终验证 v3 —— 校准后的判别器
驻留: <170 (L1/L2 hit)  驱逐: >250 (DRAM ≈348)
"""
import os, time, subprocess

MES_DIR = '/tmp/mes'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'
PBASE = 0x400000000
MES20 = [0x180, 0x260180, 0x4c0180, 0x6a0180, 0x840180, 0x880180, 0xae0180,
         0xc40180, 0xcc0180, 0xe20180, 0x1100180, 0x1360180, 0x13a0180,
         0x15c0180, 0x17a0180, 0x1980180, 0x1be0180, 0x1d40180, 0x1f20180,
         0x2160180]
T = 0x21a0180        # slice 0 目标
T3 = 0x100180        # slice 3 负对照
SCAN_ID = [int(time.time() * 1000) * 1000]
VBASE = int(open(f'{MES_DIR}/gb_page.txt').readline().split(',')[0], 16)


def wa(path, data):
    open(path + '.tmp', 'w').write(data)
    os.replace(path + '.tmp', path)


def scan_test(target_off, flood_offs):
    SCAN_ID[0] += 1
    wa(f'{MES_DIR}/scan_list.txt', f'{VBASE + target_off:x},{PBASE + target_off:x}\n')
    wa(f'{MES_DIR}/subset.txt', ''.join(f'{VBASE + o:x},{PBASE + o:x}\n' for o in flood_offs))
    wa(f'{MES_DIR}/target.txt', f'{SCAN_ID[0]}\n')
    wa(f'{MES_DIR}/mode', 'scan\n')
    for _ in range(400):
        time.sleep(0.01)
        try:
            for ln in open(f'{MES_DIR}/scan_result'):
                v, pa, c = ln.strip().split(',')
                if int(pa, 16) == PBASE + target_off:
                    return int(c)
        except Exception:
            pass
    return None


def classify(c):
    return '驱逐' if c > 250 else ('驻留' if c < 170 else '模糊')


def main():
    print("=== 最终验证（判别器: <170 驻留 / >250 驱逐）===")
    tests = [
        (f"MES20({len(MES20)}行) → T(slice0)", T, MES20, 7),
        (f"MES19({len(MES20)-1}行) → T(slice0)", T, MES20[:-1], 7),
        (f"MES20 → T3(slice3 负对照)", T3, MES20, 5),
    ]
    for name, tgt, flood, n in tests:
        r = [scan_test(tgt, flood) for _ in range(n)]
        ev = sum(1 for c in r if c and c > 250)
        rs = sum(1 for c in r if c and c < 170)
        print(f"{name}: {r}")
        print(f"  → 驱逐 {ev}/{n}, 驻留 {rs}/{n}")

    # 最小性：贪心，正确判别器
    print("\n=== 最小性（贪心，5 票制）===")
    E = MES20[:]
    removed = []
    changed = True
    while changed and len(E) > 1:
        changed = False
        for i in range(len(E)):
            rest = E[:i] + E[i + 1:]
            votes = sum(1 for _ in range(5)
                        if (c := scan_test(T, rest)) is not None and c > 250)
            if votes >= 4:  # 删掉仍驱逐 → 可删
                removed.append(E[i])
                E = rest
                changed = True
                break
    print(f"可删行数: {len(removed)} / 20")
    print(f"最终最小集: {len(E)} 行 {[hex(o) for o in E]}")


if __name__ == '__main__':
    main()
