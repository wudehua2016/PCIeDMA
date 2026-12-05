#!/usr/bin/env python3
import subprocess, paramiko, time, os, signal, sys, socket
from pathlib import Path
BASE = Path('/home/riscv/paper/20250916-dma/upload')
TDIR = Path('/tmp/opencode')
DUR = 8.0

MYSQLD = ['mysqld','--no-defaults','--datadir=/tmp/opencode/mysql-data','--port=13306',
          '--socket=/tmp/opencode/mysql.sock','--pid-file=/tmp/opencode/mysql.pid',
          '--log-error=/tmp/opencode/mysql.log','--skip-log-bin','--mysqlx=0',
          '--bind-address=127.0.0.1','--innodb-buffer-pool-size=128M','--skip-name-resolve']
WORK = {
    'nginx': dict(argv=['/usr/sbin/nginx','-c','/tmp/opencode/nginx_bench.conf'], port=18082,
                  client="end=$((SECONDS+12)); while [ $SECONDS -lt $end ]; do curl -s -o /dev/null http://127.0.0.1:18082/big.bin; done"),
    'redis': dict(argv=['redis-server','--port','16379','--bind','127.0.0.1','--save','',
                        '--appendonly','no','--daemonize','no'], port=16379,
                  client="end=$((SECONDS+12)); while [ $SECONDS -lt $end ]; do redis-benchmark -h 127.0.0.1 -p 16379 -n 50000 -c 10 -q >/dev/null 2>&1; done"),
    'mysql': dict(argv=MYSQLD, port=13306,
                  client="end=$((SECONDS+12)); while [ $SECONDS -lt $end ]; do mysqlslap -h127.0.0.1 -P13306 -ubench --skip-password --concurrency=8 --iterations=2 --number-of-queries=5000 --auto-generate-sql >/dev/null 2>&1; done"),
}

ssh = paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97', username='uisrc', password='root', timeout=10)
sftp = ssh.open_sftp()
sftp.put(str(TDIR/'probe_series2.py'), '/tmp/probe_series2.py')

def wait_port(port, timeout=20):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            s = socket.create_connection(('127.0.0.1', port), timeout=0.5); s.close(); return True
        except OSError:
            time.sleep(0.1)
    return False

def one(name, rep):
    spec = WORK[name]
    addr = TDIR/f'srv_{name}_{rep}.txt'
    if addr.exists(): addr.unlink()
    env = dict(os.environ, LD_PRELOAD=str(TDIR/'libshim.so'), SHIM_ADDRS=str(addr))
    p = subprocess.Popen(['taskset','-c','0'] + spec['argv'], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, env=env, start_new_session=True)
    if not wait_port(spec['port']):
        print(name, rep, 'port timeout', flush=True)
        try: os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception: pass
        p.wait(); return False
    ok = False
    for _ in range(80):
        if addr.exists() and addr.stat().st_size > 0:
            ok = True; break
        if p.poll() is not None: break
        time.sleep(0.05)
    if not ok:
        print(name, rep, 'no addr', flush=True)
        try: os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception: pass
        p.wait(); return False
    time.sleep(1.0)
    tgt = TDIR/f'targets_srv_{name}_{rep}.txt'
    r = subprocess.run(['sudo','-n','python3',str(TDIR/'make_targets2.py'),str(p.pid),str(addr),str(tgt)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(name, rep, 'map failed', r.stderr[:200], flush=True)
        try: os.killpg(os.getpgid(p.pid), signal.SIGKILL)
        except Exception: pass
        p.wait(); return False
    sftp.put(str(tgt), f'/tmp/targets_srv_{name}_{rep}.txt')
    client = subprocess.Popen(['taskset','-c','1','bash','-c',spec['client']],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              start_new_session=True)
    cmd = f'python3 /tmp/probe_series2.py /tmp/targets_srv_{name}_{rep}.txt {DUR}'
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=int(DUR)+60)
    header = stdout.readline()
    time.sleep(1.4)
    subprocess.run(['taskset','-c','0',str(TDIR/'flush_prog')], check=False)
    data = header + stdout.read().decode()
    (BASE/f'data/timeseries4_{name}_{rep}.csv').write_text(data)
    alive = p.poll() is None
    try: os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    except Exception: pass
    p.wait()
    try: os.killpg(os.getpgid(client.pid), signal.SIGKILL)
    except Exception: pass
    client.wait()
    time.sleep(1.0)
    print(name, rep, 'rows', len(data.splitlines())-1, 'alive_at_end', alive, flush=True)
    return True

if __name__ == '__main__':
    reps = int(os.environ.get('REPS','3'))
    for name in sys.argv[1:]:
        for r in range(1, reps+1):
            one(name, r)
    sftp.close(); ssh.close()
