import os,struct,subprocess,sys,time,statistics
from pathlib import Path
import paramiko
TDIR='/tmp/opencode'; B='/home/riscv/paper/20250916-dma/upload/data'
def pa_of(pid,va):
    with open(f'/proc/{pid}/pagemap','rb') as f:
        f.seek((va>>12)*8); d=f.read(8)
    e=struct.unpack('<Q',d)[0]
    if not (e>>63): return None
    pfn=e&((1<<55)-1)
    return None if pfn==0 else ((pfn<<12)|(va&0xfff))
ssh=paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97',username='uisrc',password='root',timeout=10)
sftp=ssh.open_sftp(); sftp.put(f'{TDIR}/probe_series2.py','/tmp/probe_series2.py')
out={}
for mode in ('hold','flush'):
    a=f'{TDIR}/st_{mode}.txt'; g=f'{TDIR}/stg_{mode}.txt'
    for f in (a,g):
        if os.path.exists(f): os.unlink(f)
    p=subprocess.Popen(['taskset','-c',os.environ.get('CAL_CPU','14'),f'{TDIR}/w_state',mode,a,g],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    for _ in range(80):
        if os.path.exists(a) and os.path.getsize(a)>0: break
        time.sleep(0.05)
    va=int(open(a).read().split(',')[1],16)
    pa=pa_of(p.pid,va)
    open(g,'w').write('go'); time.sleep(0.5)
    tgt=f'{TDIR}/st_targets.txt'
    open(tgt,'w').write(f'hot,x,{pa:#x}\ncold,x,{pa_of(p.pid,va+0x8000):#x}\n')
    sftp.put(tgt,'/tmp/st_targets.txt')
    _i,so,_e=ssh.exec_command('python3 /tmp/probe_series2.py /tmp/st_targets.txt 10',timeout=60)
    hdr=so.readline(); data=hdr+so.read().decode()
    open(f'{B}/sc12_{os.environ.get("CAL_TAG","s1")}_{mode}.csv','w').write(data)
    # confirm which socket/cbox the line lives on
    _i,so,_e=ssh.exec_command(f'cd /home/riscv/nanoBench/reload_refresh && LD_LIBRARY_PATH=. taskset -c {os.environ.get("CAL_CPU","14")} ./slice_probe {pa:#x} 50000 x',timeout=60)
    txt=so.read().decode()
    for line in txt.splitlines():
        if line.startswith('argmax'): print('  slice:',line.strip())
    p.kill(); p.wait(); time.sleep(0.4)
    print(mode,'rows',len(data.splitlines())-1)
ssh.close()
