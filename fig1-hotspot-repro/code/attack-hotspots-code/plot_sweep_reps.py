import csv,statistics
from collections import defaultdict
from pathlib import Path
import numpy as np, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt
BASE=Path('/home/riscv/paper/20250916-dma/upload'); D=5
PH=['none','build','attack']; NICE={'none':'before (idle)','build':'during reduction','attack':'after (attack)'}
def buckets(p):
    br=defaultdict(list); rt={}
    for r in csv.DictReader(open(p)):
        k=int(r['round']); rt[k]=float(r['time']); br[k].append((r['label'],r['class'],int(r['rtt'])))
    out=defaultdict(list)
    for k,s in br.items():
        cold=[x[2] for x in s if x[1]=='cold']
        if not cold: continue
        b=statistics.median(cold); t=rt[k]
        for l,c,rtt in s:
            if l.startswith('g'): out[round(t*4)/4].append(1 if (b-rtt)>=D else 0)
    return {k:100*sum(v)/len(v) for k,v in out.items()}
plt.rcParams.update({'font.size':7,'axes.spines.right':False,'axes.spines.top':False,'savefig.dpi':300})
fig,(ax1,ax2)=plt.subplots(1,2,figsize=(7.4,2.7),gridspec_kw={'width_ratios':[1.5,1]})
cols={'none':'#7f7f7f','build':'#2c6fbb','attack':'#b64342'}
for ph in PH:
    bs=[buckets(f'{BASE}/data/sc5_{ph}_{r}.csv') for r in range(1,6)]
    keys=sorted(set(k for b in bs for k in b))
    m=[statistics.mean(b.get(k,0) for b in bs) for k in keys]
    lo=[min(b.get(k,0) for b in bs) for k in keys]
    hi=[max(b.get(k,0) for b in bs) for k in keys]
    ax1.plot(keys,m,marker='o',ms=2.5,lw=1.0,color=cols[ph],label=NICE[ph])
    ax1.fill_between(keys,lo,hi,color=cols[ph],alpha=0.12)
ax1.set_xlabel('time in probe window (s)'); ax1.set_ylabel('grid hot lines (%)')
ax1.set_ylim(-0.5,13); ax1.yaxis.grid(True,ls=':',color='0.88'); ax1.set_axisbelow(True)
ax1.legend(fontsize=6); ax1.set_title('(a) 0.25 s buckets, mean and min-max over 5 reps',fontsize=7.5)
for i,ph in enumerate(PH):
    vals=[]
    for r in range(1,6):
        b=buckets(f'{BASE}/data/sc5_{ph}_{r}.csv')
        bs=[b[k] for k in b]; vals.append(statistics.mean(bs) if bs else 0)
    ax2.scatter([i]*len(vals),vals,s=18,color=cols[ph],zorder=3)
    ax2.hlines(statistics.mean(vals),i-0.25,i+0.25,color='k',lw=1.2)
ax2.set_xticks(range(3)); ax2.set_xticklabels(['before','during\nreduction','after\n(attack)'],fontsize=6.5)
ax2.set_ylabel('full-window hot (%)'); ax2.set_ylim(-0.1,1.5)
ax2.yaxis.grid(True,ls=':',color='0.88'); ax2.set_axisbelow(True)
ax2.set_title('(b) per-rep full-window mean',fontsize=7.5)
fig.tight_layout(); out=BASE/'figs/sc5_sweep_reps_zh.png'
fig.savefig(out,bbox_inches='tight',pad_inches=0.06); fig.savefig(out.with_suffix('.pdf'),bbox_inches='tight',pad_inches=0.06)
print('wrote',out)
