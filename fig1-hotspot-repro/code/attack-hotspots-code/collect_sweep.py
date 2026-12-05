#!/usr/bin/env python3
"""Scan the whole 128 MB image before / during / after the set-reduction step.

phases:
  none    : idle (baseline)
  build   : build_evset.py started 0.5 s into the probe window (the reduction)
  attack  : attack_sync pph steady state

Probe set = 256-point grid over the image (one line per 512 KB)
          + the 80 lines that share (slice,set) with the target
          + 4 cold libc lines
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
VICTIM_CPU = '15'
ATK_CPU = '14'
GRID = int(os.environ.get('SWEEP_GRID', '256'))
PREFIX = os.environ.get('SERIES_PREFIX', 'sc5')


def pa_of(pid, va):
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


class Image:
    def __init__(self):
        fd = os.open(IMG, os.O_RDWR)
        libc = ctypes.CDLL('libc.so.6', use_errno=True)
        libc.mmap.restype = ctypes.c_void_p
        libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
                              ctypes.c_int, ctypes.c_int, ctypes.c_long]
        self.addr = libc.mmap(None, SIZE, 3, 0x01, fd, 0)
        if self.addr in (None, ctypes.c_void_p(-1).value):
            raise SystemExit('mmap failed')
        ctypes.memset(ctypes.c_void_p(self.addr), 0x5a, SIZE)
        os.close(fd)

    def pa(self, off):
        return pa_of(os.getpid(), self.addr + off)


def cold_pas(pid):
    out = []
    maps = []
    for line in open(f'/proc/{pid}/maps'):
        p = line.split()
        a, b = [int(x, 16) for x in p[0].split('-')]
        maps.append((a, b, p[1], int(p[2], 16), p[-1] if len(p) >= 6 else ''))
    libc = None
    for a, b, perms, off, path in maps:
        if 'libc-2.31.so' in path and 'x' in perms:
            libc = a - off
            break
    if libc is None:
        return out
    for o in (0x106050, 0x15faa0, 0x14a370, 0x0b0000):
        va = libc + o
        for a, b, perms, off, path in maps:
            if 'libc-2.31.so' in path and off <= o < off + (b - a):
                va = a + (o - off)
                break
        p = pa_of(pid, va)
        if p is not None:
            out.append(p)
    return out


def killall():
    for n in ('sender_sync', 'attack_sync', 'example_code_sync'):
        subprocess.run(['sudo', '-n', 'pkill', '-x', n], capture_output=True)
    time.sleep(0.4)


def one(phase, rep, img):
    killall()
    env = dict(os.environ, LD_LIBRARY_PATH=str(RR))
    v = subprocess.Popen(['taskset', '-c', VICTIM_CPU, str(RR / 'sender_sync'),
                          '127.0.0.1', '1350'], cwd=str(RR), env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    time.sleep(0.8)

    atk = None
    if phase == 'attack':
        log = open(TDIR / f'sc5_atk_{rep}.txt', 'w')
        atk = subprocess.Popen(['taskset', '-c', ATK_CPU, str(RR / 'attack_sync'), 'pph',
                                'evset_offsets.txt', 'flush_offsets.txt', '400000', ATK_CPU],
                               cwd=str(RR), env=env, stdout=log,
                               stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(2.0)

    lines = []
    step = SIZE // GRID
    for i in range(GRID):
        pa = img.pa(i * step + 0x40)
        if pa is not None:
            lines.append((f'g{i:03d}', 'grid', pa))
    for i, off in enumerate(int(x, 16) for x in (RR / 'cands_offsets.txt').read_text().split()):
        pa = img.pa(off)
        if pa is not None:
            lines.append((f's{i:02d}', 'set', pa))
    for i, pa in enumerate(cold_pas(v.pid)):
        lines.append((f'cold_{i}', 'cold', pa))

    body = [f'{l},{c},{p:#x}' for l, c, p in lines if p is not None]
    tf = TDIR / f'targets_sc5_{phase}_{rep}.txt'
    tf.write_text('\n'.join(body) + '\n')

    sftp = SSH.open_sftp()
    sftp.put(str(TDIR / 'probe_series2.py'), '/tmp/probe_series2.py')
    sftp.put(str(tf), f'/tmp/targets_sc5_{phase}_{rep}.txt')
    cmd = f'python3 /tmp/probe_series2.py /tmp/targets_sc5_{phase}_{rep}.txt {DUR}'
    _i, so, _e = SSH.exec_command(cmd, timeout=int(DUR) + 120)
    hdr = so.readline()

    if phase == 'build':
        time.sleep(0.5)
        print('  launching build_evset.py', flush=True)
        subprocess.Popen(['sudo', '-n', 'python3', 'build_evset.py'], cwd=str(RR),
                         stdout=open(TDIR / f'sc5_build_{rep}.log', 'w'),
                         stderr=subprocess.STDOUT, start_new_session=True)

    data = hdr + so.read().decode()
    (BASE / f'data/{PREFIX}_{phase}_{rep}.csv').write_text(data)
    sftp.close()
    killall()
    print(f'{phase} rep{rep}: rows {len(data.splitlines())-1} probes {len(body)}', flush=True)


SSH = paramiko.SSHClient()
SSH.set_missing_host_key_policy(paramiko.AutoAddPolicy())
SSH.connect('166.111.238.97', username='uisrc', password='root', timeout=10)

if __name__ == '__main__':
    phases = sys.argv[1:] or ['none', 'build', 'attack']
    img = Image()
    for ph in phases:
        one(ph, 1, img)
    SSH.close()
