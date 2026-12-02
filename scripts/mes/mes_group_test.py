#!/usr/bin/env python3.8
"""分组测试构建 MES（不依赖哈希模型）
算法：访问 T 后淹没候选组（flush+1000×访问），T 被驱逐 ⇒ 组内含 T 的真实同 set 行。
1. 基线：空组→T 存活；全池→T 被驱逐
2. 二分递归缩小到最小驱逐组
3. leave-one-out 精减到 ~20
4. 验证：MES 驱逐 T（10 次），MES-1 不驱逐（10 次）
"""
import os, sys, time, random, subprocess

MES_DIR = '/tmp/mes'
SUBSET = f'{MES_DIR}/subset.txt'
TARGET = f'{MES_DIR}/target.txt'
MODE = f'{MES_DIR}/mode'
STATUS = f'{MES_DIR}/status'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'


def write_atomic(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        f.write(data)
    os.replace(tmp, path)


def read_iter():
    try:
        return int(open(STATUS).read().split()[0].split('=')[1])
    except Exception:
        return 0


def run_test(target, subset):
    """test 模式：访问 T + 淹没 subset。返回 T 的 rtt"""
    write_atomic(MODE, 'test\n')
    write_atomic(TARGET, f"{target[0]:x}\n")
    write_atomic(SUBSET, ''.join(f"{v:x},{p:x}\n" for v, p in subset))
    prev = read_iter()
    for _ in range(300):  # 等 C 完成本轮（iter 前进 ≥2 保证读到新文件）
        time.sleep(0.02)
        if read_iter() >= prev + 2:
            break
    r = subprocess.run(['python3', CLIENT, 'probe', f'0x{target[1]:x}', '--port', PORT],
                       capture_output=True, text=True, timeout=30)
    for ln in r.stdout.splitlines():
        if ln.startswith('PROBE '):
            return int(ln.split('rtt=')[1].split()[0])
    return None


def evicts(target, subset, trials=3):
    """subset 是否驱逐 target（多数投票）"""
    votes = 0
    for _ in range(trials):
        rtt = run_test(target, subset)
        if rtt is not None and rtt >= 100:
            votes += 1
    return votes >= (trials + 1) // 2


def probe_resident(target, trials=3):
    """T 自己能否驻留（访问 T 后立即探测，应 hit）"""
    write_atomic(MODE, 'test\n')
    write_atomic(TARGET, f"{target[0]:x}\n")
    write_atomic(SUBSET, '')  # 空子集
    prev = read_iter()
    for _ in range(300):
        time.sleep(0.02)
        if read_iter() >= prev + 2:
            break
    hits = 0
    for _ in range(trials):
        rtt = run_test(target, [])
        if rtt is not None and rtt < 100:
            hits += 1
    return hits >= (trials + 1) // 2


def main():
    cands = []
    for ln in open(f'{MES_DIR}/candidates.txt'):
        v, p = ln.strip().split(',')
        cands.append((int(v, 16), int(p, 16)))
    print(f"候选池: {len(cands)}")
    random.seed(7)
    T = random.choice(cands)
    pool = [c for c in cands if c != T]
    print(f"目标 T: v={T[0]:#x} p={T[1]:#x}")

    # 基线
    ok = probe_resident(T)
    print(f"基线1: 访问T后探测 → {'HIT(驻留)✓' if ok else 'MISS(异常!)'}")
    if not ok:
        print("T 无法稳定驻留（机器太吵），换一个目标")
        return
    rtt_full = run_test(T, pool)
    print(f"基线2: 淹没全池后 → rtt={rtt_full} {'MISS(被驱逐)✓' if rtt_full and rtt_full >= 100 else 'HIT(异常!)'}")

    # 二分分组测试
    def shrink(group, depth=0):
        if len(group) <= 25 or depth > 14:
            return group
        mid = len(group) // 2
        left, right = group[:mid], group[mid:]
        ev_l = evicts(T, left)
        ev_r = evicts(T, right)
        res = []
        if ev_l:
            res += shrink(left, depth + 1)
        if ev_r:
            res += shrink(right, depth + 1)
        if not ev_l and not ev_r:
            # 都不驱逐（太小或噪声）→ 合并再试
            res = shrink(group, depth + 1) if depth < 3 else group
        return res

    grp = shrink(pool)
    print(f"分组测试后: {len(grp)} 行")

    # leave-one-out 精减
    changed = True
    while changed and len(grp) > 20:
        changed = False
        for i in range(len(grp)):
            if len(grp) <= 20:
                break
            candidate_rm = grp[i]
            test_group = [g for j, g in enumerate(grp) if j != i]
            if evicts(T, test_group):
                grp = test_group
                changed = True
                print(f"  精减: 删 {candidate_rm[1]:#x} → {len(grp)} 行")
                break
    print(f"精减后: {len(grp)} 行 (MES 候选)")

    # 验证
    with open(f'{MES_DIR}/mes_group.txt', 'w') as f:
        for v, p in grp:
            f.write(f"{v:x},{p:x}\n")
    miss10 = sum(1 for _ in range(10) if evicts(T, grp, trials=1))
    print(f"验证A: MES({len(grp)}) 驱逐 T: {miss10}/10")
    minus1 = grp[:-1] if len(grp) > 1 else grp
    hit10 = sum(1 for _ in range(10)
                if not evicts(T, minus1, trials=1))
    print(f"验证B: MES-1({len(minus1)}) 不驱逐 T: {hit10}/10")
    print(f"目标 T paddr = {T[1]:#x}")
    for v, p in grp:
        print(f"  MES成员: v={v:#x} p={p:#x}")


if __name__ == '__main__':
    main()
