#!/usr/bin/env python3
"""DMA hotspot measurement of the verified reload_refresh attacks.

Probes, from the PCIe board:
  target : libT.cT[1350]                       (1 line)
  ev     : the 20 PMU-verified eviction lines  (same slice,set as target)
  flush  : 8 of the 32 L1/L2-flush lines
  cold   : 3 cold libc lines (per-round baseline)

Attacks run on socket 1 (victim CPU15, attacker CPU14), matching the verified
setup.  Data lands in data/sc2_<attack>_<rep>.csv.
"""
import ctypes, os, signal, struct, subprocess, sys, time
from pathlib import Path

import paramiko

RR = Path('/home/riscv/nanoBench/reload_refresh')
TDIR = Path('/tmp/opencode')
BASE = Path('/home/riscv/paper/20250916-dma/upload')
IMG = Path('/mnt/hugetlbfs/evset.img')
SIZE = 128 << 20
DUR = float(os.environ.get('SC_DUR', '8'))
VICTIM_CPU = os.environ.get('SC_VICTIM_CPU', '15')
ATK_CPU = os.environ.get('SC_ATK_CPU', '14')
PREFIX = os.environ.get('SERIES_PREFIX', 'sc2')
TARGET_IDX = 1350
NREP = int(os.environ.get('SC_REPS', '1'))
START = int(os.environ.get('SC_REP_START', '1'))
COLD_OFFS = [0x106050, 0x15faa0, 0x14a370]


def pagemap_pa(pid, va):
    with open(f'/proc/{pid}/pagemap', 'rb') as f:
        f.seek((va >> 12) * 8)
        d = f.read(8)
    if len(d) < 8:
        return None
    e = struct.unpack('<Q', d)[0]
    if not (e >> 63):
        return None
    pfn = e & ((1 << 55) - 1)
    return None if pfn == 0 else ((pfn << 12) | (va & 0xFFF))


def maps_of(pid):
    out = []
    for line in open(f'/proc/{pid}/maps'):
        p = line.split()
        a, b = [int(x, 16) for x in p[0].split('-')]
        out.append((a, b, p[1], int(p[2], 16), p[-1] if len(p) >= 6 else ''))
    return out


class Image:
    """MAP_SHARED view of the hugepage image, used to resolve offsets -> PA."""
    def __init__(self):
        fd = os.open(IMG, os.O_RDWR)
        libc = ctypes.CDLL('libc.so.6', use_errno=True)
        libc.mmap.restype = ctypes.c_void_p
        libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_long]
        self.addr = libc.mmap(None, SIZE, 3, 0x01, fd, 0)
        if self.addr in (None, ctypes.c_void_p(-1).value):
            raise SystemExit('image mmap failed')
        ctypes.memset(ctypes.c_void_p(self.addr), 0x5a, SIZE)   # fault every page in
        os.close(fd)

    def pa(self, off):
        return pagemap_pa(os.getpid(), self.addr + off)


def target_pa():
    lib = ctypes.CDLL(str(RR / 'libT.so'))
    base = None
    for line in open('/proc/self/maps'):
        p = line.split()
        if p[-1].endswith('/libT.so') and p[2] == '00000000':
            base = int(p[0].split('-')[0], 16)
            break
    if base is None:
        raise SystemExit('libT not mapped')
    off = None
    for l in subprocess.check_output(['nm', '-D', str(RR / 'libT.so')], text=True).splitlines():
        if l.endswith(' cT'):
            off = int(l.split()[0], 16)
    va = base + off + TARGET_IDX * 4
    arr = (ctypes.c_uint32 * (TARGET_IDX + 1)).from_address(va)
    _ = arr[TARGET_IDX]
    return pagemap_pa(os.getpid(), va)


def libc_cold_vas(pid):
    out = []
    m = maps_of(pid)
    libc = None
    for a, b, perms, off, path in m:
        if 'libc-2.31.so' in path and 'x' in perms:
            libc = a - off
            break
    if libc is None:
        return out
    for o in COLD_OFFS:
        va = libc + o
        for a, b, perms, off, path in m:
            if 'libc-2.31.so' in path and off <= o < off + (b - a):
                va = a + (o - off)
                break
        out.append(va)
    return out


