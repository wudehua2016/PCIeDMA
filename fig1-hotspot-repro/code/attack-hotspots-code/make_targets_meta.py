#!/usr/bin/env python3
"""Oracle-free probe list: derive allocator metadata addresses from /proc only.

No workload cooperation.  Everything comes from
  * /proc/<pid>/maps        (libc base, [heap] base)
  * /proc/<pid>/pagemap     (VA -> PA)
  * /proc/<pid>/mem         (a few pointer reads to VERIFY the derivation)

main_arena lives at a fixed offset in libc's .data; tcache_perthread_struct is
the first chunk of the main heap; the top chunk pointer is read out of
main_arena.  If the offsets are wrong the verification below fails loudly.

Output: label,class,pa
"""
import os, struct, sys

pid = int(sys.argv[1])
out = sys.argv[2] if len(sys.argv) > 2 else '/tmp/opencode/targets_meta.txt'

LIBC_NAME = 'libc-2.31.so'
MAIN_ARENA_OFF = 0x1ecb80          # glibc 2.31 (Ubuntu 20.04), verified by scan below
MALLOC_OFF = 0x09a0e0              # from the matching .debug file
FUNCS = {
    'malloc':     (0x09a0e0, 0x305, 'code'),
    'int_malloc': (0x097a70, 0xec2, 'code'),
    'free':       (0x09a6d0, 0x109, 'code'),
    'int_free':   (0x096840, 0x9bd, 'code'),
    'cold_gai':   (0x106050, 0xcc9, 'cold_code'),
    'cold_dlopen':(0x15faa0, 0x049, 'cold_code'),
    'cold_crypt': (0x14a370, 0x120, 'cold_code'),
}
# struct malloc_state
OFF_FASTBINS = 0x10     # mfastbinptr fastbinsY[10]
OFF_TOP = 0x60
OFF_LASTREM = 0x68
OFF_BINS = 0x70         # bins[NBINS*2-2]

def read_maps(pid):
    maps = []
    for line in open(f'/proc/{pid}/maps'):
        p = line.split()
        rng, perms, off = p[0], p[1], int(p[2], 16)
        path = p[-1] if len(p) >= 6 else ''
        a, b = [int(x, 16) for x in rng.split('-')]
        maps.append((a, b, perms, off, path))
    return maps

class Mem:
    def __init__(self, pid):
        self.fd = os.open(f'/proc/{pid}/mem', os.O_RDONLY)
    def u64(self, va):
        try:
            d = os.pread(self.fd, 8, va)
        except OSError:
            return None
        return struct.unpack('<Q', d)[0] if len(d) == 8 else None

class PAMap:
    def __init__(self, pid):
        self.f = open(f'/proc/{pid}/pagemap', 'rb')
        self.cache = {}
    def pa(self, va):
        page = va >> 12
        if page in self.cache:
            pfn = self.cache[page]
            return None if pfn is None else ((pfn << 12) | (va & 0xfff))
        self.f.seek(page * 8)
        d = self.f.read(8)
        if len(d) < 8:
            self.cache[page] = None; return None
        e = struct.unpack('<Q', d)[0]
        if not (e & (1 << 63)):
            self.cache[page] = None; return None
        pfn = e & ((1 << 55) - 1)
        if pfn == 0:
            self.cache[page] = None; return None
        self.cache[page] = pfn
        return (pfn << 12) | (va & 0xfff)

maps = read_maps(pid)
mem = Mem(pid)

libc_base = None
for a, b, perms, off, path in maps:
    if LIBC_NAME in path and 'x' in perms:
        libc_base = a - off
        break
if libc_base is None:
    raise SystemExit('libc not mapped')

heap_base = None
for a, b, perms, off, path in maps:
    if path == '[heap]':
        heap_base = a
        break

NO_HEAP = heap_base is None
if NO_HEAP:
    print('# no [heap] mapping: allocator metadata skipped', file=sys.stderr)

def in_heap(x):
    return heap_base is not None and heap_base <= x < heap_base + (1 << 32)

arena = None
top_chunk = None
if not NO_HEAP:
    arena = libc_base + MAIN_ARENA_OFF
    top_chunk = mem.u64(arena + OFF_TOP)

