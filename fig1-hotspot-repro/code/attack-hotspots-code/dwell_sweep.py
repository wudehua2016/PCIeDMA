import os,signal,subprocess,sys,time,paramiko
from collections import Counter
sys.path.insert(0,'/tmp/opencode')
from fast_verdict import Reader
N=int(os.environ.get('N','10'))
ssh=paramiko.SSHClient(); ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('166.111.238.97',username='uisrc',password='root',timeout=10)
for dw in [0,1000,5000,20000,100000,500000]:
    p=subprocess.Popen(['taskset','-c','0','/tmp/opencode/w_fastbin_dwell',str(dw)],
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
    time.sleep(1.2)
    vs=[]
    try:
        R=Reader(p.pid,ssh=ssh)
        vs=[R.verdict() for _ in range(N)]
    except Exception as e:
        print('  err',repr(e),flush=True); vs=['error']*N
    try: os.killpg(os.getpgid(p.pid),signal.SIGKILL)
    except ProcessLookupError: pass
    p.wait(); time.sleep(0.4)
    c=Counter(vs)
    print(f'dwell={dw/1000:7.1f}ms  suspicious={c.get("suspicious",0):2d}/{N}  clean={c.get("clean",0):2d}  error={c.get("error",0):2d}',flush=True)
