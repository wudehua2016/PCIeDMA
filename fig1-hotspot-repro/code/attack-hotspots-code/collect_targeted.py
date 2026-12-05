import ctypes,os,signal,struct,subprocess,sys,time
from pathlib import Path
import paramiko
RR=Path('/home/riscv/nanoBench/reload_refresh'); BASE=Path('/home/riscv/paper/20250916-dma/upload')
IMG='/mnt/hugetlbfs/evset.img'; SIZE=128<<20; DUR=float(os.environ.get('SC_DUR','20'))
PREFIX=os.environ.get('SERIES_PREFIX','sc9')
def pa_of(pid,va):
    with open(f'/proc/{pid}/pagemap','rb') as f:
        f.seek((va>>12)*8); d=f.read(8)
    if len(d)<8: return None
    e=struct.unpack('<Q',d)[0]
    if not (e>>63): return None
    pfn=e&((1<<55)-1)
    return None if pfn==0 else ((pfn<<12)|(va&0xfff))
def target_pa():
    lib=ctypes.CDLL(str(RR/'libT.so')); base=None
    for l in open('/proc/self/maps'):
        p=l.split()
        if p[-1].endswith('/libT.so') and p[2]=='00000000': base=int(p[0].split('-')[0],16); break
    off=int([x for x in subprocess.check_output(['nm','-D',str(RR/'libT.so')],text=True).splitlines() if x.endswith(' cT')][0].split()[0],16)
    va=base+off+1350*4
    (ctypes.c_uint32*1351).from_address(va)[1350]
    return pa_of(os.getpid(),va)
class Img:
    def __init__(self):
        fd=os.open(IMG,os.O_RDWR); libc=ctypes.CDLL('libc.so.6',use_errno=True)
        libc.mmap.restype=ctypes.c_void_p
        libc.mmap.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_long]
        self.a=libc.mmap(None,SIZE,3,0x01,fd,0); ctypes.memset(ctypes.c_void_p(self.a),0x5a,SIZE); os.close(fd)
    def pa(self,o): return pa_of(os.getpid(),self.a+o)
def cold_pas(pid):
    out=[];maps=[]
    for l in open(f'/proc/{pid}/maps'):
        p=l.split(); a,b=[int(x,16) for x in p[0].split('-')]
        maps.append((a,b,p[1],int(p[2],16),p[-1] if len(p)>=6 else ''))
    libc=None
    for a,b,pm,o,pa in maps:
        if 'libc-2.31.so' in pa and 'x' in pm: libc=a-o; break
    for o in (0x106050,0x15faa0):
        va=libc+o
        for a,b,pm,off,pa in maps:
            if 'libc-2.31.so' in pa and off<=o<off+(b-a): va=a+(o-off); break
        p=pa_of(pid,va)
        if p: out.append(p)
    return out
def killall():
    for n in ('sender_sync','attack_sync'):
        subprocess.run(['sudo','-n','pkill','-x',n],capture_output=True)
    time.sleep(0.4)
SSH=paramiko.SSHClient(); SSH.set_missing_host_key_policy(paramiko.AutoAddPolicy())
SSH.connect('166.111.238.97',username='uisrc',password='root',timeout=10)
img=Img(); tp=target_pa()
for cond in sys.argv[1:] or ['none','attack']:
    for rep in (1,2,3):
        killall()
        env=dict(os.environ,LD_LIBRARY_PATH=str(RR))
        v=subprocess.Popen(['taskset','-c','15',str(RR/'sender_sync'),'127.0.0.1','1350'],cwd=str(RR),env=env,
                           stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
        time.sleep(1.0)
        a=None
        if cond=='attack':
            log=open(f'{TDIR}/sc9_atk_{rep}.txt','w') if False else open(f'/tmp/opencode/sc9_atk_{rep}.txt','w')
            a=subprocess.Popen(['taskset','-c','14',str(RR/'attack_sync'),'pph','evset_offsets.txt','flush_offsets.txt','400000','14'],
                               cwd=str(RR),env=env,stdout=log,stderr=subprocess.DEVNULL,start_new_session=True)
            time.sleep(2.0)
        lines=[f'target,target,{tp:#x}']
        for i,o in enumerate(int(x,16) for x in (RR/'evset_offsets.txt').read_text().split()):
            p=img.pa(o)
            if p: lines.append(f'ev_{i:02d},evset,{p:#x}')
        for i,p in enumerate(cold_pas(v.pid)): lines.append(f'cold_{i},cold_code,{p:#x}')
        tf=Path(f'/tmp/opencode/targets_sc9_{cond}_{rep}.txt'); tf.write_text('\n'.join(lines)+'\n')
        sftp=SSH.open_sftp(); sftp.put('/tmp/opencode/probe_series2.py','/tmp/probe_series2.py')
        sftp.put(str(tf),f'/tmp/targets_sc9_{cond}_{rep}.txt')
        _i,so,_e=SSH.exec_command(f'python3 /tmp/probe_series2.py /tmp/targets_sc9_{cond}_{rep}.txt {DUR}',timeout=int(DUR)+90)
        hdr=so.readline(); data=hdr+so.read().decode()
        (BASE/f'data/{PREFIX}_{cond}_{rep}.csv').write_text(data); sftp.close(); killall()
        print(f'{cond} rep{rep}: rows {len(data.splitlines())-1} probes {len(lines)}',flush=True)
SSH.close()
