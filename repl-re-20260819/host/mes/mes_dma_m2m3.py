#!/usr/bin/env python3.8
"""DMA 验证 M2 vs M3：
1. 判别序列的块 → (slice0,set6) 物理行映射（1GB 页 + R14 混合池）
2. gb_prime seq 模式执行序列（clflush 池 → 按序访问）
3. FPGA DMA 批量探测 '?' 块的后置驻留 → 计数
4. 与 M2/M3 家族模拟器的后置驻留预测比对 → 家族得分
"""
import os, sys, json, time, types, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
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
ROUNDS = 5

M2 = ['QLRU_H11_M2_R2_U1', 'QLRU_H00_M2_R2_U0', 'QLRU_H21_M2_R2_U0']
M3 = ['QLRU_H11_M3_R2_U1', 'QLRU_H00_M3_R2_U0', 'QLRU_H21_M3_R2_U0']


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def load_pool():
    """(slice0,set6) 行池: 1GB 页 21 行 + R14 新行 → (vaddr,paddr) 列表"""
    lines = open(f'{MES_DIR}/gb_page.txt').read().strip().splitlines()
    gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))
    r14_v, r14_p = (int(x, 16) for x in lines[1].split(',')[:2])
    pool = []
    for off in [0x180, 0x260180, 0x4c0180, 0x6a0180, 0x840180, 0x880180, 0xae0180,
                0xc40180, 0xcc0180, 0xe20180, 0x1100180, 0x1360180, 0x13a0180,
                0x15c0180, 0x17a0180, 0x1980180, 0x1be0180, 0x1d40180, 0x1f20180,
                0x2160180, 0x21a0180]:
        pool.append((gb_v + off, gb_p + off))
    try:
        for ln in open(f'{MES_DIR}/pool_set6.txt'):
            ln = ln.strip()
            if ln.startswith('0x'):
                off = int(ln, 16)
                pool.append((r14_v + off, r14_p + off))
    except IOError:
        pass
    return pool


def sim_post_resident(seq, cls):
    """模拟器重放序列, 返回后置状态中驻留的 '?' 块计数"""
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
    """执行序列: 写文件 → 触发 seq 模式 → 等 seq_done → 返回 probe 块的 paddr 列表"""
    SEQ_ID[0] += 1
    pool_lines = ''.join(f'{v:x},{p:x}\n' for v, p in pool)
    wa(f'{MES_DIR}/pool.txt', pool_lines)
    seq_lines = ''.join(f'{pool[mapping[tok.rstrip("?")]][0]:x},'
                        f'{pool[mapping[tok.rstrip("?")]][1]:x}\n'
                        for tok in seq.split())
    wa(f'{MES_DIR}/seq_list.txt', seq_lines)
    wa(f'{MES_DIR}/seq_id.txt', f'{SEQ_ID[0]}\n')
    wa(f'{MES_DIR}/mode', 'seq\n')
    for _ in range(400):
        time.sleep(0.01)
        try:
            if open(f'{MES_DIR}/seq_done').read().strip() == str(SEQ_ID[0]):
                break
        except Exception:
            pass
    time.sleep(0.02)


def main():
    pool = load_pool()
    print(f"行池大小: {len(pool)}（1GB 21 + R14 {len(pool) - 21}）")
    data = json.load(open('/home/riscv/nanoBench/output/discriminative_m2m3.json'))
    seqs = [d['seq'] for d in data[:3]]  # seq4+ 需要 >55 行，先跑分歧度最高的前三条
    # 预测后置驻留
    print("\n=== 模拟器后置驻留预测 ===")
    preds = {}
    for i, seq in enumerate(seqs):
        nuniq = len(set(t.split('?')[0] for t in seq.split()))
        m2p = [sim_post_resident(seq, cacheSim.AllDetQLRUVariants[p]) for p in M2]
        m3p = [sim_post_resident(seq, cacheSim.AllDetQLRUVariants[p]) for p in M3]
        preds[i] = (m2p, m3p)
        print(f"  seq{i+1}: 唯一块={nuniq}  M2 后置驻留={m2p}  M3 后置驻留={m3p}")
        assert nuniq <= len(pool), f"seq{i+1} 需要 {nuniq} 行 > 池 {len(pool)}"
    print("\n=== DMA 实测（每序列 5 轮）===")
    fam = {'M2': 0, 'M3': 0}
    for i, seq in enumerate(seqs):
        toks = seq.split()
        uniq = sorted(set(t.rstrip('?') for t in toks))
        mapping = {b: j for j, b in enumerate(uniq)}
        probe_paddrs = [pool[mapping[t.rstrip('?')]][1] for t in toks if '?' in t]
        rounds = []
        for r in range(ROUNDS):
            run_seq(pool, mapping, seq)
            rtts = dma_probe_bulk(probe_paddrs)
            # 按块聚合: 每个块取平均 rtt, <100 = 驻留
            by_paddr = {}
            for p in probe_paddrs:
                by_paddr.setdefault(p, []).append(rtts.get(p, 999))
            resident = sum(1 for v in by_paddr.values() if sum(v) / len(v) < 100)
            rounds.append(resident)
        avg = sum(rounds) / len(rounds)
        m2v, m3v = preds[i]
        m2err = abs(avg - sum(m2v) / len(m2v))
        m3err = abs(avg - sum(m3v) / len(m3v))
        winner = 'M2' if m2err < m3err else 'M3'
        fam[winner] = fam.get(winner, 0) + 1
        print(f"  seq{i+1}: DMA 驻留 {rounds} (avg {avg:.1f}) | M2 预测 {m2v} (err {m2err:.1f}) | "
              f"M3 预测 {m3v} (err {m3err:.1f}) → {winner}")
    print(f"\n=== 家族得分: {fam} ===")


if __name__ == '__main__':
    main()
