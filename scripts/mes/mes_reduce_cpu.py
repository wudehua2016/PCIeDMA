#!/usr/bin/env python3.8
"""CPU flush+reload 计时版分组测试 → MES（内层测试 µs 级，抗背景噪声）
最终 MES 用 FPGA DMA 验证（论文分工）。
"""
import os, time, random, subprocess, sys

MES_DIR = '/tmp/mes'
SUBSET = f'{MES_DIR}/subset.txt'
TARGET = f'{MES_DIR}/target.txt'
MODE = f'{MES_DIR}/mode'
RESULT = f'{MES_DIR}/cpu_result'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'

TEST_ID = [int(time.time() * 1000) * 1000]  # 全局唯一，防 C 侧 last_test_id 撞车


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
    for _ in range(300):
        time.sleep(0.005)
        try:
            st = open(RESULT).read().strip()
            if f'test_id={tid}' in st:
                return int(st.split()[0].split('=')[1])
        except Exception:
            pass
    return None


def dma_probe(target):
    r = subprocess.run(['python3', CLIENT, 'probe', f'0x{target[1]:x}', '--port', PORT],
                       capture_output=True, text=True, timeout=30)
    for ln in r.stdout.splitlines():
        if ln.startswith('PROBE '):
            return int(ln.split('rtt=')[1].split()[0])
    return None


def main():
    cands = []
    for ln in open(f'{MES_DIR}/candidates.txt'):
        v, p = ln.strip().split(',')
        cands.append((int(v, 16), int(p, 16)))
    random.seed(7)
    T = random.choice(cands)
    E = [c for c in cands if c != T]
    print(f"目标 T: p={T[1]:#x} 池: {len(E)}")

    # 校准：命中 vs 未命中的 CPU 周期
    hits, misses = [], []
    for i in range(10):
        hits.append(cpu_test(T, []))
    for i in range(5):
        misses.append(cpu_test(T, E))
    print(f"hit cycles: {sorted(hits)}")
    print(f"miss cycles: {sorted(misses)}")
    hit_m = sorted(hits)[len(hits) // 2]
    miss_m = sorted(misses)[len(misses) // 2]
    THRESH = (hit_m + miss_m) // 2
    print(f"阈值: hit中位数={hit_m} miss中位数={miss_m} THRESH={THRESH}")

    def evicts(subset, trials=3):
        v = sum(1 for _ in range(trials)
                if (c := cpu_test(T, subset)) is not None and c > THRESH)
        return v * 2 >= trials
    sweep = 0
    while len(E) > 200:
        sweep += 1
        chunk = max(1, len(E) // 40)
        random.shuffle(E)
        i = 0
        removed = 0
        while i < len(E):
            if len(E) <= 200:
                break
            ch = E[i:i + chunk]
            rest = E[:i] + E[i + chunk:]
            if evicts(rest):
                E = rest
                removed += len(ch)
            else:
                i += chunk
        print(f"sweep {sweep}: E={len(E)} (删除 {removed})", flush=True)

    # leave-one-out
    changed = True
    while changed and len(E) > 20:
        changed = False
        for i in range(len(E)):
            if len(E) <= 20:
                break
            rest = E[:i] + E[i + 1:]
            if evicts(rest, trials=5):
                E = rest
                changed = True
                break
    print(f"最终 MES: {len(E)} 行")
    with open(f'{MES_DIR}/mes_final.txt', 'w') as f:
        for v, p in E:
            f.write(f"{v:x},{p:x}\n")

    # === DMA 验证（论文口径）===
    print("=== DMA 验证 ===")
    # 空淹没 → T 应 hit
    write_atomic(MODE, 'test\n')
    write_atomic(TARGET, f"{T[0]:x} 999999\n")
    write_atomic(SUBSET, '')
    time.sleep(0.15)
    r_hit = [dma_probe(T) for _ in range(5)]
    # MES 淹没 → T 应 miss
    write_atomic(MODE, 'test\n')
    write_atomic(TARGET, f"{T[0]:x} 999998\n")
    write_atomic(SUBSET, ''.join(f"{v:x},{p:x}\n" for v, p in E))
    time.sleep(0.15)
    r_miss = [dma_probe(T) for _ in range(5)]
    print(f"空淹没后 T: {r_hit}")
    print(f"MES({len(E)}) 淹没后 T: {r_miss}")
    print(f"目标 T: v={T[0]:#x} p={T[1]:#x}")
    for v, p in E:
        print(f"  MES: v={v:#x} p={p:#x}")


if __name__ == '__main__':
    main()
