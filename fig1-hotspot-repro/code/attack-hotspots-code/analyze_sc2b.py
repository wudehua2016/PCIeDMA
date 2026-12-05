#!/usr/bin/env python3
"""Per-line baseline analysis: removes region/NUMA offsets, keeps activity."""
import argparse, csv, statistics
from collections import defaultdict
from pathlib import Path
import numpy as np, matplotlib
matplotlib.use('Agg'); import matplotlib.pyplot as plt

BASE=Path('/home/riscv/paper/20250916-dma/upload')
T0,T1=2.25,4.5
CASES=['none','benign','fr','pph','rr']
NICE={'none':'victim idle','benign':'benign access','fr':'Flush+Reload','pph':'Prime+Probe','rr':'Reload+Refresh'}
def grp(l):
    if l=='target': return 'target'
    if l.startswith('ev_'): return 'ev'
    if l.startswith('fl_'): return 'fl'
    if l.startswith('cold'): return 'cold'
    return None
def per_line(path):
    br=defaultdict(list); rt={}
    for r in csv.DictReader(open(path)):
        k=int(r['round']); rt[k]=float(r['time']); br[k].append((r['label'],r['class'],int(r['rtt'])))
    out=defaultdict(list)
    for k,s in br.items():
        cold=[x[2] for x in s if x[1].startswith('cold')]
        if not cold: continue
        b=statistics.median(cold)
        for l,c,rtt in s:
            if T0<=rt[k]<T1: out[l].append(int(rtt-b))
    return {l: statistics.median(v) for l,v in out.items()}
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--prefix',default='sc2'); a=ap.parse_args()
    data={}
    for c in CASES:
        ps=sorted(BASE.joinpath('data').glob(f'{a.prefix}_{c}_[0-9]*.csv'))
        if ps:
            acc=defaultdict(list)
            for p in ps:
                for l,v in per_line(p).items(): acc[l].append(v)
            data[c]={l:statistics.median(v) for l,v in acc.items()}
    base=data.get('none',{})
    print('per-line baseline = median under "victim idle"; values below are (this run - baseline)\n')
    print(f'{"case":18s}{"group":7s}{"lines":>6s}{"group med":>11s}{"per-line spread":>18s}')
    print('-'*64)
    rows={}
    for c in CASES:
        if c not in data: continue
        g=defaultdict(list)
        for l,v in data[c].items():
            k=grp(l)
            if k and l in base: g[k].append(v-base[l])
        rows[c]=g
        for k in ('target','ev','fl'):
            if not g[k]: continue
            v=sorted(g[k])
            print(f'{NICE[c]:18s}{k:7s}{len(v):6d}{statistics.median(v):+11.1f}   {v[0]:+5.0f} .. {v[-1]:+5.0f}')
        print()
    plt.rcParams.update({'font.size':7,'axes.spines.right':False,'axes.spines.top':False,'savefig.dpi':300})
    fig,(ax1,ax2)=plt.subplots(1,2,figsize=(7.2,2.7),gridspec_kw={'width_ratios':[1,1.1]})
    names=[c for c in CASES if c in rows]; x=np.arange(len(names)); w=0.26
    for i,k in enumerate(('target','ev','fl')):
        vals=[statistics.median(rows[c][k]) if rows[c].get(k) else 0 for c in names]
        ax1.bar(x+(i-1)*w, vals, w, label=k)
    ax1.axhline(0,color='0.4',lw=0.8); ax1.set_xticks(x)
    ax1.set_xticklabels([NICE[c] for c in names],rotation=20,ha='right',fontsize=6.5)
    ax1.set_ylabel('median shift vs idle (cycles)')
    ax1.yaxis.grid(True,ls=':',color='0.88'); ax1.set_axisbelow(True); ax1.legend(fontsize=6)
    ax1.set_title('(a) group-level shift after per-line baseline',fontsize=7.5)
    for c in names:
        v=rows[c].get('ev',[])
        if v: ax2.scatter([c]*len(v), v, s=10)
    ax2.axhline(0,color='0.4',lw=0.8); ax2.set_ylabel('eviction line shift (cycles)')
    ax2.set_xticks(range(len(names))); ax2.set_xticklabels([NICE[c] for c in names],rotation=20,ha='right',fontsize=6.5)
    ax2.set_title('(b) per-line spread of the 20 eviction lines',fontsize=7.5)
    fig.tight_layout()
    out=BASE/'figs/sc2b_hotspot_zh.png'
    fig.savefig(out,bbox_inches='tight',pad_inches=0.06); fig.savefig(out.with_suffix('.pdf'),bbox_inches='tight',pad_inches=0.06)
    print('wrote',out)
if __name__=='__main__': main()
