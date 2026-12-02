#!/usr/bin/env python3.8
"""聚焦判别测量：对模拟器设计的判别序列，硬件实测命中数 vs 各候选策略预测。
用法: sudo python3.8 measure_discriminative.py [nseq]
"""
import sys, os, json

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'CacheAnalyzer'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'CPUID'))
sys.path.insert(0, REPO)  # kernelNanoBench 在 repo 根

import cacheSim
from replPolicy import getActualHits  # noqa

CANDIDATES = ['QLRU_H11_M2_R2_U1', 'QLRU_H11_M1_R0_U0', 'SRRIP', 'LRU',
              'QLRU_H00_M2_R2_U0', 'QLRU_H21_M2_R2_U0']
ASSOC = 20


def sim_hits(seq, policy):
    cls = cacheSim.CommonPolicies.get(policy) or cacheSim.AllDetQLRUVariants.get(policy)
    return cacheSim.getHits(seq, cls, ASSOC, '0')


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    data = json.load(open(os.path.join(HERE, 'discriminative_seqs.json')))
    score = {p: 0 for p in CANDIDATES}
    print(f"=== 聚焦判别测量（{min(n, len(data))} 条序列, cBox=0, 7 次测量中位数）===\n")
    for i, item in enumerate(data[:n]):
        seq = item['seq']
        actual = getActualHits(seq, 3, '0', 0, 0, nMeasurements=7)
        preds = {p: sim_hits(seq, p) for p in CANDIDATES}
        errs = {p: abs(preds[p] - actual) for p in CANDIDATES}
        best = min(CANDIDATES, key=lambda p: errs[p])
        for p in CANDIDATES:
            if errs[p] == errs[best]:
                score[p] += 1
        print(f"[seq{i+1}] 实测 hits={actual}")
        for p in CANDIDATES:
            mark = ' ✓' if p == best else ''
            print(f"    {p}: 预测={preds[p]} 误差={errs[p]}{mark}")
        print()
    print("=== 总得分（预测误差最小的序列数）===")
    for p, s in sorted(score.items(), key=lambda x: -x[1]):
        print(f"  {p}: {s}")


if __name__ == '__main__':
    main()
