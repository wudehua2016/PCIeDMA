#!/usr/bin/env python3.8
"""扫描版 set-dueling 检测：对每个 (slice,set) 组，prime 21 行后测逐行驻留。
统计幸存者数量分布：单峰=无 dueling，双峰=有 dueling（对应 7 月 setDuelingLarge）
"""
import os, time, collections

MES_DIR = '/tmp/mes'
PBASE = 0x400000000
VBASE = int(open(f'{MES_DIR}/gb_page.txt').readline().split(',')[0], 16)
SCAN_ID = [int(time.time() * 1000) * 1000]

def load_groups():
    """构建 4 个 21 行组：CSV(1GB页) + 1GB 补充行 + R14 补充行 → (vaddr,paddr) 对"""
    lines = open(f'{MES_DIR}/gb_page.txt').read().strip().splitlines()
    gb_v, gb_p = (int(x, 16) for x in lines[0].split(','))
    r14_v, r14_p = (int(x, 16) for x in lines[1].split(',')[:2])

    def pair1gb(off):
        return (gb_v + off, gb_p + off)

    def pair_r14(off):
        return (r14_v + off, r14_p + off)

    extra = {
        0: [(0x2160180, 0), (0x21a0180, 0)],   # (offset, region) region 0=1GB 1=R14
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


GROUPS = load_groups()


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def scan_residency(pairs):
    """prime pairs（21行）→ 计时每个 → 返回 (cycles 列表)"""
    SCAN_ID[0] += 1
    wa(f'{MES_DIR}/scan_list.txt', ''.join(f'{v:x},{p:x}\n' for v, p in pairs))
    wa(f'{MES_DIR}/subset.txt', '')
    wa(f'{MES_DIR}/target.txt', f'{SCAN_ID[0]}\n')
    wa(f'{MES_DIR}/mode', 'scan\n')
    want = {p for _, p in pairs}
    for _ in range(400):
        time.sleep(0.01)
        try:
            out = []
            for ln in open(f'{MES_DIR}/scan_result'):
                v, pa, c = ln.strip().split(',')
                if int(pa, 16) in want:
                    out.append(int(c))
            if len(out) == len(pairs):
                return out
        except Exception:
            pass
    return None


def main():
    rounds = 12
    all_hits = collections.Counter()
    per_group = {}
    for gname, pairs in GROUPS.items():
        assert len(pairs) == 21, f'{gname}: {len(pairs)}'
        hits_list = []
        for r in range(rounds):
            cyc = scan_residency(pairs)
            if cyc is None:
                hits_list.append(None)
                continue
            hits = sum(1 for c in cyc if c < 250)  # L1/L2/近L3 驻留（DRAM≈348 排除）
            hits_list.append(hits)
            all_hits[hits] += 1
        per_group[gname] = hits_list
        print(f"{gname}: {hits_list}  (min={min(h for h in hits_list if h is not None)} "
              f"max={max(h for h in hits_list if h is not None)})", flush=True)
    print(f"\n总分布: {dict(sorted(all_hits.items()))}")
    print("单峰（众数附近集中）= 无 set dueling；双峰 = 有 dueling")


if __name__ == '__main__':
    main()
