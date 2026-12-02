#!/usr/bin/env python3.8
"""受害者选择随机化假设：M2 插入年龄 + 在 age-3 行中随机选受害者。
（cacheSim R2 = 选第一个 age-3；硬件可能是随机选）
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


def rand_repl(bits, blocks):
    if None in blocks:
        idxs = [i for i, b in enumerate(blocks) if b is None]
        return random.choice(idxs)
    idxs = [i for i, b in enumerate(bits) if b == 3]
    return random.choice(idxs)


class QLRU_M2_RRAND(cacheSim.QLRUSim):
    """插入 age 2 + 受害者随机选（H11/U1）"""
    def __init__(self, assoc):
        super(QLRU_M2_RRAND, self).__init__(
            assoc, cacheSim.QLRUHitFuncs['H11'],
            cacheSim.QLRUMissFuncs['M2'],
            rand_repl,
            cacheSim.QLRUUpdFuncs['U1'])


class QLRU_M3_RRAND(cacheSim.QLRUSim):
    """插入 age 3 + 受害者随机选（对照）"""
    def __init__(self, assoc):
        super(QLRU_M3_RRAND, self).__init__(
            assoc, cacheSim.QLRUHitFuncs['H11'],
            cacheSim.QLRUMissFuncs['M3'],
            rand_repl,
            cacheSim.QLRUUpdFuncs['U1'])


def mc(seq, cls, reps=50):
    vals = sorted(cacheSim.getHits(seq, cls, ASSOC, '0') for _ in range(reps))
    return vals[0], vals[-1], vals[reps // 2]


def main():
    data = json.load(open(os.path.join(HERE, 'discriminative_m2m3.json')))
    seqs = [d['seq'] for d in data[:6]]
    print("=== 受害者随机选择 MC（50 次/序列）===\n")
    for name, cls in [('M2+随机受害者', QLRU_M2_RRAND), ('M3+随机受害者', QLRU_M3_RRAND)]:
        row = []
        ok = 0
        for i, (seq, meas) in enumerate(zip(seqs, MEASURED)):
            random.seed(20260819 + i * 7)
            lo, hi, med = mc(seq, cls)
            hit = lo <= meas <= hi
            ok += hit
            row.append(f'seq{i+1}: 实测{meas} vs MC {med}[{lo}-{hi}]{"✓" if hit else "✗"}')
        print(f'{name}: 覆盖 {ok}/6')
        for r in row:
            print('   ', r)
        print()


if __name__ == '__main__':
    main()
