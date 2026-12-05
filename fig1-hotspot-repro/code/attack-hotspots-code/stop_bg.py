#!/usr/bin/env python3
import json, os, signal, time
from pathlib import Path
T = Path('/tmp/opencode')
pids = json.load(open(T/'bg_pids.json'))
order = ['mysql','redis','nginx','ffmpeg','py_alloc','busy',
         'mysql_client','redis_client','nginx_client']
for name in order:
    pid = pids.get(name)
    if not pid:
        continue
    try:
        os.kill(pid, signal.SIGTERM)
        print('term', name, pid, flush=True)
    except ProcessLookupError:
        pass

# give servers (especially mysqld) time to shut down
deadline = time.time() + 10
while time.time() < deadline:
    alive = [name for name, pid in pids.items() if os.path.exists(f'/proc/{pid}')]
    if not alive:
        break
    time.sleep(0.25)

for name, pid in pids.items():
    if os.path.exists(f'/proc/{pid}'):
        try:
            os.kill(pid, signal.SIGKILL)
            print('kill', name, pid, flush=True)
        except ProcessLookupError:
            pass
print('stopped', len(pids), 'processes', flush=True)
