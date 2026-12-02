#!/usr/bin/env python3.8
"""MR23 蒙特卡洛验证：假设真身 = QLRU(插入年龄 15/16 为 2, 1/16 为 3)。
对每条判别序列 MC 50 次，比对预测命中分布与实测值。
若 MR23 的预测中位数同时匹配全部 6 条实测（含 seq2 的 M3 式行为），随机化假设成立。
"""
import sys, os, json, random, types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..'))
sys.modules['kernelNanoBench'] = types.ModuleType('kernelNanoBench')
sys.path.insert(0, os.path.join(REPO, 'tools', 'CPUID'))
sys.path.insert(0, os.path.join(REPO, 'tools', 'CacheAnalyzer'))
import cacheSim

ASSOC = 20
MEASURED = [18, 13, 18, 12, 17, 15]  # seq1-6 实测（7 次测量中位数）


class QLRU_MR23(cacheSim.QLRUSim):
    """15/16 插入 age 2, 1/16 插入 age 3（H11/R2/U1 其余参数同最佳确定性变体）"""
    def __init__(self, assoc):
        super(QLRU_MR23, self).__init__(
            assoc, cacheSim.QLRUHitFuncs['H11'],
            lambda: (3 if random.randint(0, 15) == 0 else 2),
            cacheSim.QLRUReplIdxFuncs['R2'],
            cacheSim.QLRUUpdFuncs['U1'])


class QLRU_MR23b(cacheSim.QLRUSim):
    """同 MR23 但 H00（无命中提升对照）"""
    def __init__(self, assoc):
        super(QLRU_MR23b, self).__init__(
            assoc, cacheSim.QLRUHitFuncs['H00'],
            lambda: (3 if random.randint(0, 15) == 0 else 2),
            cacheSim.QLRUReplIdxFuncs['R2'],
            cacheSim.QLRUUpdFuncs['U1'])


def mc_predict(seq, cls, reps=50):
    vals = [cacheSim.getHits(seq, cls, ASSOC, '0') for _ in range(reps)]
    vals.sort()
    med = vals[reps // 2]
    return med, vals[0], vals[-1], vals


def main():
    data = json.load(open(os.path.join(HERE, 'discriminative_m2m3.json')))
    det_m2 = cacheSim.AllDetQLRUVariants['QLRU_H11_M2_R2_U1']
    det_m3 = cacheSim.AllDetQLRUVariants['QLRU_H11_M3_R2_U1']
    print("=== MR23 蒙特卡洛验证（50 次/序列）===\n")
    print(f"{'序列':6} {'实测':>4} | {'M2确定性':>8} {'M3确定性':>8} | {'MR23中位':>7} {'MR23范围':>12} | {'MR23b中位':>8} {'MR23b范围':>12}")
    ok = 0
    for i, (item, meas) in enumerate(zip(data[:6], MEASURED)):
        seq = item['seq']
        d2 = cacheSim.getHits(seq, det_m2, ASSOC, '0')
        d3 = cacheSim.getHits(seq, det_m3, ASSOC, '0')
        random.seed(20260819 + i)
        med, lo, hi, vals = mc_predict(seq, QLRU_MR23)
        medb, lob, hib, _ = mc_predict(seq, QLRU_MR23b)
        hit = (lo <= meas <= hi)
        ok += hit
        print(f"seq{i+1:<4} {meas:>4} | {d2:>8} {d3:>8} | {med:>7} [{lo}-{hi}]{'✓' if hit else '✗':>3} | {medb:>8} [{lob}-{hib}]")
    print(f"\n实测落在 MR23 预测范围: {ok}/6")
    print("（若 6/6 且 MR23 范围窄 → 随机化插入年龄假设强支持；若 seq2 仍覆盖不到 → 假设被否）")


if __name__ == '__main__':
    main()
