#!/usr/bin/env python3.8
"""DMA 版 set-dueling：prime 21 行（CPU）→ FPGA 批量探测驻留（LLC 层级，无 L1/L2 污染）
单峰=无 dueling；双峰=有 dueling
"""
import os, time, collections, subprocess

MES_DIR = '/tmp/mes'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'
SCAN_ID = [int(time.time() * 1000) * 1000]


def load_groups():
    lines = open(f'{MES_DIR}/gb_page.txt').read().strip().splitlines()
    gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))
    r14_v, r14_p = (int(x, 16) for x in lines[1].split(',')[:2])

    def pair1gb(off):
        return (gb_v + off, gb_p + off)

    def pair_r14(off):
        return (r14_v + off, r14_p + off)

    extra = {
        0: [(0x2160180, 0), (0x21a0180, 0)],
        50: [(0x238afc0, 0), (0xa0fc0, 1)],
        100: [(0x2305a40, 0), (0x1ba40, 1)],
        150: [(0x22c0200, 0), (0x2b6200, 1)],
    }
    groups = {}
    with open('/home/riscv/nanoBench/pmutest/slicehash/output/eviction-sets.csv') as f:
        f.readline()
        for i, ln in enumerate(f):
            if i in extra:
                p = ln.strip().split(',')
                sl, si = int(p[0]), int(p[1])
                offs = [int(x, 16) - gb_p if int(x, 16) >= gb_p else int(x, 16)
                        for x in p[2:]]
                pairs = [pair1gb(o) for o in sorted(set(offs))]
                for off, reg in extra[i]:
                    pairs.append(pair1gb(off) if reg == 0 else pair_r14(off))
                groups[f'slice{sl}-set{si}'] = pairs
    return groups


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def prime_only(pairs):
    """scan 模式 subset=[]：只 prime（各访问一次），忽略 CPU 测量结果"""
    SCAN_ID[0] += 1
    wa(f'{MES_DIR}/scan_list.txt', ''.join(f'{v:x},{p:x}\n' for v, p in pairs))
    wa(f'{MES_DIR}/subset.txt', '')
    wa(f'{MES_DIR}/target.txt', f'{SCAN_ID[0]}\n')
    wa(f'{MES_DIR}/mode', 'scan\n')
    time.sleep(0.15)  # 等 prime 完成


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


def main():
    GROUPS = load_groups()
    rounds = 10
    all_hits = collections.Counter()
    for gname, pairs in GROUPS.items():
        assert len(pairs) == 21, f'{gname}: {len(pairs)}'
        hits_list = []
        for r in range(rounds):
            prime_only(pairs)
            rtts = dma_probe_bulk([p for _, p in pairs])
            hits = sum(1 for _, p in pairs if rtts.get(p, 999) < 100)
            hits_list.append(hits)
            all_hits[hits] += 1
        print(f"{gname}: {hits_list}", flush=True)
    print(f"\n总分布: {dict(sorted(all_hits.items()))}")
    print("判定: 众数单一集中=无 dueling；两个分离峰=有 dueling")


if __name__ == '__main__':
    main()
