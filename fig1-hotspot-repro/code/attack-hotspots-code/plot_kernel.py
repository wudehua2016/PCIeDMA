import csv,statistics
from collections import defaultdict
from pathlib import Path
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
B=Path('/home/riscv/paper/20250916-dma/upload/data')
def load(p):
    br=defaultdict(list); rt={}
    for r in csv.DictReader(open(p)):
        k=int(r['round']); rt[k]=float(r['time']); br[k].append((r['label'],r['class'],int(r['rtt'])))
    L=defaultdict(list)
    for k,s in br.items():
        b=statistics.median([x[2] for x in s])
        for l,c,rtt in s:
            if 2.0<=rt[k]<13.0: L[l].append(rtt-b)
    return {l:statistics.median(v) for l,v in L.items()}
res={}
cls={}
for cond in ('none','build','attack'):
    acc=defaultdict(list)
    for p in sorted(B.glob(f'k1_{cond}_*.csv')):
        for l,m in load(p).items(): acc[l].append(m)
    res[cond]={l:statistics.mean(v) for l,v in acc.items()}
for r in csv.DictReader(open(sorted(B.glob('k1_none_*.csv'))[0])): cls[r['label']]=r['class']
names=sorted(res['none'], key=lambda l: res['attack'].get(l,0)-res['none'][l])
d1=[res['build'][l]-res['none'][l] for l in names]
d2=[res['attack'][l]-res['none'][l] for l in names]
plt.rcParams.update({'font.size':6.5,'axes.spines.right':False,'axes.spines.top':False,'savefig.dpi':300})
fig,ax=plt.subplots(figsize=(7.2,3.2))
y=range(len(names))
ax.barh([i+0.2 for i in y],d1,0.38,label='build (millions of syscalls)',color='#2c6fbb')
ax.barh([i-0.2 for i in y],d2,0.38,label='attack (UDP ~10 kHz)',color='#b64342')
ax.axvline(0,color='0.4',lw=0.8)
ax.set_yticks(list(y)); ax.set_yticklabels([f'{n}  [{cls.get(n,"")}]' for n in names],fontsize=5.8)
ax.set_xlabel('median RTT shift vs idle (cycles)')
ax.set_xlim(-3,3); ax.xaxis.grid(True,ls=':',color='0.88'); ax.set_axisbelow(True)
ax.legend(fontsize=6,loc='lower right')
ax.set_title('Kernel text lines: no condition-dependent change (all |Δ| ≤ 1.5 cycles)',fontsize=7.5)
fig.tight_layout(); out=Path('/home/riscv/paper/20250916-dma/upload/figs/k1_kernel_text_zh.png')
fig.savefig(out,bbox_inches='tight',pad_inches=0.06); fig.savefig(out.with_suffix('.pdf'),bbox_inches='tight',pad_inches=0.06)
print('wrote',out)
print('max |build-idle|', max(abs(x) for x in d1), ' max |attack-idle|', max(abs(x) for x in d2))
