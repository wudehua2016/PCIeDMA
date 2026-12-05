#!/usr/bin/env python3
"""Probe Linux kernel text lines (through PCIe DMA) under three conditions.

  none  : idle
  build : build_evset.py running (millions of pagemap/ioctl syscalls)
  attack: attack_sync pph + sender_sync (one sendto+recvfrom per sample)

Kernel text PA = iomem "Kernel code" base + (symbol_va - _text_va).
"""
import os, re, signal, struct, subprocess, sys, time
from pathlib import Path
import paramiko

RR = Path('/home/riscv/nanoBench/reload_refresh')
TDIR = Path('/tmp/opencode')
BASE = Path('/home/riscv/paper/20250916-dma/upload')
DUR = float(os.environ.get('SC_DUR', '20'))
PREFIX = os.environ.get('SERIES_PREFIX', 'k1')
REPS = int(os.environ.get('SC_REPS', '2'))

HOT = ['do_syscall_64', 'entry_SYSCALL_64', '__x64_sys_sendto', '__x64_sys_recvfrom',
       'udp_sendmsg', 'handle_mm_fault', '__x64_sys_mmap', 'do_mmap',
       '__schedule', 'finish_task_switch', '__x64_sys_write', 'vfs_write',
       'copy_user_enhanced_fast_string', 'tcp_sendmsg']
COLD_PREFIX = ('acpi_ec_', 'ipmi_', 'isapnp_', 'parport_', 'floppy_', 'irda_', 'wanrouter_')
NSYM = int(os.environ.get('K_PROBES', '20'))


def kernel_base():
    txt = subprocess.run(['sudo', '-n', 'cat', '/proc/iomem'],
                         capture_output=True, text=True).stdout
    for line in txt.splitlines():
        if 'Kernel code' in line:
            return int(line.split(':')[0].split('-')[0].strip(), 16)
    raise SystemExit('no Kernel code range in iomem')


def symbols():
    path = TDIR / 'kallsyms.txt'
    syms, cold = {}, []
    for line in open(path):
        p = line.split()
        if len(p) < 3:
            continue
        va, typ, name = int(p[0], 16), p[1], p[2]
        if typ not in ('T', 't'):
            continue
        if name in HOT and name not in syms:
            syms[name] = va
        if name.startswith(COLD_PREFIX) and len(cold) < 200:
            cold.append((name, va))
    text_base = text_end = None
    for line in open(path):
        p = line.split()
        if len(p) >= 3 and p[2] == '_text':
            text_base = int(p[0], 16)
        if len(p) >= 3 and p[2] == '_etext':
            text_end = int(p[0], 16)
    if text_base is None or text_end is None:
        raise SystemExit('no _text/_etext in kallsyms')
    picks = [n for n in HOT if n in syms][:max(6, NSYM - 6)]
    # cold candidates must live inside the kernel text segment
    cold = [(n, v) for n, v in cold if text_base <= v < text_end]
    step = max(1, len(cold) // 6)
    picks += [n for n, _ in cold[::step][:6]]
    allv = dict(cold); allv.update(syms)
    out = [(n, allv.get(n)) for n in picks]
    out = [(n, v) for n, v in out if v is not None and text_base <= v < text_end]
    return text_base, out


def pa_of(base_pa, text_va, va):
    return base_pa + (va - text_va)


def killall():
    for n in ('sender_sync', 'attack_sync'):
        subprocess.run(['sudo', '-n', 'pkill', '-x', n], capture_output=True)
    time.sleep(0.4)


SSH = paramiko.SSHClient()
SSH.set_missing_host_key_policy(paramiko.AutoAddPolicy())
SSH.connect('166.111.238.97', username='uisrc', password='root', timeout=10)


def one(cond, rep, base_pa, text_va, syms):
    killall()
    env = dict(os.environ, LD_LIBRARY_PATH=str(RR))
    v = a = None
    if cond in ('attack', 'build'):
        v = subprocess.Popen(['taskset', '-c', '15', str(RR / 'sender_sync'), '127.0.0.1', '1350'],
                             cwd=str(RR), env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(0.8)
    if cond == 'attack':
        log = open(TDIR / f'k1_atk_{rep}.txt', 'w')
        a = subprocess.Popen(['taskset', '-c', '14', str(RR / 'attack_sync'), 'pph',
                              'evset_offsets.txt', 'flush_offsets.txt', '400000', '14'],
                             cwd=str(RR), env=env, stdout=log, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        time.sleep(2.0)

    lines = []
    for name, va in syms:
        if va is None:
            continue
        lines.append(f'{name},{ "cold" if name.startswith(COLD_PREFIX) else "hot"},{pa_of(base_pa, text_va, va):#x}')
    tf = TDIR / f'targets_k1_{cond}_{rep}.txt'
    tf.write_text('\n'.join(lines) + '\n')

    sftp = SSH.open_sftp()
    sftp.put(str(TDIR / 'probe_series2.py'), '/tmp/probe_series2.py')
    sftp.put(str(tf), f'/tmp/targets_k1_{cond}_{rep}.txt')
    _i, so, _e = SSH.exec_command(f'python3 /tmp/probe_series2.py /tmp/targets_k1_{cond}_{rep}.txt {DUR}',
                                  timeout=int(DUR) + 120)
    hdr = so.readline()
    if cond == 'build':
        time.sleep(0.4)
        subprocess.Popen(['python3', str(RR / 'build_evset.py')], cwd=str(RR),
                         stdout=open(TDIR / f'k1_build_{rep}.log', 'w'),
                         stderr=subprocess.STDOUT, start_new_session=True)
    data = hdr + so.read().decode()
    (BASE / f'data/{PREFIX}_{cond}_{rep}.csv').write_text(data)
    sftp.close()
    killall()
    subprocess.run(['sudo', '-n', 'pkill', '-f', 'build_evset.py'], capture_output=True)
    print(f'{cond} rep{rep}: rows {len(data.splitlines())-1} probes {len(lines)}', flush=True)


if __name__ == '__main__':
    base_pa = kernel_base()
    text_va, syms = symbols()
    print(f'kernel code base PA={base_pa:#x}  _text VA={text_va:#x}  probes={len(syms)}')
    for n, va in syms:
        print(f'  {n:36s} {va if va is None else hex(va)}')
    conds = sys.argv[1:] or ['none', 'build', 'attack']
    for c in conds:
        for r in range(1, REPS + 1):
            one(c, r, base_pa, text_va, syms)
    SSH.close()
