#!/usr/bin/env python3.8
"""用用户的 PMU 驱逐集做 DMA 验证（最终实验）
流程:
1. 读 eviction-sets.csv 的 (slice=0, set_index=6) 20 地址
2. scan 模式：淹没这 20 行，批量 flush+reload 测 8192 个同 set 候选
   → 找出全部真实同 (slice,set) 行（与用户 PMU 表交叉验证）
3. 选 T' = 同 set 行（不在 20 内）
4. DMA 验证: 淹没 20 行 → probe T' 应 MISS；淹没 19 行 → probe T' 应 HIT
"""
import os, sys, time, subprocess, random

MES_DIR = '/tmp/mes'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'
def get_vbase():
    for ln in open(f'{MES_DIR}/gb_page.txt'):
        return int(ln.split(',')[0], 16)
    return 0


VBASE = get_vbase()  # 必须动态读：gb_prime 每次 mmap 的地址不同（ASLR）
PBASE = 0x400000000
STRIDE = 0x20000
SCAN_ID = [int(time.time() * 1000) * 1000]  # 全局唯一，防 C 侧 last_scan_id 撞车


def write_atomic(path, data):
    with open(path + '.tmp', 'w') as f:
        f.write(data)
    os.replace(path + '.tmp', path)


def read_evset(path, row=0):
    with open(path) as f:
        header = f.readline()
        for i, ln in enumerate(f):
            if i == row:
                parts = ln.strip().split(',')
                sl = int(parts[0])
                si = int(parts[1])
                raw = [int(x, 16) for x in parts[2:]]
                # addr_0 是绝对地址（0x400000xxx），其余是页内偏移 —— 统一成偏移
                offs = [o - PBASE if o >= PBASE else o for o in raw]
                return sl, si, offs
    return None


def run_scan(flood_offs, cand_offs):
    SCAN_ID[0] += 1
    # 提交顺序关键：mode 最后写（C 以 mode 为提交令牌，避免读到混合快照）
    write_atomic(f'{MES_DIR}/scan_list.txt',
                 ''.join(f'{VBASE + o:x},{PBASE + o:x}\n' for o in cand_offs))
    write_atomic(f'{MES_DIR}/subset.txt',
                 ''.join(f'{VBASE + o:x},{PBASE + o:x}\n' for o in flood_offs))
    write_atomic(f'{MES_DIR}/target.txt', f'{SCAN_ID[0]}\n')
    write_atomic(f'{MES_DIR}/mode', 'scan\n')
    for _ in range(600):
        time.sleep(0.01)
        try:
            out = {}
            for ln in open(f'{MES_DIR}/scan_result'):
                v, pa, c = ln.strip().split(',')
                out[int(pa, 16)] = int(c)
            if len(out) == len(cand_offs):
                return out
        except Exception:
            pass
    # 诊断
    try:
        got = sum(1 for _ in open(f'{MES_DIR}/scan_result'))
        print(f"  [诊断] scan_result 有 {got} 行，期望 {len(cand_offs)}")
    except Exception:
        print("  [诊断] scan_result 不存在")
    return None


def dma_probe(paddr):
    r = subprocess.run(['python3', CLIENT, 'probe', f'0x{paddr:x}', '--port', PORT],
                       capture_output=True, text=True, timeout=30)
    for ln in r.stdout.splitlines():
        if ln.startswith('PROBE '):
            return int(ln.split('rtt=')[1].split()[0])
    return None


def main():
    row = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    sl, si, offs = read_evset('/home/riscv/nanoBench/pmutest/slicehash/output/eviction-sets.csv', row)
    print(f"驱逐集: slice={sl} set_index={si} 共{len(offs)}行")
    print(f"  偏移: {[hex(o) for o in offs]}")

    # scan: 8192 个同 set 候选（stride 0x20000）
    base = offs[0]
    cands = [base + k * STRIDE for k in range(1, 8192)]
    r = run_scan(offs, cands)
    if not r:
        print("scan 失败")
        return
    same = [o for o in cands if r.get(PBASE + o, 0) > 450]
    other = [o for o in cands if r.get(PBASE + o, 0) <= 450]
    print(f"scan 完成: 同(slice,set)行 {len(same)} / 异行 {len(other)}")
    if len(same) < 1:
        print("!! 20 行淹没没有驱逐任何同 set 候选 —— 驱逐集有问题")
        return
    print(f"同 set 行示例: {[hex(o) for o in same[:10]]}")

    # 选 T'
    Tp = same[0]
    Tv = VBASE + Tp
    # 去重 + 补足 20 行：CSV 里 0x180 出现两次（addr_0 绝对地址 + 偏移列）
    uniq_offs = sorted(set(offs))
    need = 20 - len(uniq_offs)
    extra = [o for o in same if o not in uniq_offs and o != Tp][:need]
    MES20 = uniq_offs + extra
    assert Tp not in MES20, "T' 不能出现在淹没集里!"
    MES19 = MES20[:-1]
    print(f"去重后 {len(uniq_offs)} 行, 补 {len(extra)} 行 → MES={len(MES20)} 行")
    print(f"目标 T': p={PBASE + Tp:#x} (v={Tv:#x})")

    # === DMA 验证（统计口径：每条件 100 次探测比均值分布）===
    def run_dma_test(flood, tid):
        write_atomic(f'{MES_DIR}/mode', 'test\n')
        write_atomic(f'{MES_DIR}/target.txt', f'{Tv:x} {tid}\n')
        write_atomic(f'{MES_DIR}/subset.txt',
                     ''.join(f'{VBASE + o:x},{PBASE + o:x}\n' for o in flood))
        time.sleep(0.05)
        return [dma_probe(PBASE + Tp) for _ in range(100)]

    ra = run_dma_test(MES20, 900001)
    rb = run_dma_test(MES19, 900002)
    rc = run_dma_test([], 900003)
    for name, r in [('A: MES20淹没', ra), ('B: MES19淹没', rb), ('C: 空淹没', rc)]:
        r_ok = [x for x in r if x is not None]
        mean = sum(r_ok) / len(r_ok)
        import collections
        hist = collections.Counter(r_ok)
        print(f"{name}: mean={mean:.1f} miss%(>=100)={sum(1 for x in r_ok if x >= 100)/len(r_ok)*100:.0f}%")
        print(f"   分布: " + ' '.join(f'{k}:{hist[k]}' for k in sorted(hist)))
    print(f"目标 T': p={PBASE + Tp:#x}  v={Tv:#x}")
    print(f"MES20: {[hex(PBASE + o) for o in MES20]}")
    print(f"MES19: {[hex(PBASE + o) for o in MES19]}")


if __name__ == '__main__':
    main()
