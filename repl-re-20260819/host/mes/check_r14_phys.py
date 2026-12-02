#!/usr/bin/env python3
"""验证 R14 区域物理地址散乱性: 读 pagemap 检查各 offset 的真实 set_index"""
import os, mmap, struct, ctypes

fd = os.open('/dev/nb_r14', os.O_RDWR)


def v2p(vaddr):
    with open('/proc/self/pagemap', 'rb') as f:
        f.seek((vaddr >> 12) * 8)
        e = struct.unpack('Q', f.read(8))[0]
    return (e & ((1 << 55) - 1)) << 12 if e & (1 << 63) else 0


base_r14 = 0x117a8a000
print(f'R14 报告物理基址: {base_r14:#x}')
ok = bad = 0
for k in [0, 1, 5, 8, 10, 22, 32, 64, 128, 300, 700]:
    off = 0x16180 + k * 0x20000
    page_off = off & ~0xFFF
    m = mmap.mmap(fd, 4096, flags=mmap.MAP_SHARED,
                  prot=mmap.PROT_READ | mmap.PROT_WRITE, offset=page_off)
    va = ctypes.addressof(ctypes.c_char.from_buffer(m)) + (off & 0xFFF)
    pa = v2p(va)
    set_idx = (pa >> 6) & 0x7FF
    exp_pa = base_r14 + off
    exp_set = (exp_pa >> 6) & 0x7FF
    if set_idx == 6:
        ok += 1
        print(f'k={k:>3} off={off:#x}: set_index={set_idx} [OK]')
    else:
        bad += 1
        print(f'k={k:>3} off={off:#x}: set_index={set_idx} (连续假设={exp_set}) [MISMATCH!]')
    m.close()
print(f'\n结果: 正确 {ok}, 错误 {bad}')
