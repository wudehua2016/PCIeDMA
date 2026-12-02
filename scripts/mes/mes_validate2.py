#!/usr/bin/env python3.8
"""MES 严格验证 v2（全部行 PMU 验证 slice 0 后）
1. CPU F+R（scan 模式单目标）: MES20 驱逐 T?  MES19 驱逐 T?  负对照(异 slice T3)?
2. DMA 统计: MES20 vs 空淹没
3. 最小性: 贪心缩减
"""
import os, time, subprocess, collections

MES_DIR = '/tmp/mes'
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'
PORT = '9903'
PBASE = 0x400000000

CSV_OFFS = [0x180, 0x260180, 0x4c0180, 0x6a0180, 0x840180, 0x880180, 0xae0180,
            0xc40180, 0xcc0180, 0xe20180, 0x1100180, 0x1360180, 0x13a0180,
            0x15c0180, 0x17a0180, 0x1980180, 0x1be0180, 0x1d40180, 0x1f20180]
EXTRA = 0x2160180          # PMU 验证 slice 0 (k=267)
TARGET = 0x21a0180         # PMU 验证 slice 0 (k=269)，不在淹没集中
T3 = 0x100180              # PMU 验证 slice 3（负对照）
MES20 = sorted(set(CSV_OFFS) | {EXTRA})
MES19 = MES20[:-1]
SCAN_ID = [int(time.time() * 1000) * 1000]


def get_vbase():
    for ln in open(f'{MES_DIR}/gb_page.txt'):
        return int(ln.split(',')[0], 16)
    return 0


VBASE = get_vbase()


def wa(path, data):
    open(path + '.tmp', 'w').write(data)
    os.replace(path + '.tmp', path)


def scan_test(target_off, flood_offs):
    """scan 模式单目标：prime T → 淹没 flood → 计时 T（不 flush）"""
    SCAN_ID[0] += 1
    wa(f'{MES_DIR}/scan_list.txt', f'{VBASE + target_off:x},{PBASE + target_off:x}\n')
    wa(f'{MES_DIR}/subset.txt', ''.join(f'{VBASE + o:x},{PBASE + o:x}\n' for o in flood_offs))
    wa(f'{MES_DIR}/target.txt', f'{SCAN_ID[0]}\n')
    wa(f'{MES_DIR}/mode', 'scan\n')
    for _ in range(400):
        time.sleep(0.01)
        try:
            for ln in open(f'{MES_DIR}/scan_result'):
                v, pa, c = ln.strip().split(',')
                if int(pa, 16) == PBASE + target_off:
                    return int(c)
        except Exception:
            pass
    return None


def evicts(target_off, flood_offs, trials=3):
    votes = sum(1 for _ in range(trials)
                if (c := scan_test(target_off, flood_offs)) is not None and c > 450)
    return votes * 2 >= trials


def dma_probe(paddr):
    r = subprocess.run(['python3', CLIENT, 'probe', f'0x{paddr:x}', '--port', PORT],
                       capture_output=True, text=True, timeout=30)
    for ln in r.stdout.splitlines():
        if ln.startswith('PROBE '):
            return int(ln.split('rtt=')[1].split()[0])
    return None


def main():
    print(f"VBASE={VBASE:#x}")
    print(f"MES20({len(MES20)}行) = {[hex(o) for o in MES20]}")
    print(f"目标 T = {TARGET:#x} (slice 0, 不在淹没集)")
    assert TARGET not in MES20

    # 1. CPU F+R 验证
    print("\n=== CPU F+R 验证（scan 单目标, >450=驱逐）===")
    r1 = [scan_test(TARGET, MES20) for _ in range(3)]
    print(f"MES20 淹没 → T: {r1} → 驱逐 {sum(1 for c in r1 if c and c > 450)}/3 (期望 3/3)")
    r2 = [scan_test(TARGET, MES19) for _ in range(3)]
    print(f"MES19 淹没 → T: {r2} → 驱逐 {sum(1 for c in r2 if c and c > 450)}/3")
    r3 = [scan_test(T3, MES20) for _ in range(3)]
    print(f"MES20 淹没 → T3(slice3 负对照): {r3} → 驱逐 {sum(1 for c in r3 if c and c > 450)}/3 (期望 0/3)")

    # 2. DMA 统计验证
    print("\n=== DMA 统计验证（100 次）===")
    def dma_test(flood, tid):
        wa(f'{MES_DIR}/mode', 'test\n')
        wa(f'{MES_DIR}/target.txt', f'{VBASE + TARGET:x} {tid}\n')
        wa(f'{MES_DIR}/subset.txt', ''.join(f'{VBASE + o:x},{PBASE + o:x}\n' for o in flood))
        time.sleep(0.05)
        return [dma_probe(PBASE + TARGET) for _ in range(100)]

    ra = dma_test(MES20, 901001)
    rc = dma_test([], 901002)
    for name, r in [('A: MES20淹没', ra), ('C: 空淹没', rc)]:
        ok = [x for x in r if x is not None]
        mean = sum(ok) / len(ok)
        miss = sum(1 for x in ok if x >= 100) / len(ok) * 100
        hist = collections.Counter(ok)
        print(f"{name}: mean={mean:.1f} miss%={miss:.0f}%  分布: " +
              ' '.join(f'{k}:{hist[k]}' for k in sorted(hist)[:12]))

    # 3. 最小性（贪心）
    print("\n=== 最小性（贪心缩减）===")
    E = MES20[:]
    changed = True
    while changed:
        changed = False
        for i in range(len(E)):
            cand = E[i]
            rest = E[:i] + E[i + 1:]
            if evicts(TARGET, rest, trials=5):
                E = rest
                changed = True
                print(f"  删 {cand:#x} → {len(E)} 行")
                break
    print(f"最小集: {len(E)} 行")
    print(f"最小集 = {[hex(o) for o in E]}")


if __name__ == '__main__':
    main()
