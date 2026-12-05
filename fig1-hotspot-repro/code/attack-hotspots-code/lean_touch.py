import ctypes,os,time
from pathlib import Path
IMG='/mnt/hugetlbfs/evset.img'; SIZE=128<<20
libc=ctypes.CDLL('libc.so.6',use_errno=True); libc.mmap.restype=ctypes.c_void_p
libc.mmap.argtypes=[ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int,ctypes.c_int,ctypes.c_int,ctypes.c_long]
fd=os.open(IMG,os.O_RDWR); buf=libc.mmap(None,SIZE,3,0x01,fd,0)
offs=[int(x,16) for x in open('/home/riscv/nanoBench/reload_refresh/cands_offsets.txt').read().split()]
t0=time.time()
while time.time()-t0<8:
    for o in offs:
        ctypes.cast(buf+o, ctypes.POINTER(ctypes.c_ubyte))[0] ^= 1
    time.sleep(0.001)
