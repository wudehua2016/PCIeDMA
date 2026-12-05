#!/usr/bin/env python3
"""Measure LLC hotspot features of the reload_refresh attacks with PCIe DMA.

Runs the stock attack binaries (example_code_sync -fr/-pp/-fpp/-rr) against
sender_sync, then probes, from the board, the lines the attack actually uses:

  target : the shared line the victim/attacker contend on
  atk    : the attacker binary's text page (the tight loops)
  ev     : (P+P / R+R only) the eviction-set lines the attacker primes
  cold   : libc cold lines, used as the per-round baseline

The attack binaries are unmodified apart from an opt-in SC_DUMP=<path> export
of the addresses they already computed.
"""
import os, re, signal, struct, subprocess, sys, time
from pathlib import Path

import paramiko

RR = Path('/home/riscv/nanoBench/reload_refresh')
TDIR = Path('/tmp/opencode')
BASE = Path('/home/riscv/paper/20250916-dma/upload')
DUR = float(os.environ.get('SC_DUR', '8'))
VICTIM_CPU = os.environ.get('SC_VICTIM_CPU', '8')
ATK_CPU = os.environ.get('SC_ATK_CPU', '9')
TARGET_IDX = 1350
NSAMP = int(os.environ.get('SC_NSAMP', '120000'))
PREFIX = os.environ.get('SERIES_PREFIX', 'sc1')

COLD_OFFS = [0x106050, 0x15faa0, 0x14a370]   # cold libc code from make_targets2


def maps_of(pid):
    out = []
    for line in open(f'/proc/{pid}/maps'):
        p = line.split()
        a, b = [int(x, 16) for x in p[0].split('-')]
        out.append((a, b, p[1], int(p[2], 16), p[-1] if len(p) >= 6 else ''))
    return out


def pa_of(pid, va):
    pm = open(f'/proc/{pid}/pagemap', 'rb')
    try:
        pm.seek((va >> 12) * 8)
        d = pm.read(8)
        if len(d) < 8:
            return None
        e = struct.unpack('<Q', d)[0]
        if not (e >> 63):
            return None
        pfn = e & ((1 << 55) - 1)
        return None if pfn == 0 else ((pfn << 12) | (va & 0xfff))
    finally:
        pm.close()


def build_probes(dump_path, atk_pid, victim_pid):
    entries = []          # (label, class, va, pid)
    ev = []
    target = None
    for line in open(dump_path):
        k, v = line.strip().split(',')
        va = int(v, 16)
        if k == 'target':
            target = va
        elif k.startswith('ev'):
            ev.append(va)

    if target is not None:
        entries.append(('target', 'target', target, atk_pid))

    # attacker text page
    try:
        exe = os.readlink(f'/proc/{atk_pid}/exe')
        for a, b, perms, off, path in maps_of(atk_pid):
            if 'x' in perms and path.startswith(exe):
                entries.append(('atk_t0', 'code', a + 0x100, atk_pid))
                entries.append(('atk_t1', 'code', a + 0x800, atk_pid))
                break
    except OSError:
        pass

    # eviction set: 12 evenly spaced lines
    if ev:
        n = min(12, len(ev))
        for i in range(n):
            idx = int(i * (len(ev) - 1) / max(1, n - 1))
            entries.append((f'ev_{i:02d}', 'evset', ev[idx], atk_pid))

    # cold baseline from libc
    libc = None
    for a, b, perms, off, path in maps_of(atk_pid):
        if 'libc-2.31.so' in path and 'x' in perms:
            libc = a - off
            break
    if libc:
        for i, o in enumerate(COLD_OFFS):
            va = libc + o
            for a, b, perms, off, path in maps_of(atk_pid):
                if 'libc-2.31.so' in path and off <= o < off + (b - a):
                    va = a + (o - off)
                    break
            entries.append((f'cold_{i}', 'cold_code', va, atk_pid))

    lines, seen = [], set()
    for label, cls, va, pid in entries:
        pa = pa_of(pid, va)
        if pa is None:
            continue
        if (label, pa) in seen:
            continue
        seen.add((label, pa))
        lines.append(f'{label},{cls},{pa:#x}')
    return lines


