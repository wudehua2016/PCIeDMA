#!/usr/bin/env python3
import subprocess, paramiko, time, os, signal, sys
from pathlib import Path
BASE=Path('/home/riscv/PCIeDMA/clean6-repro-20261206/run_20261206'); TDIR=Path('/tmp/opencode')
DUR=8.0; PREFIX=os.environ.get('SERIES_PREFIX','timeseries3')
ssh=paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97',username='uisrc',password='root',timeout=10)
sftp=ssh.open_sftp(); sftp.put(str(TDIR/'probe_series2.py'),'/tmp/probe_series2.py')

def one(name, argv, rep):
    addr=TDIR/f'shim_{name}_{rep}.txt'
    if addr.exists(): addr.unlink()
    env=dict(os.environ, LD_PRELOAD=str(TDIR/'libshim.so'), SHIM_ADDRS=str(addr))
    full=[str(TDIR/'busy')] if name=='busy' else [str(TDIR/'busy_mmap'),str(addr)]
    p=subprocess.Popen(['taskset','-c','0']+full,stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,env=env,start_new_session=True)
    for _ in range(60):
        if addr.exists() and addr.stat().st_size>0: break
        if p.poll() is not None: break
        time.sleep(0.05)
    if not addr.exists():
        print(name,rep,'no addr',flush=True); return False
    time.sleep(1.0)
    tgt=TDIR/f'targets_{name}_{rep}.txt'
    r=subprocess.run(['sudo','-n','python3',str(TDIR/'make_targets2.py'),str(p.pid),str(addr),str(tgt)],
                     capture_output=True,text=True)
    if r.returncode!=0:
        print(name,rep,'map failed',r.stderr[:200],flush=True); return False
    sftp.put(str(tgt),f'/tmp/targets_{name}_{rep}.txt')
    si,so,se=ssh.exec_command(f'python3 /tmp/probe_series2.py /tmp/targets_{name}_{rep}.txt {DUR}',timeout=int(DUR)+60)
    header=so.readline(); time.sleep(1.4)
    subprocess.run(['taskset','-c','0',str(TDIR/'flush_prog')],check=False)
    data=header+so.read().decode()
    (BASE/f'data/{PREFIX}_{name}_{rep}.csv').write_text(data)
    os.killpg(os.getpgid(p.pid),signal.SIGKILL); p.wait()
    print(name,rep,'rows',len(data.splitlines())-1,flush=True); return True

if __name__=='__main__':
    reps=int(os.environ.get('REPS','1'))
    for name in ('busy','busy_mmap'):
        for r in range(1,reps+1): one(name,name,r)
    sftp.close(); ssh.close()
