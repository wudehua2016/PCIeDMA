import struct,os,time,paramiko

class Reader:
    def __init__(self,pid,ssh=None):
        self.pid=pid
        maps=[]
        for l in open(f'/proc/{pid}/maps'):
            p=l.split(); a,b=[int(x,16) for x in p[0].split('-')]
            maps.append((a,b,p[1],int(p[2],16),p[-1] if len(p)>=6 else ''))
        self.base=min(a-o for a,b,pm,o,pa in maps if 'libc-2.31.so' in pa)
        self.hlo,self.hhi=[(a,b) for a,b,pm,o,pa in maps if pa=='[heap]'][0]
        self.pm=open(f'/proc/{pid}/pagemap','rb')
        if ssh is None:
            ssh=paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh.connect('166.111.238.97',username='uisrc',password='root',timeout=10)
        self.ssh=ssh
        self.arena=self.base+0x1ecb80
    def pa(self,va):
        self.pm.seek((va>>12)*8); d=self.pm.read(8)
        if len(d)<8: return None
        e=struct.unpack('<Q',d)[0]
        if not (e>>63): return None
        pfn=e&((1<<55)-1)
        return None if pfn==0 else ((pfn<<12)|(va&0xfff))
    def dma(self,vas):
        args=[]
        for v in vas:
            p=self.pa(v)
            if p is None: return None
            args.append(f'{p:#x}:8')
        _in,so,_se=self.ssh.exec_command('python3 /tmp/read_multi.py '+' '.join(args),timeout=20)
        o={}
        for line in so.read().decode().splitlines():
            if ':' in line:
                i,h=line.split(':',1); o[int(i)]=int.from_bytes(bytes.fromhex(h[:16]),'little')
        return [o.get(i) for i in range(len(vas))]
    def verdict(self):
        """single fast snapshot: head + up to 4 chain hops, cycle check"""
        r=self.dma([self.arena+0x10])
        if not r or r[0] is None: return 'error'
        head=r[0]
        if head==0: return 'clean'
        seen={head}; chain=[head]; h=head
        for _ in range(4):
            if not (self.hlo<=h<self.hhi): return 'suspicious'   # outside heap
            r=self.dma([h+0x10])
            if not r or r[0] is None: return 'error'
            fd=r[0]
            if fd==0: return 'clean'
            if fd in seen: return 'suspicious'
            if not (self.hlo<=fd<self.hhi): return 'suspicious'
            seen.add(fd); chain.append(fd); h=fd
        return 'clean'
