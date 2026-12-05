import struct,os,sys,paramiko
pid=int(sys.argv[1]); N=int(sys.argv[2]) if len(sys.argv)>2 else 10
maps=[]
for l in open(f'/proc/{pid}/maps'):
    p=l.split(); a,b=[int(x,16) for x in p[0].split('-')]
    maps.append((a,b,p[1],int(p[2],16),p[-1] if len(p)>=6 else ''))
base=min(a-o for a,b,pm,o,pa in maps if 'libc-2.31.so' in pa)
pm=open(f'/proc/{pid}/pagemap','rb')
def pa_of(va):
    pm.seek((va>>12)*8); d=pm.read(8)
    if len(d)<8: return None
    e=struct.unpack('<Q',d)[0]
    if not (e>>63): return None
    pfn=e&((1<<55)-1)
    return None if pfn==0 else ((pfn<<12)|(va&0xfff))
fd=os.open(f'/proc/{pid}/mem',os.O_RDONLY)
def u64(va):
    d=os.pread(fd,8,va); return struct.unpack('<Q',d)[0] if len(d)==8 else None
ssh=paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97',username='uisrc',password='root',timeout=10)
def dma(va):
    pa=pa_of(va)
    if pa is None: return None
    _in,so,se=ssh.exec_command(f'python3 /tmp/read_multi.py {pa:#x}:8',timeout=20)
    for line in so.read().decode().splitlines():
        if ':' in line: return int.from_bytes(bytes.fromhex(line.split(':',1)[1][:16]),'little')
    return None
arena=base+0x1ecb80
ok=0
for i in range(N):
    va=arena+0x10
    c=u64(va); d=dma(va)
    m=(c==d); ok+=m
    print(f'{i:02d} cpu={c:#018x} dma={d if d is None else hex(d)} match={m}')
print(f'MATCH {ok}/{N}')
