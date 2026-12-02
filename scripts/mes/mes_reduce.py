#!/usr/bin/env python3.8
"""多尺度删除法构建 MES（不依赖哈希模型）
原理：E 始终保持"能驱逐 T"。反复测 E\chunk 是否仍驱逐，是则删 chunk。
chunk 随 E 缩小自适应减小（|E|//40），最后 chunk=1 做 leave-one-out 收尾。
"""
import os, time, random, subprocess

MES_DIR = '/tmp/mes'
SUBSET = f'{MES_DIR}/subset.txt'
TARGET = f'{MES_DIR}/target.txt'
MODE = f'{MES_DIR}/mode'
STATUS = f'{MES_DIR}/status'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'


def write_atomic(path, data):
    with open(path + '.tmp', 'w') as f:
        f.write(data)
    os.replace(path + '.tmp', path)


def read_iter():
    try:
        return int(open(STATUS).read().split()[0].split('=')[1])
    except Exception:
        return 0


TEST_ID = [0]


def run_test(target, subset):
    TEST_ID[0] += 1
    write_atomic(MODE, 'test\n')
    write_atomic(TARGET, f"{target[0]:x} {TEST_ID[0]}\n")
    write_atomic(SUBSET, ''.join(f"{v:x},{p:x}\n" for v, p in subset))
    prev = read_iter()
    for _ in range(300):
        time.sleep(0.02)
        if read_iter() >= prev + 2:
            break
    r = subprocess.run(['python3', CLIENT, 'probe', f'0x{target[1]:x}', '--port', PORT],
                       capture_output=True, text=True, timeout=30)
    for ln in r.stdout.splitlines():
        if ln.startswith('PROBE '):
            return int(ln.split('rtt=')[1].split()[0])
    return None


def evicts(target, subset, trials=2):
    votes = sum(1 for _ in range(trials)
                if (rtt := run_test(target, subset)) is not None and rtt >= 100)
    return votes * 2 >= trials


def main():
    cands = []
    for ln in open(f'{MES_DIR}/candidates.txt'):
        v, p = ln.strip().split(',')
        cands.append((int(v, 16), int(p, 16)))
    random.seed(7)
    T = random.choice(cands)
    E = [c for c in cands if c != T]
    print(f"目标 T: p={T[1]:#x}  初始池: {len(E)}")

    # 基线
    rtt0 = run_test(T, [])
    print(f"基线: 空淹没后 T rtt={rtt0} ({'HIT✓' if rtt0 and rtt0 < 100 else '异常'})")
    rtt1 = run_test(T, E)
    print(f"基线: 全池淹没后 T rtt={rtt1} ({'MISS✓' if rtt1 and rtt1 >= 100 else '异常'})")

    # 多尺度删除（只到 200，剩下交给 leave-one-out）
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
            if evicts(T, rest):
                E = rest
                removed += len(ch)
            else:
                i += chunk
        print(f"sweep {sweep}: E={len(E)} (删除 {removed})", flush=True)

    # leave-one-out 收尾
    changed = True
    while changed and len(E) > 20:
        changed = False
        for i in range(len(E)):
            if len(E) <= 20:
                break
            rest = E[:i] + E[i + 1:]
            if evicts(T, rest, trials=3):
                E = rest
                changed = True
                break
    print(f"最终 MES: {len(E)} 行")

    with open(f'{MES_DIR}/mes_final.txt', 'w') as f:
        for v, p in E:
            f.write(f"{v:x},{p:x}\n")

    # 验证
    print("=== 验证 ===")
    missA = sum(1 for _ in range(10) if evicts(T, E, trials=1))
    print(f"A: MES({len(E)}) 驱逐 T: {missA}/10")
    if len(E) > 1:
        minus1 = E[:-1]
        hitB = sum(1 for _ in range(10) if not evicts(T, minus1, trials=1))
        print(f"B: MES-1({len(minus1)}) 不驱逐 T: {hitB}/10")
    print(f"目标 T: v={T[0]:#x} p={T[1]:#x}")
    for v, p in E:
        print(f"  MES: v={v:#x} p={p:#x}")


if __name__ == '__main__':
    main()
