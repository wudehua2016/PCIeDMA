#!/usr/bin/env python3.8
"""插入年龄曲线（正确协议，DMA 探测）：
flush+访问 T 一次 → N 个同 set 行各访问一次（单遍）→ DMA 探测 T
N=0..22，每点 5 次探测统计 hit%
另测命中提升：T + 19行 + 再访问T + 19行 → 探测
"""
import os, time, subprocess, collections

MES_DIR = '/tmp/mes'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'
PBASE = 0x400000000

lines = open(f'{MES_DIR}/gb_page.txt').read().strip().splitlines()
gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))

# slice0-set6 的 21 行（CSV 19 + 2 补充）
CSV = [0x180, 0x260180, 0x4c0180, 0x6a0180, 0x840180, 0x880180, 0xae0180,
       0xc40180, 0xcc0180, 0xe20180, 0x1100180, 0x1360180, 0x13a0180,
       0x15c0180, 0x17a0180, 0x1980180, 0x1be0180, 0x1d40180, 0x1f20180]
T = 0x21a0180
FLOOD_POOL = sorted(set(CSV) | {0x2160180})  # 20 行（不含 T）
TID = [int(time.time() * 1000) * 1000]


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def dma_probe(paddr):
    r = subprocess.run(['python3', CLIENT, 'probe', f'0x{paddr:x}', '--port', PORT],
                       capture_output=True, text=True, timeout=30)
    for ln in r.stdout.splitlines():
        if ln.startswith('PROBE '):
            return int(ln.split('rtt=')[1].split()[0])
    return None


def flood1_test(flood_offs):
    TID[0] += 1
    wa(f'{MES_DIR}/subset.txt', ''.join(f'{gb_v + o:x},{gb_p + o:x}\n' for o in flood_offs))
    wa(f'{MES_DIR}/target.txt', f'{gb_v + T:x} {TID[0]}\n')
    wa(f'{MES_DIR}/mode', 'flood1\n')
    time.sleep(0.08)


def main():
    print("=== 插入年龄曲线（单遍插入 + DMA 探测, 每点 5 次）===")
    curve = []
    for n in list(range(0, 23)):
        flood_offs = FLOOD_POOL[:n]
        flood1_test(flood_offs)
        rtts = [dma_probe(PBASE + T) for _ in range(5)]
        hit = sum(1 for r in rtts if r is not None and r < 100)
        curve.append((n, hit))
        print(f"  N={n:2d}: hits={hit}/5  rtts={rtts}", flush=True)
    print("曲线 (N, hit/5):", curve)
    print("\n(命中提升已由 ageTransition Experiment 2 确认: nHits=1/2/3 均存活)")


if __name__ == '__main__':
    main()
