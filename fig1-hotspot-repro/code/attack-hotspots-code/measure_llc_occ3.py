import os,subprocess,time,signal
from pathlib import Path
RR=Path('/home/riscv/nanoBench/reload_refresh'); RC=Path('/sys/fs/resctrl')
def mk(n):
    p=RC/n
    if not p.exists(): p.mkdir()
    return p
def spawn(group,cmd,env=None):
    line=f'echo $$ > {group}/tasks; exec {cmd}'
    return subprocess.Popen(['bash','-c',line],cwd=str(RR),env=env,
                            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
def read(p):
    o=[]
    for d in sorted((p/'mon_data').glob('mon_L3_*')):
        try: o.append(int((d/'llc_occupancy').read_text()))
        except Exception: o.append(0)
    return o
for n in ('sender_sync','attack_sync'):
    subprocess.run(['sudo','-n','pkill','-x',n],capture_output=True)
time.sleep(0.4)
env=dict(os.environ, LD_LIBRARY_PATH=str(RR))
ga=mk('grp_atk'); gv=mk('grp_vic')
v=spawn(gv,'taskset -c 15 ./sender_sync 127.0.0.1 1350',env)
time.sleep(1.0)
a=spawn(ga,'taskset -c 14 ./attack_sync pph evset_offsets.txt flush_offsets.txt 400000 14',env)
A=[];V=[]; t0=time.time()
while time.time()-t0<10:
    A.append(read(ga)); V.append(read(gv)); time.sleep(0.25)
def st(s,name):
    tot=[x[0]+x[1] for x in s]
    print(f'{name}: mean {sum(tot)/len(tot)/1e6:5.2f} MB  max {max(tot)/1e6:5.2f} MB  (s0 {sum(x[0] for x in s)/len(s)/1e6:.2f} / s1 {sum(x[1] for x in s)/len(s)/1e6:.2f})')
st(A,'attacker'); st(V,'victim  ')
for p in (a,v):
    try: os.killpg(os.getpgid(p.pid),9)
    except Exception: pass
