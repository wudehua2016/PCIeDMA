#!/usr/bin/env python3.8
"""M2 vs M3 判别序列设计 v2（DMA 版约束）：
- 唯一块数 ≤ 21（映射到现成的 21 个同槽位物理行）
- 总访问数可到 ~60（探测块重复访问 21 个行）
- 家族内一致 + 家族间分歧最大
"""
import sys, os, random, json, types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..'))
sys.modules['kernelNanoBench'] = types.ModuleType('kernelNanoBench')
sys.path.insert(0, os.path.join(REPO, 'tools', 'CPUID'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'CacheAnalyzer'))
import cacheSim

ASSOC = 20
M2 = ['QLRU_H11_M2_R2_U1', 'QLRU_H00_M2_R2_U0', 'QLRU_H21_M2_R2_U0']
M3 = ['QLRU_H11_M3_R2_U1', 'QLRU_H00_M3_R2_U0', 'QLRU_H21_M3_R2_U0']


def sim_hits(seq, policy):
    cls = cacheSim.CommonPolicies.get(policy) or cacheSim.AllDetQLRUVariants.get(policy)
    try:
        return cacheSim.getHits(seq, cls, ASSOC, '0')
    except Exception:
        return None


def rand_seq(nblocks, nprobe):
    """21 块以内的密集访问序列：块 + 探测交替，允许重复"""
    seq = []
    for _ in range(nprobe):
        seq.append(f'I{random.randrange(nblocks)}')
        if random.random() < 0.7:
            seq.append(f'I{random.randrange(nblocks)}?')
    # 保证每个块至少出现一次
    for b in range(nblocks):
        if not any(s.split('?')[0] == f'I{b}' for s in seq):
            seq.append(f'I{b}')
    random.shuffle(seq)
    return ' '.join(seq)


def main():
    random.seed(20260819)
    best = []
    for trial in range(12000):
        seq = rand_seq(random.randrange(12, 22), random.randrange(15, 30))
        m2v = [sim_hits(seq, p) for p in M2]
        m3v = [sim_hits(seq, p) for p in M3]
        if any(v is None for v in m2v + m3v):
            continue
        if max(m2v) - min(m2v) > 1 or max(m3v) - min(m3v) > 1:
            continue
        div = abs(sum(m2v) / len(m2v) - sum(m3v) / len(m3v))
        nuniq = len(set(s.split('?')[0] for s in seq.split()))
        if nuniq > 21:
            continue
        best.append((div, seq, m2v, m3v, nuniq))
    best.sort(key=lambda x: -x[0])
    print(f"=== 约束版判别序列 top10（≤21 唯一块）===")
    for rank, (div, seq, m2v, m3v, nuniq) in enumerate(best[:10]):
        print(f"\n[rank{rank+1}] 分歧度={div:.1f} 唯一块={nuniq}")
        print(f"  M2 家族: {m2v}  M3 家族: {m3v}")
        print(f"  seq: {seq}")
    with open(os.path.join(HERE, 'discriminative_m2m3_dma.json'), 'w') as f:
        json.dump([{'div': d, 'seq': s, 'M2': v2, 'M3': v3, 'nuniq': nu}
                   for d, s, v2, v3, nu in best[:10]], f, indent=1)
    print("\n已保存 discriminative_m2m3_dma.json")


if __name__ == '__main__':
    main()
