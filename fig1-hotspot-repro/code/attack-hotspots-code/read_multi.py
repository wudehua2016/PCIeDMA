import os, fcntl, array, sys

fd = os.open('/dev/zc_dma_mem_0', os.O_RDWR)
for i, arg in enumerate(sys.argv[1:]):
    pa_s, ln_s = arg.split(':')
    pa = int(pa_s, 16)
    n = int(ln_s)
    os.lseek(fd, pa, os.SEEK_SET)
    data = os.read(fd, n)
    print(f'{i}:{data.hex()}', flush=True)
