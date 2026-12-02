#!/usr/bin/env python3.8
"""判别序列设计：在模拟器里找能让候选策略产生最大分歧的访问序列。
候选: QLRU_H11_M2_R2_U1 (实测最佳), QLRU_H11_M1_R0_U0 (Abel), SRRIP, LRU
输出: 每个序列在各策略下的预测命中向量 + 分歧度，供硬件聚焦测量
"""
import sys, os, random, json, types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..'))

# stub 硬件层（同 sim_BDX-L3-RE-SIM-001.py 的做法）
sys.modules['kernelNanoBench'] = types.ModuleType('kernelNanoBench')
sys.path.insert(0, os.path.join(REPO, 'tools', 'CPUID'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'CacheAnalyzer'))

import cacheSim

ASSOC = 20
CANDIDATES = ['QLRU_H11_M2_R2_U1', 'QLRU_H11_M1_R0_U0', 'SRRIP', 'LRU']


def sim_hits(seq, policy):
    """模拟一条序列，返回所有 '?' 块的总命中数（与硬件测量口径一致）"""
    cls = cacheSim.CommonPolicies.get(policy)
    if cls is None:
        cls = cacheSim.AllDetQLRUVariants.get(policy)
    if cls is None:
        return None
    try:
        return cacheSim.getHits(seq, cls, ASSOC, '0')
    except Exception:
        return None


def rand_seq(nblocks, nprobe):
    """随机序列: nblocks 个唯一块 + nprobe 个带 ? 的探测块"""
    blocks = [f'I{i}' for i in range(nblocks)]
    probes = [f'I{random.randrange(nblocks)}?' for _ in range(nprobe)]
    seq = blocks + probes
    random.shuffle(seq)
    return ' '.join(seq)


def main():
    random.seed(20260819)
    best = []
    for trial in range(5000):
        seq = rand_seq(random.randrange(21, 45), random.randrange(10, 25))
        vecs = {}
        for p in CANDIDATES:
            v = sim_hits(seq, p)
            if v is None:
                break
            vecs[p] = v
        if len(vecs) < len(CANDIDATES):
            continue
        vals = list(vecs.values())
        diff = max(vals) - min(vals)  # 分歧度 = 预测命中数跨度
        best.append((diff, seq, vecs))
    best.sort(key=lambda x: -x[0])
    print(f"=== 最具判别力的 {min(5, len(best))} 条序列 ===")
    for rank, (diff, seq, vecs) in enumerate(best[:5]):
        print(f"\n[rank{rank + 1}] 命中数分歧度={diff}")
        print(f"  seq: {seq}")
        for p in CANDIDATES:
            print(f"    {p}: hits={vecs[p]}")
    with open(os.path.join(HERE, 'discriminative_seqs.json'), 'w') as f:
        json.dump([{'diff': d, 'seq': s, 'hits': vv}
                   for d, s, vv in best[:10]], f, indent=1)
    print("\n已保存 discriminative_seqs.json (top10)")


if __name__ == '__main__':
    main()
