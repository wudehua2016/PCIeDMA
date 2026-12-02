#!/usr/bin/env python3.8
"""M2 vs M3 判别序列设计：搜索 M2 家族与 M3 家族预测命中数分歧最大、
且家族内一致的序列（家族内一致避免"只分离某个怪变体"的伪分歧）。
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
    blocks = [f'I{i}' for i in range(nblocks)]
    probes = [f'I{random.randrange(nblocks)}?' for _ in range(nprobe)]
    seq = blocks + probes
    random.shuffle(seq)
    return ' '.join(seq)


def main():
    random.seed(20260819)
    best = []
    for trial in range(8000):
        seq = rand_seq(random.randrange(21, 60), random.randrange(10, 30))
        m2v = [sim_hits(seq, p) for p in M2]
        m3v = [sim_hits(seq, p) for p in M3]
        if any(v is None for v in m2v + m3v):
            continue
        if max(m2v) - min(m2v) > 1:   # 家族内一致性过滤
            continue
        if max(m3v) - min(m3v) > 1:
            continue
        div = abs((sum(m2v) / len(m2v)) - (sum(m3v) / len(m3v)))
        best.append((div, seq, m2v, m3v))
    best.sort(key=lambda x: -x[0])
    print(f"=== M2 vs M3 判别序列 top10（家族内一致）===")
    for rank, (div, seq, m2v, m3v) in enumerate(best[:10]):
        print(f"\n[rank{rank+1}] 家族分歧度={div:.1f}")
        print(f"  seq: {seq}")
        print(f"    M2 家族: {m2v}")
        print(f"    M3 家族: {m3v}")
    with open(os.path.join(HERE, 'discriminative_m2m3.json'), 'w') as f:
        json.dump([{'div': d, 'seq': s, 'M2': v2, 'M3': v3}
                   for d, s, v2, v3 in best[:10]], f, indent=1)
    print("\n已保存 discriminative_m2m3.json (top10)")


if __name__ == '__main__':
    main()
