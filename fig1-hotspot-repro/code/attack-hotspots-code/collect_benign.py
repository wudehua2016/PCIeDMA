#!/usr/bin/env python3
import subprocess, paramiko, time, os, signal, sys, socket
from pathlib import Path
BASE = Path('/home/riscv/paper/20250916-dma/upload')
TDIR = Path('/tmp/opencode')
DUR = 8.0

WORK = {
    'py_alloc':   dict(argv=['python3', str(TDIR/'benign_py_alloc.py')]),
    'py_cpu':     dict(argv=['python3', str(TDIR/'benign_py_cpu.py')]),
    'node_alloc': dict(argv=['node', str(TDIR/'benign_node_alloc.js')]),
    'node_cpu':   dict(argv=['node', str(TDIR/'benign_node_cpu.js')]),
    'openssl_aes': dict(argv=['openssl','speed','-seconds','30','aes-256-cbc']),
    'openssl_rsa': dict(argv=['openssl','speed','-seconds','30','rsa2048']),
    'ffmpeg':     dict(argv=['ffmpeg','-y','-f','lavfi','-i','testsrc=size=1280x720:rate=30',
                             '-t','60','-c:v','libx264','-preset','ultrafast','-f','null','-']),
    'sort':       dict(argv=['sort', str(TDIR/'benign_big.txt')]),
    'gzip':       dict(argv=['gzip','-9','-c', str(TDIR/'benign_big.txt')]),
    'py_http':    dict(argv=['python3','-m','http.server','18080','--directory',str(TDIR/'httpdir')], port=18080),
    'node_http':  dict(argv=['node', str(TDIR/'benign_http.js')], port=18081),
}

ssh = paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97', username='uisrc', password='root', timeout=10)
sftp = ssh.open_sftp()
sftp.put(str(TDIR/'probe_series2.py'), '/tmp/probe_series2.py')

def wait_port(port, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            s = socket.create_connection(('127.0.0.1', port), timeout=0.5)
            s.close(); return True
        except OSError:
            time.sleep(0.1)
    return False

def one(name, rep, anon=False):
    spec = WORK[name]
    tag = name + ('_anon' if anon else '')
    addr = TDIR/f'benign_{tag}_{rep}.txt'
    if addr.exists(): addr.unlink()
    env = dict(os.environ, LD_PRELOAD=str(TDIR/'libshim.so'), SHIM_ADDRS=str(addr))
    out = subprocess.DEVNULL
    p = subprocess.Popen(['taskset','-c','0'] + spec['argv'], stdout=out, stderr=out,
                         env=env, start_new_session=True)
    if 'port' in spec and not wait_port(spec['port']):
        print(tag, rep, 'port timeout', flush=True)
        os.killpg(os.getpgid(p.pid), signal.SIGKILL); p.wait(); return False
    ok = False
    for _ in range(80):
        if addr.exists() and addr.stat().st_size > 0:
            ok = True; break
        if p.poll() is not None: break
        time.sleep(0.05)
    if not ok:
        print(tag, rep, 'no addr', flush=True)
        try: os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception: pass
        p.wait(); return False
    time.sleep(1.0)
    tgt = TDIR/f'targets_{tag}_{rep}.txt'
    menv = dict(os.environ)
    if anon: menv['ADD_ANON_TARGET'] = '1'
    r = subprocess.run(['sudo','-n','python3',str(TDIR/'make_targets2.py'),str(p.pid),str(addr),str(tgt)],
                       capture_output=True, text=True, env=menv)
    if r.returncode != 0:
        print(tag, rep, 'map failed', r.stderr[:200], flush=True)
        try: os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception: pass
        p.wait(); return False
    sftp.put(str(tgt), f'/tmp/targets_{tag}_{rep}.txt')
    client = None
    if 'port' in spec:
        port = spec['port']
        cmd = (f"end=$((SECONDS+12)); while [ $SECONDS -lt $end ]; do "
               f"curl -s -o /dev/null http://127.0.0.1:{port}/big.bin; done")
        client = subprocess.Popen(['bash','-c',cmd], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, start_new_session=True)
    cmd = f'python3 /tmp/probe_series2.py /tmp/targets_{tag}_{rep}.txt {DUR}'
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=int(DUR)+60)
    header = stdout.readline()
    time.sleep(1.4)
    subprocess.run(['taskset','-c','0',str(TDIR/'flush_prog')], check=False)
    data = header + stdout.read().decode()
    (BASE/f'data/timeseries4_{tag}_{rep}.csv').write_text(data)
    alive = p.poll() is None
    try: os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except Exception: pass
    p.wait()
    if client:
        try: os.killpg(os.getpgid(client.pid), signal.SIGKILL)
        except Exception: pass
        client.wait()
    time.sleep(1.0)
    print(tag, rep, 'rows', len(data.splitlines())-1, 'alive_at_end', alive, flush=True)
    return True

if __name__ == '__main__':
    args = sys.argv[1:]
    anon = '--anon' in args
    if anon: args.remove('--anon')
    reps = int(os.environ.get('REPS','2'))
    for name in args:
        for r in range(1, reps+1):
            one(name, r, anon)
    sftp.close(); ssh.close()
