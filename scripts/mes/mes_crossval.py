#!/usr/bin/env python3.8
"""MES×M=2 交叉验证：
对 seq1/seq2 做两种块映射——
  A: 前 20 个块 → MES 行（最小驱逐集），其余 → 池行
  B: 全部块 → 非 MES 池行
同槽位的两种映射应给出相同驻留模式（验证 MES 行与池行的行为一致性，
且 M=2 判定的映射无关性）。
前提: 已通过 mes_validate3.py 的 MES 正确性验证。
"""
import os, sys, json, time, types, subprocess

NBR = '/home/riscv/nanoBench'
sys.modules['kernelNanoBench'] = types.ModuleType('kernelNanoBench')
sys.path.insert(0, os.path.join(NBR, 'tools', 'CPUID'))
sys.path.insert(0, os.path.join(NBR, 'tools', 'CacheAnalyzer'))
import cacheSim

MES_DIR = '/tmp/mes'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'
ASSOC = 20
SEQ_ID = [int(time.time() * 1000) * 1000]
ROUNDS = 4

M2 = ['QLRU_H11_M2_R2_U1', 'QLRU_H00_M2_R2_U0', 'QLRU_H21_M2_R2_U0']
M3 = ['QLRU_H11_M3_R2_U1', 'QLRU_H00_M3_R2_U0', 'QLRU_H21_M3_R2_U0']


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def load_pool():
    """(slice0,set6) 行池: 仅 1GB 大页行（物理连续，set 算术可靠）。
    ⚠️ R14(vmalloc) 物理页散乱, 不能用于 set 定位"""
    lines = open(f'{MES_DIR}/gb_page.txt').read().strip().splitlines()
    gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))
    pool = []
    for off in [0x180, 0x260180, 0x4c0180, 0x6a0180, 0x840180, 0x880180, 0xae0180,
                0xc40180, 0xcc0180, 0xe20180, 0x1100180, 0x1360180, 0x13a0180,
                0x15c0180, 0x17a0180, 0x1980180, 0x1be0180, 0x1d40180, 0x1f20180,
                0x2160180, 0x21a0180]:
        pool.append((gb_v + off, gb_p + off))
    for ln in open(f'{MES_DIR}/pool_gb_set6.txt'):
        ln = ln.strip()
        if ln.startswith('0x'):
            off = int(ln, 16)
            pool.append((gb_v + off, gb_p + off))
    return pool


def sim_post_resident(seq, cls):
    sim = cls(ASSOC)
    probes = []
    for tok in seq.split():
        name = tok.rstrip('?')
        sim.acc(name)
        if '?' in tok:
            probes.append(name)
    return sum(1 for b in set(probes) if b in sim.blocks)


def dma_probe_bulk(paddrs):
    lst = f'{MES_DIR}/probe_list.txt'
    with open(lst, 'w') as f:
        for p in paddrs:
            f.write(f'{p:x}\n')
    out = f'{MES_DIR}/probe_out.csv'
    subprocess.run(['python3', CLIENT, 'blocks', lst, '--out', out, '--port', PORT],
                   capture_output=True, text=True, timeout=60)
    res = {}
    for ln in open(out):
        ln = ln.strip()
        if ln and ln[0] in '0123456789abcdef':
            a, r = ln.split(',')
            res[int(a, 16)] = int(r, 16)
    return res


def run_seq(pool, mapping, seq):
    SEQ_ID[0] += 1
    wa(f'{MES_DIR}/pool.txt', ''.join(f'{v:x},{p:x}\n' for v, p in pool))
    wa(f'{MES_DIR}/seq_list.txt', ''.join(
        f'{pool[mapping[tok.rstrip("?")]][0]:x},{pool[mapping[tok.rstrip("?")]][1]:x}\n'
        for tok in seq.split()))
    wa(f'{MES_DIR}/ref_prime.txt', '')
    wa(f'{MES_DIR}/ref_flush.txt', '')
    wa(f'{MES_DIR}/seq_id.txt', f'{SEQ_ID[0]}\n')
    wa(f'{MES_DIR}/mode', 'seq\n')
    for _ in range(2000):
        time.sleep(0.0005)
        try:
            if open(f'{MES_DIR}/seq_done').read().strip() == str(SEQ_ID[0]):
                break
        except Exception:
            pass


def measure(pool, mapping, seq):
    toks = seq.split()
    probe_paddrs = [pool[mapping[t.rstrip('?')]][1] for t in toks if '?' in t]
    rounds = []
    for _ in range(ROUNDS):
        run_seq(pool, mapping, seq)
        rtts = dma_probe_bulk(probe_paddrs)
        by_p = {}
        for p in probe_paddrs:
            by_p.setdefault(p, []).append(rtts.get(p, 999))
        resident = sum(1 for v in by_p.values() if sum(v) / len(v) < 100)
        rounds.append(resident)
    return rounds


def main():
    pool = load_pool()
    nmes = 20  # 池的前 20 行 = MES（19 CSV 唯一 + 0x2160180）
    print(f"行池: {len(pool)}（前 {nmes} 行为 MES）")
    data = json.load(open('/home/riscv/nanoBench/output/discriminative_m2m3.json'))
    for idx in [0, 1]:
        seq = data[idx]['seq']
        toks = seq.split()
        uniq = sorted(set(t.rstrip('?') for t in toks))
        nuniq = len(uniq)
        # 映射 A: 前 20 块 → MES 行, 其余 → 池行(含 MES 之外的)
        mapA = {b: (j if j < nmes else j) for j, b in enumerate(uniq)}
        # 映射 B: 全部 → 非 MES 池行（行 20..）
        assert nuniq <= len(pool) - nmes, f'非 MES 行不足: {nuniq} > {len(pool) - nmes}'
        mapB = {b: nmes + j for j, b in enumerate(uniq)}
        m2p = [sim_post_resident(seq, cacheSim.AllDetQLRUVariants[p]) for p in M2]
        m3p = [sim_post_resident(seq, cacheSim.AllDetQLRUVariants[p]) for p in M3]
        print(f"\n=== seq{idx+1} (唯一块 {nuniq})  M2 后置预测={m2p} M3 后置预测={m3p} ===")
        ra = measure(pool, mapA, seq)
        rb = measure(pool, mapB, seq)
        aa, bb = sum(ra) / len(ra), sum(rb) / len(rb)
        print(f"  映射A(MES优先): {ra} avg={aa:.1f}")
        print(f"  映射B(非MES):   {rb} avg={bb:.1f}")
        print(f"  A vs B 差异: {abs(aa - bb):.1f} {'(一致)' if abs(aa - bb) <= 2 else '(不一致!)'}")
        m2avg, m3avg = sum(m2p) / len(m2p), sum(m3p) / len(m3p)
        e2, e3 = abs(aa - m2avg), abs(aa - m3avg)
        print(f"  判定(A): M2 误差 {e2:.1f} vs M3 误差 {e3:.1f} → {'M2' if e2 < e3 else 'M3'}")


if __name__ == '__main__':
    main()
