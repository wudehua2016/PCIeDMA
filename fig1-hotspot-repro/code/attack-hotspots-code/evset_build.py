#!/usr/bin/env python3
"""Build a VERIFIED minimal eviction set for a target line.

Uses the reverse-engineered Broadwell-EP slice hash (pmutest/slicehash/reverse):
    set   = (PA >> 6) & 0x7FF          (11 bits, 2048 sets/slice)
    slice = 12-chain model (model_v2.json)

Target = libT.so : cT[1350]  (the same line sender_sync/example_code use).

Output: /mnt/hugetlbfs/evset.img (MAP_SHARED, so the physical pages are identical
in every process) plus data/evset_offsets.txt with 20 byte offsets.
"""
import ctypes, json, os, struct, subprocess, sys
from pathlib import Path

sys.path.insert(0, '/home/riscv/nanoBench/pmutest/slicehash/reverse')
import predict as P

RR = Path('/home/riscv/nanoBench/reload_refresh')
IMG = Path('/mnt/hugetlbfs/evset.img')
OUT = Path('/home/riscv/paper/20250916-dma/upload/data/evset_offsets.txt')
SIZE = 128 * 1024 * 1024          # 128 MB of hugepages
NEED = 20                          # one full LLC set
TARGET_IDX = 1350

e_b, phi_b, H = P.load()


def pagemap_pfn(pid, va):
    with open(f'/proc/{pid}/pagemap', 'rb') as f:
        f.seek((va >> 12) * 8)
        d = f.read(8)
    if len(d) < 8:
        return None
    e = struct.unpack('<Q', d)[0]
    if not (e >> 63):
        return None
    pfn = e & ((1 << 55) - 1)
    return None if pfn == 0 else pfn


def main():
    # 1. map libT.so in this process to learn the target's physical address
    lib = ctypes.CDLL(str(RR / 'libT.so'))
    base = None
    for line in open('/proc/self/maps'):
        p = line.split()
        if p[-1].endswith('/libT.so') and p[2] == '00000000':
            base = int(p[0].split('-')[0], 16)
            break
    if base is None:
        raise SystemExit('libT.so not mapped')
    off = None
    for l in subprocess.check_output(['nm', '-D', str(RR / 'libT.so')], text=True).splitlines():
        if l.endswith(' cT'):
            off = int(l.split()[0], 16)
    target_va = base + off + TARGET_IDX * 4
    # fault the page in: cT is const, only the touched pages are resident
    _arr = (ctypes.c_uint32 * (TARGET_IDX + 1)).from_address(target_va)
    _ = _arr[TARGET_IDX]
    pfn = pagemap_pfn(os.getpid(), target_va)
    if pfn is None:
        raise SystemExit('target page not present')
    target_pa = (pfn << 12) | (target_va & 0xFFF)
    t_set = (target_pa >> 6) & 0x7FF
    t_slice = P.slice_of(target_pa, e_b, phi_b, H)
    print(f'target VA={target_va:#x} PA={target_pa:#x} set={t_set} slice={t_slice}')

    # 2. reserve and map the hugepage image
    if not IMG.exists() or IMG.stat().st_size != SIZE:
        IMG.unlink(missing_ok=True)
        with open(IMG, 'wb') as f:
            f.truncate(SIZE)
    fd = os.open(IMG, os.O_RDWR)
    addr = 0
    libc = ctypes.CDLL('libc.so.6', use_errno=True)
    libc.mmap.restype = ctypes.c_void_p
    libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                          ctypes.c_int, ctypes.c_int, ctypes.c_long]
    buf = libc.mmap(None, SIZE, 3, 0x01, fd, 0)      # PROT_RW, MAP_SHARED
    if buf in (None, ctypes.c_void_p(-1).value):
        raise SystemExit(f'mmap failed: {os.strerror(ctypes.get_errno())}')
    ctypes.memset(ctypes.c_void_p(buf), 0x5a, SIZE)  # fault every page in
    print(f'mapped {SIZE//(1<<20)} MB at {buf:#x}')

    # 3. scan every 64B line; keep those in the target's (slice,set)
    found = []
    for page in range(0, SIZE, 0x1000):
        pfn = pagemap_pfn(os.getpid(), buf + page)
        if pfn is None:
            continue
        pa_page = pfn << 12
        for l in range(0, 0x1000, 0x40):
            pa = pa_page | l
            if ((pa >> 6) & 0x7FF) != t_set:
                continue
            if P.slice_of(pa, e_b, phi_b, H) != t_slice:
                continue
            found.append(page + l)
            if len(found) >= NEED:
                break
        if len(found) >= NEED:
            break
    if len(found) < NEED:
        raise SystemExit(f'only found {len(found)} matching lines in {SIZE>>20} MB')

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text('\n'.join(hex(o) for o in found) + '\n')
    print(f'wrote {len(found)} offsets -> {OUT}')
    print('  first 4:', [hex(o) for o in found[:4]])


if __name__ == '__main__':
    main()
