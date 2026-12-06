#!/usr/bin/env python3
import subprocess, paramiko, time, os, signal, sys, csv
from pathlib import Path
BASE = Path('/home/riscv/PCIeDMA/clean6-repro-20261206/run_20261206')
TDIR = Path('/tmp/opencode')
DUR = float(os.environ.get('SERIES_DUR', '10'))
PREFIX = os.environ.get('SERIES_PREFIX', 'timeseries2')
WARM = float(os.environ.get('SERIES_WARM', '1.0'))

ssh = paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97', username='uisrc', password='root', timeout=10)
sftp = ssh.open_sftp()
sftp.put(str(TDIR/'probe_series2.py'), '/tmp/probe_series2.py')

def one(label, binary, rep):
    addr = TDIR/f'addrs_{label}_{rep}.txt'
    go = TDIR/f'go_{label}_{rep}.txt'
    for f in (addr, go):
        if f.exists(): f.unlink()
    p = subprocess.Popen(['taskset','-c','0',str(binary),str(addr),str(go)],
                         start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ok = False
    for _ in range(60):
        if addr.exists() and addr.stat().st_size > 0:
            ok = True; break
        if p.poll() is not None: break
        time.sleep(0.05)
    if not ok:
        print(label, rep, 'no addr file', flush=True)
        return False
    time.sleep(WARM)
    tgt = TDIR/f'targets_{label}_{rep}.txt'
    r = subprocess.run(['sudo','-n','python3',str(TDIR/'make_targets2.py'),str(p.pid),str(addr),str(tgt)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(label, rep, 'map failed', r.stderr, flush=True)
        os.killpg(os.getpgid(p.pid), signal.SIGKILL); p.wait(); return False
    sftp.put(str(tgt), f'/tmp/targets_{label}_{rep}.txt')
    cmd = f'python3 /tmp/probe_series2.py /tmp/targets_{label}_{rep}.txt {DUR}'
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=int(DUR)+60)
    header = stdout.readline()
    time.sleep(1.4)
    subprocess.run(['taskset','-c','0',str(TDIR/'flush_prog')], check=False)
    time.sleep(0.7)
    go.write_text('go')
    data = header + stdout.read().decode()
    (BASE/f'data/{PREFIX}_{label}_{rep}.csv').write_text(data)
    n = len(data.splitlines()) - 1
    os.killpg(os.getpgid(p.pid), signal.SIGKILL); p.wait()
    time.sleep(1.5)
    print(label, rep, 'rows', n, flush=True)
    return True

if __name__ == '__main__':
    jobs = []
    for spec in sys.argv[1:]:
        label, binary, reps = spec.split(':')
        for r in range(1, int(reps)+1):
            jobs.append((label, Path(binary), r))
    for label, binary, r in jobs:
        one(label, binary, r)
    sftp.close(); ssh.close()
