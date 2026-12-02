#!/usr/bin/env python3.8
"""DMA 验证 v3：同窗口参考基准分类。
每轮: 序列执行 + prime 已知驻留基准 + flush 已知驱逐基准 → 同一批 DMA 探测
→ 用两基准的 rtt 中点阈值分类序列探测块（消除薄分离误判）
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
ROUNDS = 6

M2 = ['QLRU_H11_M2_R2_U1', 'QLRU_H00_M2_R2_U0', 'QLRU_H21_M2_R2_U0']
M3 = ['QLRU_H11_M3_R2_U1', 'QLRU_H00_M3_R2_U0', 'QLRU_H21_M3_R2_U0']


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def load_pool():
    lines = open(f'{MES_DIR}/gb_page.txt').read().strip().splitlines()
    gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))
    r14_v, r14_p = (int(x, 16) for x in lines[1].split(',')[:2])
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


def run_seq(pool, mapping, seq, ref_prime, ref_flush):
    SEQ_ID[0] += 1
    wa(f'{MES_DIR}/pool.txt', ''.join(f'{v:x},{p:x}\n' for v, p in pool))
    wa(f'{MES_DIR}/seq_list.txt', ''.join(
        f'{pool[mapping[tok.rstrip("?")]][0]:x},{pool[mapping[tok.rstrip("?")]][1]:x}\n'
        for tok in seq.split()))
    wa(f'{MES_DIR}/ref_prime.txt', ''.join(f'{v:x},{p:x}\n' for v, p in ref_prime))
    wa(f'{MES_DIR}/ref_flush.txt', ''.join(f'{v:x},{p:x}\n' for v, p in ref_flush))
    wa(f'{MES_DIR}/seq_id.txt', f'{SEQ_ID[0]}\n')
    wa(f'{MES_DIR}/mode', 'seq\n')
    for _ in range(2000):
        time.sleep(0.0005)
        try:
            if open(f'{MES_DIR}/seq_done').read().strip() == str(SEQ_ID[0]):
                break
        except Exception:
            pass


def classify(probe_paddrs, ref_prime_paddrs, ref_flush_paddrs, rtts):
    rp = [rtts.get(p, 999) for p in ref_prime_paddrs]
    rf = [rtts.get(p, 999) for p in ref_flush_paddrs]
    if not rp or not rf:
        return None
    thr = (sum(rp) / len(rp) + sum(rf) / len(rf)) / 2.0
    hits = sum(1 for p in probe_paddrs if rtts.get(p, 999) < thr)
    return hits, thr, (sum(rp) / len(rp)), (sum(rf) / len(rf))


def main():
    pool = load_pool()
    print(f"行池: {len(pool)}")
    data = json.load(open('/home/riscv/nanoBench/output/discriminative_m2m3.json'))
    fam = {'M2': 0, 'M3': 0}
    for idx in [0, 1]:
        seq = data[idx]['seq']
        toks = seq.split()
        uniq = sorted(set(t.rstrip('?') for t in toks))
        mapping = {b: j for j, b in enumerate(uniq)}
        probe_paddrs = [pool[mapping[t.rstrip('?')]][1] for t in toks if '?' in t]
        # 参考基准行 = 池中未被序列占用的行
        spare = [pool[j] for j in range(len(pool)) if j not in set(mapping.values())]
        nref = min(4, len(spare) // 2)
        ref_prime = spare[:nref]
        ref_flush = spare[nref:2 * nref]
        m2p = [sim_post_resident(seq, cacheSim.AllDetQLRUVariants[p]) for p in M2]
        m3p = [sim_post_resident(seq, cacheSim.AllDetQLRUVariants[p]) for p in M3]
        print(f"\n=== seq{idx+1}: M2 后置预测={m2p} M3 后置预测={m3p} 参考基准各 {nref} 行 ===")
        results = []
        for r in range(ROUNDS):
            run_seq(pool, mapping, seq, ref_prime, ref_flush)
            rtts = dma_probe_bulk(probe_paddrs + [p for _, p in ref_prime] +
                                  [p for _, p in ref_flush])
            out = classify(probe_paddrs, [p for _, p in ref_prime],
                           [p for _, p in ref_flush], rtts)
            if out:
                hits, thr, rp_mean, rf_mean = out
                results.append(hits)
                print(f"  round{r}: 驻留={hits} (阈值={thr:.0f}, 驻留基准均={rp_mean:.1f}, "
                      f"驱逐基准均={rf_mean:.1f})", flush=True)
            else:
                print(f"  round{r}: 基准缺失, 跳过")
        if results:
            avg = sum(results) / len(results)
            m2avg = sum(m2p) / len(m2p)
            m3avg = sum(m3p) / len(m3p)
            e2, e3 = abs(avg - m2avg), abs(avg - m3avg)
            winner = 'M2' if e2 < e3 else 'M3'
            fam[winner] += 1
            print(f"  → 平均驻留 {avg:.1f} | M2 误差 {e2:.1f} | M3 误差 {e3:.1f} → {winner}")
    print(f"\n=== 家族得分: {fam} ===")


if __name__ == '__main__':
    main()
