import os,fcntl,array,sys,time
path=sys.argv[1]; dur=float(sys.argv[2]); interval=float(sys.argv[3])
targets=[]
for l in open(path):
    p=l.strip().split(',')
    if len(p)==3: targets.append(int(p[2],16))
fd=os.open('/dev/zc_dma_mem_0',os.O_RDWR); buf=array.array('I',[0])
t0=time.time(); n=0
while time.time()-t0<dur:
    for pa in targets:
        os.lseek(fd,pa,os.SEEK_SET); os.read(fd,8); fcntl.ioctl(fd,0x8004cc03,buf,True)
        n+=1
        if interval>0: time.sleep(interval)
        if time.time()-t0>=dur: break
print(f'probes={n} elapsed={time.time()-t0:.2f} us_per_probe={1e6*(time.time()-t0)/max(1,n):.1f}')
