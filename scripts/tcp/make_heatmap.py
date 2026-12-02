#!/usr/bin/env python3.8
"""论文图 8 风格热图：2MB 块 × LLC 驻留比例（283 轮采样）
输出: <outdir>/llc_heatmap.png（全范围热图 + 内核段放大图）
"""
import csv, glob, collections, sys
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

OUTDIR = sys.argv[1] if len(sys.argv) > 1 else '/tmp/kernel_blocks'
SAVEPATH = sys.argv[2] if len(sys.argv) > 2 else '/home/riscv/PCIeDMA/results/llc_heatmap.png'
THRESH = 100

blocks = collections.defaultdict(lambda: [0, 0])
n_rounds = 0
for f in sorted(glob.glob(f'{OUTDIR}/round_*.csv')):
    n_rounds += 1
    with open(f) as fh:
        for row in csv.reader(fh):
            if len(row) == 2 and row[0][0] in '0123456789abcdef':
                a, rtt = int(row[0], 16), int(row[1], 16)
                blocks[a][0 if rtt < THRESH else 1] += 1

allb = sorted(blocks)
ratio = np.array([blocks[a][0] / (blocks[a][0] + blocks[a][1]) for a in allb], dtype=float)
addr_gb = np.array([a / 1e9 for a in allb])

KCODE_LO, KCODE_HI = 0x2ed800000 / 1e9, 0x2ee802401 / 1e9
KDATA = 0x2ef600000 / 1e9

fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 6), gridspec_kw={'height_ratios': [1.2, 1]},
                               constrained_layout=True)

# --- 上半：全范围 4GB-30GB 热图条带（1 列 = 1 个 2MB 块） ---
img = np.tile(ratio, (40, 1))
ax1.imshow(img, aspect='auto', cmap='viridis', vmin=0, vmax=1,
           extent=[addr_gb[0], addr_gb[-1], 0, 1])
ax1.axvspan(KCODE_LO, KCODE_HI, color='red', alpha=0.25, lw=0)
ax1.axvline(KCODE_LO, color='red', lw=1.2, ls='--')
ax1.axvline(KCODE_HI, color='red', lw=1.2, ls='--')
ax1.annotate(f'Kernel code\n{KCODE_LO:.2f}-{KCODE_HI:.2f} GB\n(0x2ed800000-0x2ee802401)',
             xy=(KCODE_LO, 0.85), xytext=(KCODE_LO - 1.2, 0.62),
             fontsize=9, color='red', arrowprops=dict(arrowstyle='->', color='red'))
ax1.axvline(KDATA, color='orange', lw=1.2, ls='--')
ax1.annotate('Kernel data\n0x2ef600000', xy=(KDATA, 0.75), xytext=(KDATA + 0.6, 0.45),
             fontsize=9, color='orange', arrowprops=dict(arrowstyle='->', color='orange'))
ax1.annotate('hot cluster ~17.7GB\n(0x46f6-0x46fc, 93-100%)',
             xy=(0x46f800000 / 1e9, 0.9), xytext=(0x46f800000 / 1e9 + 0.3, 0.35),
             fontsize=9, color='white', arrowprops=dict(arrowstyle='->', color='white'))
ax1.set_yticks([])
ax1.set_xlim(4, 30)
ax1.set_xlabel('Physical address (GB)')
ax1.set_title(f'LLC residency heatmap: {n_rounds} rounds x {len(allb)} blocks (2MB), '
              f'{len([a for a in allb if blocks[a][0]/(sum(blocks[a]))>0.5])} hot blocks ({len([a for a in allb if blocks[a][0]/(sum(blocks[a]))>0.5])/len(allb)*100:.2f}%)')
sm = plt.cm.ScalarMappable(cmap='viridis', norm=plt.Normalize(0, 1))
fig.colorbar(sm, ax=ax1, label='LLC-resident ratio', pad=0.01, fraction=0.02)

# --- 下半：内核代码段 9 块放大（柱状 + 标注） ---
kb = [b for b in allb if KCODE_LO * 1e9 - 1 <= b <= KCODE_HI * 1e9 + 0x200000]
kb_ratio = [blocks[b][0] / sum(blocks[b]) * 100 for b in kb]
kb_labels = [f'{b/1e9:.3f}' for b in kb]
colors = ['#d62728' if r > 90 else '#ff7f0e' if r > 40 else '#1f77b4' for r in kb_ratio]
ax2.bar(range(len(kb)), kb_ratio, color=colors)
ax2.set_xticks(range(len(kb)))
ax2.set_xticklabels([f'{b:#x}' for b in kb], rotation=30, ha='right', fontsize=8)
ax2.set_ylabel('Resident ratio (%)')
ax2.set_title('Kernel code segment blocks (0x2ee8 = return-thunk/softirq tail, 100%)')
for i, r in enumerate(kb_ratio):
    ax2.text(i, r + 2, f'{r:.0f}%', ha='center', fontsize=8)
ax2.annotate('__x86_return_thunk\n__do_softirq\n(indirect thunks)', xy=(8, kb_ratio[-1]),
             xytext=(7.4, 60), fontsize=8,
             arrowprops=dict(arrowstyle='->'))
ax2.set_ylim(0, 110)

fig.savefig(SAVEPATH, dpi=150)
print('saved:', SAVEPATH)
print(f'rounds={n_rounds} blocks={len(allb)} '
      f'hot={sum(1 for r in ratio if r > 0.5)} ({sum(1 for r in ratio if r > 0.5)/len(allb)*100:.2f}%)')
