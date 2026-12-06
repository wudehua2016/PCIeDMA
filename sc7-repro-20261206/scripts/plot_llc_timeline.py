import csv, statistics
from pathlib import Path
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
TL=Path('/home/riscv/PCIeDMA/sc7-repro-20261206/llc_tl'); OUT=Path('/home/riscv/PCIeDMA/sc7-repro-20261206/figs')
runs=[('build (reduction)','build.csv','#b64342'),
      ('benign 128 MB new','new.csv','#7f7f7f'),
      ('benign 128 MB streaming','stream.csv','#9ecae1'),
      ('benign 32 MB fitting LLC','fit.csv','#2c6fbb')]
plt.rcParams.update({'font.size':7,'axes.spines.right':False,'axes.spines.top':False,'savefig.dpi':300})
fig,(a1,a2)=plt.subplots(1,2,figsize=(7.4,2.7),gridspec_kw={'width_ratios':[1.5,1]})
stats=[]
for name,f,c in runs:
    r=[(float(x),int(y)) for x,y in list(csv.reader(open(TL/f)))[1:]]
    if not r: continue
    a1.plot([t for t,_ in r],[v/1e6 for _,v in r],color=c,lw=1.1,label=name)
    peak=max(v for _,v in r); above=sum(0.02 for _,v in r if v>10<<20)
    stats.append((name,peak/1e6,above))
a1.axhline(35,ls='--',lw=0.7,color='0.5'); a1.text(8,33.2,'LLC = 35 MB',fontsize=5.8,color='0.35')
a1.set_xlabel('time (s)'); a1.set_ylabel('LLC occupancy (MB)'); a1.set_xlim(0,20); a1.set_ylim(0,40)
a1.yaxis.grid(True,ls=':',color='0.88'); a1.set_axisbelow(True)
a1.legend(fontsize=5.8,loc='upper right'); a1.set_title('(a) RDT/CMT occupancy during each phase',fontsize=7.5)
names=[s[0] for s in stats]+['attack steady state']
peaks=[s[1] for s in stats]+[0.27]
a2.barh(range(len(names)),peaks,color=['#b64342','#7f7f7f','#9ecae1','#2c6fbb','#d17a22'])
a2.set_yticks(range(len(names))); a2.set_yticklabels(names,fontsize=5.8)
a2.set_xlabel('peak LLC occupancy (MB)'); a2.set_xlim(0,40)
for i,v in enumerate(peaks): a2.text(v+0.6,i,f'{v:.1f}',va='center',fontsize=5.8)
a2.xaxis.grid(True,ls=':',color='0.88'); a2.set_axisbelow(True)
a2.set_title('(b) peak per phase',fontsize=7.5)
fig.tight_layout(); out=OUT/'sc7_llc_occupancy_zh.png'
fig.savefig(out,bbox_inches='tight',pad_inches=0.06); fig.savefig(out.with_suffix('.pdf'),bbox_inches='tight',pad_inches=0.06)
print('wrote',out)
for n,p,a in stats: print(f'{n:28s} peak {p:5.1f} MB  >10MB {a:4.1f}s')
