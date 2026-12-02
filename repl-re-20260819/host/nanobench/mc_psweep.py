#!/usr/bin/env python3.8
"""随机化插入年龄强度扫描：missFunc = age3 以概率 p、否则 age2。
p ∈ {1/16, 1/8, 1/4, 3/8, 1/2}，对 6 条判别序列 MC 50 次，
找能同时覆盖全部实测值的 (p, 方向)。
"""
import sys, os, json, random, types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..'))
sys.modules['kernelNanoBench'] = types.ModuleType('kernelNanoBench')
sys.path.insert(0, os.path.join(REPO, 'tools', 'CPUID'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'CacheAnalyzer'))
import cacheSim

ASSOC = 20
MEASURED = [18, 13, 18, 12, 17, 15]


def make_cls(p):
    """p = 插入 age3 的概率；否则 age2。H11/R2/U1"""
    class C(cacheSim.QLRUSim):
        def __init__(self, assoc):
            super(C, self).__init__(
                assoc, cacheSim.QLRUHitFuncs['H11'],
                lambda: (3 if random.randint(0, 999999) < p * 1000000 else 2),
                cacheSim.QLRUReplIdxFuncs['R2'],
                cacheSim.QLRUUpdFuncs['U1'])
    return C


def mc(seq, cls, reps=50):
    vals = sorted(cacheSim.getHits(seq, cls, ASSOC, '0') for _ in range(reps))
    return vals[0], vals[-1], vals[reps // 2]


def main():
    data = json.load(open(os.path.join(HERE, 'discriminative_m2m3.json')))
    seqs = [d['seq'] for d in data[:6]]
    print(f"{'p(age3)':>9} | " + ' '.join(f'seq{i+1}({MEASURED[i]})' for i in range(6)))
    for p in [1/16, 1/8, 1/4, 3/8, 1/2]:
        cls = make_cls(p)
        row = []
        for i, seq in enumerate(seqs):
            random.seed(20260819 + i * 100 + int(p * 100))
            lo, hi, med = mc(seq, cls)
            hit = lo <= MEASURED[i] <= hi
            row.append(f'{med:>2}[{lo}-{hi}]{"✓" if hit else "✗"}')
        print(f'{p:>9.3f} | ' + '  '.join(row))
    print("\n✓ = 实测落在 MC 预测范围内")


if __name__ == '__main__':
    main()
