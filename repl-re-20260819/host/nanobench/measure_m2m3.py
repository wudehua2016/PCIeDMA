#!/usr/bin/env python3.8
"""M2 vs M3 聚焦实测：对判别序列硬件实测命中数，比对两家族预测。
用法: sudo python3.8 measure_m2m3.py [nseq]
"""
import sys, os, json

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'CacheAnalyzer'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'CPUID'))
sys.path.insert(0, REPO)

import cacheSim
from replPolicy import getActualHits  # noqa

ASSOC = 20
M2 = ['QLRU_H11_M2_R2_U1', 'QLRU_H00_M2_R2_U0', 'QLRU_H21_M2_R2_U0']
M3 = ['QLRU_H11_M3_R2_U1', 'QLRU_H00_M3_R2_U0', 'QLRU_H21_M3_R2_U0']
CANDIDATES = M2 + M3


def sim_hits(seq, policy):
    cls = cacheSim.CommonPolicies.get(policy) or cacheSim.AllDetQLRUVariants.get(policy)
    return cacheSim.getHits(seq, cls, ASSOC, '0')


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    data = json.load(open(os.path.join(HERE, 'discriminative_m2m3.json')))
    fam_score = {'M2': 0, 'M3': 0}
    print(f"=== M2 vs M3 聚焦判别（{min(n, len(data))} 条序列, 7 次测量中位数）===\n")
    for i, item in enumerate(data[:n]):
        seq = item['seq']
        actual = getActualHits(seq, 3, '0', 0, 0, nMeasurements=7)
        errs = {}
        for p in CANDIDATES:
            pred = sim_hits(seq, p)
            errs[p] = abs(pred - actual)
            print(f"    {p}: 预测={pred} 误差={errs[p]}")
        best_err = min(errs.values())
        winners = [p for p in CANDIDATES if errs[p] == best_err]
        print(f"  [seq{i+1}] 实测 hits={actual} → 胜者: {winners}")
        # 家族计分：该序列上两家族的最小误差比较
        m2_best = min(errs[p] for p in M2)
        m3_best = min(errs[p] for p in M3)
        if m2_best < m3_best:
            fam_score['M2'] += 1
            print(f"  → 家族判定: M2（M2 最佳误差 {m2_best} < M3 最佳误差 {m3_best}）\n")
        elif m3_best < m2_best:
            fam_score['M3'] += 1
            print(f"  → 家族判定: M3（M3 最佳误差 {m3_best} < M2 最佳误差 {m2_best}）\n")
        else:
            print(f"  → 家族判定: 平局（{m2_best} = {m3_best}）\n")
    print(f"=== 家族总得分: {fam_score} ===")
    total = sum(fam_score.values())
    if total:
        verdict = ('M=2 家族胜出' if fam_score['M2'] > fam_score['M3']
                   else 'M=3 家族胜出' if fam_score['M3'] > fam_score['M2']
                   else '平局，需更多序列')
        print(f"判定: {verdict}  (M2 {fam_score['M2']}/{total}, M3 {fam_score['M3']}/{total})")


if __name__ == '__main__':
    main()
