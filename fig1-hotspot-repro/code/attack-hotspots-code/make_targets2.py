#!/usr/bin/env python3
"""Map a target process' libc functions / heap chunks / cold buffers to physical
addresses and emit a target list for the board-side time-series sampler.

Output format:  label,class,pa
  class: code | cold_code | data | cold_data
"""
import sys, struct, os

pid = int(sys.argv[1])
addrfile = sys.argv[2] if len(sys.argv) > 2 else None
out = sys.argv[3] if len(sys.argv) > 3 else '/tmp/opencode/targets.txt'

LIBC_NAME = 'libc-2.31.so'
# offsets and sizes from the matching .debug file (nm -S)
FUNCS = {
    'malloc':      (0x09a0e0, 0x305, 'code'),
    'int_malloc':  (0x097a70, 0xec2, 'code'),
    'free':        (0x09a6d0, 0x109, 'code'),
    'int_free':    (0x096840, 0x9bd, 'code'),
    'consolidate': (0x095980, 0x158, 'code'),
    'calloc':      (0x09bb10, 0x395, 'code'),
    # semantically cold code: not used by malloc/free how2heap cases
    'cold_gai':    (0x106050, 0xcc9, 'cold_code'),
    'cold_dlopen': (0x15faa0, 0x049, 'cold_code'),
    'cold_crypt':  (0x14a370, 0x120, 'cold_code'),
}

def read_maps(pid):
    maps = []
    with open(f'/proc/{pid}/maps') as f:
        for line in f:
            p = line.split()
            rng = p[0]; perms = p[1]; off = int(p[2], 16)
            path = p[-1] if len(p) >= 6 else ''
            a, b = [int(x, 16) for x in rng.split('-')]
            maps.append((a, b, perms, off, path))
    return maps

def find_libc_base(maps):
    # first executable mapping of libc, used as the base for symbol offsets
    for a, b, perms, off, path in maps:
        if LIBC_NAME in path and 'x' in perms:
            return a - off
    for a, b, perms, off, path in maps:
        if LIBC_NAME in path:
            return a - off
    raise SystemExit('libc mapping not found')

def va_of_symbol(maps, libc_base, sym_off):
    """Convert a symbol's ELF virtual address to the process VA, honouring the
    file offset of the mapping that actually contains it."""
    for a, b, perms, off, path in maps:
        if LIBC_NAME not in path:
            continue
        if off <= sym_off < off + (b - a):
            return a + (sym_off - off)
    return libc_base + sym_off

class PAMap:
    def __init__(self, pid):
        self.pid = pid
        self.f = open(f'/proc/{pid}/pagemap', 'rb')
        self.cache = {}
    def pa(self, va):
        page = va >> 12
        if page in self.cache:
            pfn = self.cache[page]
            return None if pfn is None else ((pfn << 12) | (va & 0xfff))
        self.f.seek(page * 8)
        data = self.f.read(8)
        if len(data) < 8:
            self.cache[page] = None
            return None
        e = struct.unpack('<Q', data)[0]
        if not (e & (1 << 63)):
            self.cache[page] = None
            return None
        pfn = e & ((1 << 55) - 1)
        if pfn == 0:
            self.cache[page] = None
            return None
        self.cache[page] = pfn
        return (pfn << 12) | (va & 0xfff)

maps = read_maps(pid)
libc_base = find_libc_base(maps)
pa_map = PAMap(pid)

entries = []           # (label, cls, va)
for name, (off, size, cls) in FUNCS.items():
    va0 = va_of_symbol(maps, libc_base, off)
    entries.append((name, cls, va0))

# addresses exported by the workload
if addrfile:
    role_count = {}
    with open(addrfile) as f:
        for line in f:
            line = line.strip()
            if not line or ',' not in line:
                continue
            role, vas = line.split(',', 1)
            va = int(vas, 16)
            n = role_count.get(role, 0)
            role_count[role] = n + 1
            cls = 'cold_data' if role in ('coldbuf', 'colddata') else ('code' if role == 'bin' else 'data')
            entries.append((f'{role}{n}', cls, va))

# optional: monitor the largest anonymous rw mapping as an out-of-heap target
if os.environ.get('ADD_ANON_TARGET'):
    heaps = [(a, b) for a, b, p, o, path in maps if path == '[heap]']
    cands = []
    for a, b, perms, off, path in maps:
        if 'rw-p' in perms and not path and (b - a) >= (1 << 20):
            if any(ha <= a < hb for ha, hb in heaps):
                continue
            cands.append((b - a, a))
    if cands:
        _, a = max(cands)
        entries.append(('target0', 'data', a + 0x1000))

# text page of the target binary (private to this binary, not a shared lib)
try:
    exe = os.readlink(f'/proc/{pid}/exe')
    for a, b, perms, off, path in maps:
        if 'x' in perms and (path == exe or path.startswith(exe)):
            nlines = int(os.environ.get('BIN_LINES', '2'))
            if nlines == 2:
                entries.append(('bin_text0', 'code', a + 0x100))
                entries.append(('bin_text1', 'code', a + 0x800))
            else:
                for i in range(nlines):
                    entries.append((f'bin_text{i}', 'code', a + i * 0x80))
            break
except OSError:
    pass

seen = set()
lines = []
for label, cls, va in entries:
    pa = pa_map.pa(va)
    if pa is None:
        continue
    key = (label, pa)
    if key in seen:
        continue
    seen.add(key)
    lines.append(f'{label},{cls},{pa:#x}')

with open(out, 'w') as f:
    f.write('\n'.join(lines) + '\n')
print(f'libc_base={libc_base:#x} targets={len(lines)}')
for l in lines:
    print(l)
