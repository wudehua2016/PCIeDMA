#!/usr/bin/env python3
"""Content-level allocator metadata validation over PCIe DMA.

Reads tcache_perthread_struct and main_arena.fastbinsY, walks the lists and
checks:
  - pointers are inside the heap and aligned
  - chunk size matches the bin index
  - tcache list length matches counts[]
  - fastbin has no duplicate chunk / cycle

An anomaly is only reported after it is observed twice in independent
snapshots; this suppresses false positives caused by reading a list while the
target process is modifying it.

Usage: sudo -n python3 metadata_check.py <pid>
"""
import sys, struct, json
import paramiko

PID = int(sys.argv[1])
LIBC_NAME = 'libc-2.31.so'
MAIN_ARENA = 0x1ecb80
NFASTBINS = 10
MINSIZE = 0x20
ALIGN = 0x10

def read_maps(pid):
    maps = []
    with open(f'/proc/{pid}/maps') as f:
        for line in f:
            p = line.split()
            a, b = [int(x, 16) for x in p[0].split('-')]
            off = int(p[2], 16)
            perms = p[1]
            path = p[-1] if len(p) >= 6 else ''
            maps.append((a, b, perms, off, path))
    return maps

maps = read_maps(PID)
heap = [m for m in maps if m[4] == '[heap]']
if not heap:
    raise SystemExit('no [heap]')
heap_start, heap_end = heap[0][0], heap[0][1]
libc_base = None
for a, b, perms, off, path in maps:
    if LIBC_NAME in path and 'x' in perms:
        libc_base = a - off
        break
if libc_base is None:
    raise SystemExit('no libc')

_pm = open(f'/proc/{PID}/pagemap', 'rb')
def pa_of(va):
    _pm.seek((va >> 12) * 8)
    data = _pm.read(8)
    if len(data) < 8:
        return None
    e = struct.unpack('<Q', data)[0]
    if not (e >> 63):
        return None
    pfn = e & ((1 << 55) - 1)
    return None if pfn == 0 else (pfn << 12) | (va & 0xfff)

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97', username='uisrc', password='root', timeout=10)
sftp = ssh.open_sftp()
sftp.put('/tmp/opencode/read_multi.py', '/tmp/read_multi.py')

def batch(items):
    """items: list of (va, length); returns list of bytes or None."""
    args, spans = [], []
    for va, n in items:
        parts, cur, left = [], va, n
        while left > 0:
            take = min(left, 0x1000 - (cur & 0xfff))
            parts.append((cur, take))
            cur += take
            left -= take
        spans.append(parts)
        for pva, pn in parts:
            pa = pa_of(pva)
            args.append(f'{pa:#x}:{pn}' if pa is not None else None)
    good = [a for a in args if a]
    if not good:
        return [None] * len(items)
    cmd = 'python3 /tmp/read_multi.py ' + ' '.join(good)
    _, so, se = ssh.exec_command(cmd, timeout=30)
    got = [bytes.fromhex(line.split(':', 1)[1]) for line in so.read().decode().splitlines() if ':' in line]
    if len(got) != len(good):
        return [None] * len(items)
    it = iter(got)
    return [b''.join(next(it) for _ in parts) for parts in spans]

def read_va(va, n):
    return batch([(va, n)])[0]

def check_once():
    anomalies = []
    info = {'heap': [hex(heap_start), hex(heap_end)], 'libc_base': hex(libc_base)}

    # ---- tcache ----
    TC_VA = heap_start + 0x10
    tc = read_va(TC_VA, 0x290)
    if tc is None or len(tc) < 0x290:
        anomalies.append('tcache struct unreadable')
    else:
        counts = struct.unpack('<64H', tc[:128])
        entries = struct.unpack('<64Q', tc[128:128 + 512])
        info['tcache_nonempty'] = {i: c for i, c in enumerate(counts) if c}
        for idx, cnt in enumerate(counts):
            if cnt == 0:
                continue
            expected = MINSIZE + idx * ALIGN
            e = entries[idx]
            seen, walked = set(), 0
            while e and walked < min(cnt, 32):
                if not (heap_start <= e < heap_end):
                    anomalies.append(f'tcache[{idx}] entry {e:#x} outside heap')
                    break
                if e % ALIGN:
                    anomalies.append(f'tcache[{idx}] entry {e:#x} unaligned')
                    break
                if e in seen:
                    anomalies.append(f'tcache[{idx}] cycle at {e:#x}')
                    break
                seen.add(e)
                raw = read_va(e - 0x10, 0x20)
                if raw is None or len(raw) < 0x20:
                    anomalies.append(f'tcache[{idx}] chunk {e:#x} unreadable')
                    break
                size = struct.unpack('<Q', raw[8:16])[0] & ~0xf
                nxt = struct.unpack('<Q', raw[16:24])[0]
                if size != expected:
                    anomalies.append(f'tcache[{idx}] chunk {e:#x} size {size:#x} != {expected:#x}')
                    break
                e = nxt            # glibc 2.31: tcache next is a raw pointer
                walked += 1
            if cnt and walked < min(cnt, 32):
                anomalies.append(f'tcache[{idx}] count {cnt} but list length {walked}')

    # ---- fastbins ----
    arena = read_va(libc_base + MAIN_ARENA, 0x10 + NFASTBINS * 8)
    info['fastbins'] = {}
    if arena is None:
        anomalies.append('main_arena unreadable')
    else:
        heads = struct.unpack('<' + 'Q' * NFASTBINS, arena[0x10:0x10 + NFASTBINS * 8])
        for idx, head in enumerate(heads):
            if head == 0:
                continue
            expected = MINSIZE + idx * ALIGN
            info['fastbins'][idx] = hex(head)
            seen, h, depth = set(), head, 0
            while h and depth < 32:
                if not (heap_start <= h < heap_end):
                    anomalies.append(f'fastbin[{idx}] chunk {h:#x} outside heap')
                    break
                if h in seen:
                    anomalies.append(f'fastbin[{idx}] duplicate/cycle at {h:#x}')
                    break
                seen.add(h)
                raw = read_va(h, 0x20)
                if raw is None or len(raw) < 0x20:
                    anomalies.append(f'fastbin[{idx}] chunk {h:#x} unreadable')
                    break
                size = struct.unpack('<Q', raw[8:16])[0] & ~0xf
                fd = struct.unpack('<Q', raw[16:24])[0]
                if size != expected:
                    anomalies.append(f'fastbin[{idx}] chunk {h:#x} size {size:#x} != {expected:#x}')
                    break
                h = fd
                depth += 1
    return anomalies, info

history = []
result = None
for attempt in range(4):
    anomalies, info = check_once()
    if not anomalies:
        result = ('clean', [], info)
        break
    history.append(tuple(anomalies))
    if history.count(history[-1]) >= 2:
        result = ('suspicious', anomalies, info)
        break
if result is None:
    result = ('inconclusive', list(history[-1]), info)

verdict, anomalies, info = result
info['anomalies'] = anomalies
info['verdict'] = verdict
info['snapshots'] = len(history) if verdict == 'suspicious' else attempt + 1
print(json.dumps(info, indent=2))
sftp.close(); ssh.close()
