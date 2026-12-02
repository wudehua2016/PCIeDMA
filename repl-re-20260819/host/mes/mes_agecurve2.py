#!/usr/bin/env python3.8
"""插入年龄曲线 v2（CPU 计时：<170 驻留 / >250 驱逐）
flush+访问 T → N 行单遍插入 → 计时 T
"""
import os, time

MES_DIR = '/tmp/mes'
lines = open(f'{MES_DIR}/gb_page.txt').read().strip().splitlines()
gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))
CSV = [0x180, 0x260180, 0x4c0180, 0x6a0180, 0x840180, 0x880180, 0xae0180,
       0xc40180, 0xcc0180, 0xe20180, 0x1100180, 0x1360180, 0x13a0180,
       0x15c0180, 0x17a0180, 0x1980180, 0x1be0180, 0x1d40180, 0x1f20180]
T = 0x21a0180
FLOOD_POOL = sorted(set(CSV) | {0x2160180})
TID = [int(time.time() * 1000) * 1000]


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def flood1_cycles(n):
    TID[0] += 1
    wa(f'{MES_DIR}/subset.txt', ''.join(f'{gb_v + o:x},{gb_p + o:x}\n' for o in FLOOD_POOL[:n]))
    wa(f'{MES_DIR}/target.txt', f'{gb_v + T:x} {TID[0]}\n')
    wa(f'{MES_DIR}/mode', 'flood1\n')
    for _ in range(400):
        time.sleep(0.01)
        try:
            st = open(f'{MES_DIR}/cpu_result').read().strip()
            if f'test_id={TID[0]}' in st:
                return int(st.split()[0].split('=')[1])
        except Exception:
            pass
    return None


def main():
    print("=== 插入年龄曲线 v2（CPU 计时）===")
    curve = []
    for n in range(0, 23):
        vals = [flood1_cycles(n) for _ in range(3)]
        ev = sum(1 for c in vals if c is not None and c > 250)
        curve.append((n, vals))
        print(f"  N={n:2d}: cycles={vals} → 驱逐 {ev}/3", flush=True)
    print("\n曲线: N → 驱逐率")
    for n, vals in curve:
        ev = sum(1 for c in vals if c is not None and c > 250)
        bar = '#' * ev
        print(f"  N={n:2d}: {bar}")


if __name__ == '__main__':
    main()
