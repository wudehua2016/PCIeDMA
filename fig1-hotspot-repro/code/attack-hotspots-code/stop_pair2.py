import os,signal,subprocess,sys,time,paramiko
from collections import Counter
sys.path.insert(0,'/tmp/opencode')
from fast_verdict import Reader
N=int(os.environ.get('N','10'))
ssh=paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97',username='uisrc',password='root',timeout=10)
for name,binary in (('fastbin(attack)','/tmp/opencode/w_fastbin'),
                    ('benign_fb',     '/tmp/opencode/w_benign_fb'),
                    ('benign',        '/tmp/opencode/w_benign')):
    addr=f'/tmp/opencode/sp_{name.split("(")[0]}.txt'; go=addr+'.go'
    for f in (addr,go):
        if os.path.exists(f): os.unlink(f)
    p=subprocess.Popen(['taskset','-c','0',binary,addr,go],stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL,start_new_session=True)
    for _ in range(80):
        if os.path.exists(addr) and os.path.getsize(addr)>0: break
        time.sleep(0.05)
    open(go,'w').write('go'); time.sleep(1.5)
    R=Reader(p.pid,ssh=ssh); vs=[]
    for _ in range(N):
        try: os.kill(p.pid,signal.SIGSTOP)
        except ProcessLookupError: break
        vs.append(R.verdict())
        try: os.kill(p.pid,signal.SIGCONT)
        except ProcessLookupError: break
        time.sleep(0.05)
    try: os.killpg(os.getpgid(p.pid),signal.SIGKILL)
    except ProcessLookupError: pass
    p.wait(); time.sleep(0.4)
    c=Counter(vs)
    print(f'{name:16s} susp={c.get("suspicious",0):2d}/{N}  clean={c.get("clean",0):2d}  err={c.get("error",0):2d}',flush=True)
