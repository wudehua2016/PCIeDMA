import os,subprocess,time
from pathlib import Path
RR=Path('/home/riscv/nanoBench/reload_refresh'); RC=Path('/sys/fs/resctrl')
g=RC/'grp_build'
if not g.exists(): g.mkdir()
def read():
    o=[]
    for d in sorted((g/'mon_data').glob('mon_L3_*')):
        try: o.append(int((d/'llc_occupancy').read_text()))
        except Exception: o.append(0)
    return o
p=subprocess.Popen(['bash','-c',f'echo $$ > {g}/tasks; exec sudo -n python3 build_evset.py'],
                   cwd=str(RR),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
S=[]; t0=time.time()
while time.time()-t0<25:
    S.append(read()); time.sleep(0.25)
tot=[x[0]+x[1] for x in S]
print(f'build: mean {sum(tot)/len(tot)/1e6:.2f} MB  max {max(tot)/1e6:.2f} MB')
print('series (MB):',' '.join(f'{x/1e6:.0f}' for x in tot))