def one(attack, rep):
    dumps = TDIR / f'scdump_{attack}_{rep}.txt'
    if dumps.exists():
        dumps.unlink()
    for f in RR.glob('test_*_sync.txt'):
        f.unlink()

    try:
        (Path('/mnt/hugetlbfs') / 'filehuge').unlink()
    except FileNotFoundError:
        pass
    except OSError:
        pass

    env = dict(os.environ, LD_LIBRARY_PATH=str(RR))
    victim = subprocess.Popen(['taskset', '-c', VICTIM_CPU, str(RR / 'sender_sync'), '127.0.0.1', str(TARGET_IDX)],
                              cwd=str(RR), env=env, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, start_new_session=True)
    time.sleep(1.0)

    if attack in ('none', 'benign'):
        atk = None
        atk_pid = victim.pid
        # make a dump-equivalent: ask libT for the target address via the victim
        # (sender_sync prints it); parse from /proc instead: use a helper below
    else:
        aenv = dict(env, SC_DUMP=str(dumps))
        alog = open(TDIR / f'sc_atk_{attack}_{rep}.log', 'w')
        atk = subprocess.Popen(['taskset', '-c', ATK_CPU, str(RR / 'example_code_sync'),
                                '127.0.0.1', str(TARGET_IDX), f'-{attack}', str(NSAMP)],
                               cwd=str(RR), env=aenv, stdout=alog,
                               stderr=subprocess.STDOUT, start_new_session=True)
        atk_pid = atk.pid
        ok = False
        for _ in range(600):
            if dumps.exists() and dumps.stat().st_size > 0:
                ok = True
                break
            if atk.poll() is not None:
                break
            time.sleep(0.1)
        if not ok:
            tail = (TDIR / f'sc_atk_{attack}_{rep}.log').read_text()[-300:]
            print(f'{attack} {rep}: no dump; log tail: {tail!r}', flush=True)
            _kill(victim, atk)
            return False

    if attack in ('none', 'benign'):
        # resolve the shared target address without an attacker process
        addr = _resolve_target(victim.pid)
        dumps.write_text(f'target,0x{addr:x}\n')
        if attack == 'benign':
            cli = subprocess.Popen(['python3', str(TDIR / 'sc_benign_client.py'),
                                    '127.0.0.1', '10000', str(DUR + 6)],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
            time.sleep(1.2)   # let the victim fault the target page in
        else:
            cli = None
    else:
        cli = None

    lines = build_probes(dumps, atk_pid, victim.pid)
    if not lines:
        print(f'{attack} {rep}: no probes', flush=True)
        _kill(victim, atk)
        return False

    sftp = SSH.open_sftp()
    sftp.put(str(TDIR / 'probe_series2.py'), '/tmp/probe_series2.py')
    tfile = TDIR / f'targets_sc_{attack}_{rep}.txt'
    tfile.write_text('\n'.join(lines) + '\n')
    sftp.put(str(tfile), f'/tmp/targets_sc_{attack}_{rep}.txt')

    cmd = f'python3 /tmp/probe_series2.py /tmp/targets_sc_{attack}_{rep}.txt {DUR}'
    _in, stdout, _err = SSH.exec_command(cmd, timeout=int(DUR) + 90)
    header = stdout.readline()
    data = header + stdout.read().decode()
    (BASE / f'data/{PREFIX}_{attack}_{rep}.csv').write_text(data)

    _kill(victim, atk)
    if cli is not None:
        try: os.killpg(os.getpgid(cli.pid), signal.SIGKILL)
        except ProcessLookupError: pass
        cli.wait()
    sftp.close()
    print(f'{attack} {rep}: rows {len(data.splitlines())-1} probes {len(lines)}', flush=True)
    return True


def _resolve_target(pid):
    """cT[1350] lives in libT.so; find its address via the victim's maps."""
    m = maps_of(pid)
    for a, b, perms, off, path in m:
        if path.endswith('/libT.so') or path.endswith('libT.so'):
            base = a - off
            return base + _ct_offset() + TARGET_IDX * 4   # cT is const unsigned int[]
    raise SystemExit('libT.so not mapped in victim')


def _ct_offset():
    for line in subprocess.check_output(['nm', '-D', str(RR / 'libT.so')], text=True).splitlines():
        if line.endswith(' cT'):
            return int(line.split()[0], 16)
    raise SystemExit('cT symbol not found')


def _kill(victim, atk):
    for p in (atk, victim):
        if p is None:
            continue
        try:
            os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
        try:
            p.wait(timeout=5)
        except Exception:
            pass
    time.sleep(0.5)


SSH = paramiko.SSHClient()
SSH.set_missing_host_key_policy(paramiko.AutoAddPolicy())
SSH.connect('166.111.238.97', username='uisrc', password='root', timeout=10)


if __name__ == '__main__':
    attacks = sys.argv[1:] or ['none', 'fr', 'pp', 'rr']
    reps = int(os.environ.get('SC_REPS', '1'))
    start = int(os.environ.get('SC_REP_START', '1'))
    for a in attacks:
        for r in range(start, start + reps):
            one(a, r)
    SSH.close()
