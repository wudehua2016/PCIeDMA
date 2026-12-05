import os,statistics,struct,subprocess,sys,time
import paramiko
TDIR='/tmp/opencode'
def pa_of(pid,va):
    with open(f'/proc/{pid}/pagemap','rb') as f:
        f.seek((va>>12)*8); d=f.read(8)
    if len(d)<8: return None
    e=struct.unpack('<Q',d)[0]
    if not (e>>63): return None
    pfn=e&((1<<55)-1)
    return None if pfn==0 else ((pfn<<12)|(va&0xfff))
def big_map(pid):
    best=None
    for l in open(f'/proc/{pid}/maps'):
        p=l.split(); a,b=[int(x,16) for x in p[0].split('-')]
        if b-a>=(32<<20) and ('rw' in p[1]) and (len(p)<6 or p[-1]==''):
            if best is None or (b-a)>(best[1]-best[0]): best=(a,b)
    return best
# start workload
subprocess.run(['pkill','-x','w_chase'],capture_output=True)
time.sleep(0.3)
log=open(f'{TDIR}/chase.log','w')
p=subprocess.Popen(['taskset','-c','14',f'{TDIR}/w_chase','64','800'],stdout=log,stderr=subprocess.DEVNULL)
time.sleep(3.0)
m=big_map(p.pid)
print('workload buffer',hex(m[0]),hex(m[1]),(m[1]-m[0])>>20,'MB')
tg=[]
step=(m[1]-m[0])//256
for i in range(256):
    pa=pa_of(p.pid,m[0]+i*step+0x40)
    if pa is not None: tg.append(f'l{i:03d},x,{pa:#x}')
open(f'{TDIR}/chase_targets.txt','w').write('\n'.join(tg)+'\n')
print('targets',len(tg))
ssh=paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97',username='uisrc',password='root',timeout=10)
sftp=ssh.open_sftp(); sftp.put(f'{TDIR}/dma_sweep.py','/tmp/dma_sweep.py')
sftp.put(f'{TDIR}/chase_targets.txt','/tmp/chase_targets.txt')
conds=[('off',None),('200us',200e-6),('20us',20e-6),('2us',2e-6)]
marks=[]
for name,iv in conds:
    t=time.clock_gettime(time.CLOCK_MONOTONIC); marks.append((name,t))
    if iv is not None:
        cmd=f'python3 /tmp/dma_sweep.py /tmp/chase_targets.txt 6 {iv}'
        _i,so,_e=ssh.exec_command(cmd,timeout=60)
        out=so.read().decode().strip()
    else:
        time.sleep(6.0); out='(no probe)'
    marks.append((name,time.clock_gettime(time.CLOCK_MONOTONIC)))
    print(f'{name}: {out}',flush=True)
p.kill(); p.wait(); log.close(); sftp.close(); ssh.close()
open(f'{TDIR}/chase_marks.txt','w').write('\n'.join(f'{n} {a} {b}' for (n,a),(n2,b) in zip(marks[0::2],marks[1::2]))+'\n')
# analyse
rows=[]
for l in open(f'{TDIR}/chase.log'):
    f=l.split()
    if len(f)==2: rows.append((float(f[0]),float(f[1])))
print('\ncondition   n   median   p10    p90')
for a,b in zip(marks[0::2],marks[1::2]):
    name,t0,t1=a[0],a[1],b[1]
    v=sorted(c for t,c in rows if t0+0.5<=t<=t1)
    if not v: print(f'{name:8s} no data'); continue
    n=len(v)
    print(f'{name:8s}{n:5d}{v[n//2]:9.1f}{v[n//10]:7.1f}{v[9*n//10]:7.1f}')
