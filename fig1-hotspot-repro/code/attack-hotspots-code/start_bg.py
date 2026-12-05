#!/usr/bin/env python3
import subprocess, time, os, signal, socket, json
from pathlib import Path
T = Path('/tmp/opencode')
procs = []

def start(name, argv, core, log):
    f = open(T/f'bg_{name}.log', 'wb')
    p = subprocess.Popen(['taskset','-c',str(core)] + argv, stdout=f, stderr=f,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    procs.append((name, p, f))
    print(name, 'pid', p.pid, flush=True)
    return p

def wait_port(port, timeout=25):
    t0 = time.time()
    while time.time() - t0 < timeout:
        try:
            s = socket.create_connection(('127.0.0.1', port), timeout=0.5); s.close(); return True
        except OSError:
            time.sleep(0.1)
    return False

# servers
for f in ('mysql.sock','mysql.pid','nginx_bench.pid'):
    try: (T/f).unlink()
    except FileNotFoundError: pass
start('nginx', ['/usr/sbin/nginx','-c',str(T/'nginx_bench.conf')], 1, 'nginx')
start('redis', ['redis-server','--port','16379','--bind','127.0.0.1','--save','',
                '--appendonly','no','--daemonize','no'], 2, 'redis')
start('mysql', ['mysqld','--no-defaults','--datadir=/tmp/opencode/mysql-data','--port=13306',
                '--socket=/tmp/opencode/mysql.sock','--pid-file=/tmp/opencode/mysql.pid',
                '--log-error=/tmp/opencode/mysql.log','--skip-log-bin','--mysqlx=0',
                '--bind-address=127.0.0.1','--innodb-buffer-pool-size=128M','--skip-name-resolve'], 3, 'mysql')
# app noise
start('busy', [str(T/'busy')], 4, 'busy')
start('py_alloc', ['python3', str(T/'benign_py_alloc.py')], 5, 'py_alloc')
start('ffmpeg', ['ffmpeg','-y','-f','lavfi','-i','testsrc=size=1280x720:rate=30',
                 '-t','3600','-c:v','libx264','-preset','ultrafast','-f','null','-'], 6, 'ffmpeg')

for name, port in [('nginx',18082),('redis',16379),('mysql',13306)]:
    ok = wait_port(port)
    print(name, 'port', ok, flush=True)

# ensure the mysql benchmark user exists (uses the local socket, no TCP auth needed)
subprocess.run(['mysql','-S','/tmp/opencode/mysql.sock','-uroot','-e',
                "CREATE USER IF NOT EXISTS 'bench'@'127.0.0.1' IDENTIFIED WITH mysql_native_password BY ''; "
                "GRANT ALL ON *.* TO 'bench'@'127.0.0.1'; FLUSH PRIVILEGES;"],
               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)

# clients
clients = []
def client(name, cmd, core):
    f = open(T/f'bg_{name}_client.log','wb')
    p = subprocess.Popen(['taskset','-c',str(core),'bash','-c',cmd], stdout=f, stderr=f,
                         stdin=subprocess.DEVNULL, start_new_session=True)
    clients.append((name+'_client', p, f))
    print(name, 'client pid', p.pid, flush=True)

client('nginx', 'while :; do curl -s -o /dev/null http://127.0.0.1:18082/big.bin; done', 1)
client('redis', 'while :; do redis-benchmark -h 127.0.0.1 -p 16379 -n 50000 -c 10 -q >/dev/null 2>&1; done', 2)
client('mysql', 'while :; do mysqlslap -h127.0.0.1 -P13306 -ubench --skip-password --concurrency=8 --iterations=2 --number-of-queries=5000 --auto-generate-sql >/dev/null 2>&1; done', 3)

allp = [(n,p) for n,p,f in procs] + [(n,p) for n,p,f in clients]
json.dump({n:p.pid for n,p in allp}, open(T/'bg_pids.json','w'))
print('started', len(allp), 'processes', flush=True)