# --- fallback: locate main_arena by scanning libc's rw segment -------------
def locate_arena():
    for a, b, perms, off, path in maps:
        if LIBC_NAME not in path or 'r' not in perms or 'x' in perms:
            continue
        try:
            buf = os.pread(mem.fd, b - a, a)
        except OSError:
            continue
        if len(buf) < b - a:
            continue
        for o in range(0, len(buf) - 0x890, 8):
            t = struct.unpack_from('<Q', buf, o + 0x60)[0]
            if not in_heap(t):
                continue
            fast = [struct.unpack_from('<Q', buf, o + 0x10 + 8 * i)[0] for i in range(10)]
            if not all(v == 0 or in_heap(v) for v in fast):
                continue
            sysm = struct.unpack_from('<Q', buf, o + 0x888)[0]
            if not (0x1000 <= sysm <= 0x1000000):
                continue
            return a + o, t, sysm
    return None, None, None

tcache = None
if not NO_HEAP:
    if top_chunk is None or not in_heap(top_chunk):
        found, t, sysm = locate_arena()
        if found is None:
            raise SystemExit('main_arena not found')
        print(f'# main_arena re-located by scan: off={found - libc_base:#x} system_mem={sysm:#x}',
              file=sys.stderr)
        arena, top_chunk = found, t

    if top_chunk is None:
        raise SystemExit('cannot read main_arena; offset is wrong')

    ok = in_heap(top_chunk)
    fast = [mem.u64(arena + OFF_FASTBINS + 8 * i) for i in range(10)]
    fast_ok = all(v == 0 or in_heap(v) for v in fast if v is not None)
    tcache = heap_base + 0x10
    counts = []
    for i in range(0, 64, 2):
        try:
            d = os.pread(mem.fd, 4, tcache + i * 2)
        except OSError:
            d = b''
        if len(d) == 4:
            counts += list(struct.unpack('<HH', d))
    tcache_ok = bool(counts) and all(c <= 7 for c in counts)

    print(f'# libc_base={libc_base:#x} main_arena={arena:#x} heap={heap_base:#x} '
          f'tcache={tcache:#x}', file=sys.stderr)
    print(f'# verify: arena.top={top_chunk:#x} in_heap={ok} '
          f'fastbins_ok={fast_ok} tcache_ok={tcache_ok} counts[:4]={counts[:4]}',
          file=sys.stderr)
    if not (ok and fast_ok and tcache_ok):
        raise SystemExit('derivation failed verification')

pa_map = PAMap(pid)

def va_of_symbol(sym_off):
    for a, b, perms, off, path in maps:
        if LIBC_NAME not in path:
            continue
        if off <= sym_off < off + (b - a):
            return a + (sym_off - off)
    return libc_base + sym_off

entries = []   # (label, class, va)

for name, (off, size, cls) in FUNCS.items():
    entries.append((name, cls, va_of_symbol(off)))

# allocator metadata: no workload help needed
if not NO_HEAP:
    for i in range(10):
        entries.append((f'afast{i}', 'arena_fastbin', arena + OFF_FASTBINS + 8 * i))
    entries.append(('atop', 'arena_top', arena + OFF_TOP))
    entries.append(('alastrem', 'arena_lastrem', arena + OFF_LASTREM))
    for i in range(4):
        entries.append((f'abin{i}', 'arena_bin', arena + OFF_BINS + 8 * i))

    # tcache_perthread_struct : counts[64] then entries[64]
    for i, off in enumerate((0x10, 0x30, 0x50, 0x70)):
        entries.append((f'tccnt{i}', 'tcache_counts', tcache + off))
    entries.append(('tccnt_hi', 'tcache_counts', tcache + 0x80))
    for i, off in enumerate((0x90, 0x98, 0xa0, 0xa8)):
        entries.append((f'tcent{i}', 'tcache_entries', tcache + off))

    # top chunk payload
    entries.append(('htop', 'heap_top', top_chunk + 0x10))

# executable text page of the target binary
try:
    exe = os.readlink(f'/proc/{pid}/exe')
    for a, b, perms, off, path in maps:
        if 'x' in perms and (path == exe or path.startswith(exe)):
            for i in range(2):
                entries.append((f'bin_text{i}', 'code', a + 0x100 + i * 0x700))
            break
except OSError:
    pass

seen, lines = set(), []
for label, cls, va in entries:
    pa = pa_map.pa(va)
    if pa is None:
        continue
    if (label, pa) in seen:
        continue
    seen.add((label, pa))
    lines.append(f'{label},{cls},{pa:#x}')

open(out, 'w').write('\n'.join(lines) + '\n')
print(f'# wrote {len(lines)} probes -> {out}', file=sys.stderr)