def kill_all():
    for name in ('sender_sync', 'attack_sync', 'example_code_sync', 'sc_benign_client.py'):
        subprocess.run(['sudo', '-n', 'pkill', '-f', name], capture_output=True)
    time.sleep(0.4)


def one(attack, rep, img):
    kill_all()
    dumps = TDIR / f'sc2dump_{attack}_{rep}.txt'
    if dumps.exists():
        dumps.unlink()

    env = dict(os.environ, LD_LIBRARY_PATH=str(RR))
    victim = subprocess.Popen(['taskset', '-c', VICTIM_CPU, str(RR / 'sender_sync'),
                               '127.0.0.1', str(TARGET_IDX)], cwd=str(RR), env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=True)
    time.sleep(1.0)

    atk = cli = None
    if attack == 'fr':
        atk = subprocess.Popen(['taskset', '-c', ATK_CPU, str(RR / 'example_code_sync'),
                                '127.0.0.1', str(TARGET_IDX), '-fr', '400000'],
                               cwd=str(RR), env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    elif attack in ('pph', 'pp', 'rr'):
        log = open(TDIR / f'sc2_atk_{attack}_{rep}.txt', 'w')
        atk = subprocess.Popen(['taskset', '-c', ATK_CPU, str(RR / 'attack_sync'), attack,
                                'evset_offsets.txt', 'flush_offsets.txt', '400000', ATK_CPU],
                               cwd=str(RR), env=env, stdout=log, stderr=subprocess.DEVNULL,
                               start_new_session=True)
    elif attack == 'benign':
        cli = subprocess.Popen(['python3', str(TDIR / 'sc_benign_client.py'), '127.0.0.1',
                                '10000', str(DUR + 8)], stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL, start_new_session=True)
    elif attack == 'none':
        pass
    else:
        raise SystemExit(f'unknown attack {attack}')

    time.sleep(2.0)

    # ---- probe list -------------------------------------------------------
    lines = []
    tpa = img and None
    tp = target_pa()
    lines.append(('target', 'target', tp))

    ev_off = [int(x, 16) for x in (RR / 'evset_offsets.txt').read_text().split()]
    for i, o in enumerate(ev_off):
        lines.append((f'ev_{i:02d}', 'evset', img.pa(o)))

    fl_off = [int(x, 16) for x in (RR / 'flush_offsets.txt').read_text().split()]
    step = max(1, len(fl_off) // 8)
    for i, o in enumerate(fl_off[::step][:8]):
        lines.append((f'fl_{i:02d}', 'flushset', img.pa(o)))

    for i, va in enumerate(libc_cold_vas(victim.pid)):
        lines.append((f'cold_{i}', 'cold_code', pagemap_pa(victim.pid, va)))

    body = [f'{lbl},{cls},{pa:#x}' for lbl, cls, pa in lines if pa is not None]
    tf = TDIR / f'targets_sc2_{attack}_{rep}.txt'
    tf.write_text('\n'.join(body) + '\n')

    sftp = SSH.open_sftp()
    sftp.put(str(TDIR / 'probe_series2.py'), '/tmp/probe_series2.py')
    sftp.put(str(tf), f'/tmp/targets_sc2_{attack}_{rep}.txt')
    cmd = f'python3 /tmp/probe_series2.py /tmp/targets_sc2_{attack}_{rep}.txt {DUR}'
    _in, stdout, _err = SSH.exec_command(cmd, timeout=int(DUR) + 90)
    header = stdout.readline()
    data = header + stdout.read().decode()
    (BASE / f'data/{PREFIX}_{attack}_{rep}.csv').write_text(data)
    sftp.close()

    kill_all()
    print(f'{attack} rep{rep}: rows {len(data.splitlines())-1} probes {len(body)}', flush=True)


SSH = paramiko.SSHClient()
SSH.set_missing_host_key_policy(paramiko.AutoAddPolicy())
SSH.connect('166.111.238.97', username='uisrc', password='root', timeout=10)

if __name__ == '__main__':
    attacks = sys.argv[1:] or ['none', 'benign', 'fr', 'pph', 'rr']
    img = Image()
    print(f'target PA={target_pa():#x}', flush=True)
    for a in attacks:
        for r in range(START, START + NREP):
            one(a, r, img)
    SSH.close()
