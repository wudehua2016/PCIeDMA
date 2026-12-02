#!/usr/bin/env python3
"""多轮细扫内核代码段（64B 步长），结果合并到 /tmp/kernel_sweeps/"""
import subprocess, os, sys, time

START = '0x2ed800000'
END = '0x2ee802401'
STEP = '0x40'
N_SWEEPS = int(sys.argv[1]) if len(sys.argv) > 1 else 4
OUTDIR = '/tmp/kernel_sweeps'
os.makedirs(OUTDIR, exist_ok=True)
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'

for i in range(N_SWEEPS):
    out = f'{OUTDIR}/sweep_{i}.csv'
    t0 = time.time()
    r = subprocess.run([sys.executable, CLIENT, 'scan', START, END, STEP, '--out', out],
                       capture_output=True, text=True, timeout=300)
    dt = time.time() - t0
    n = sum(1 for ln in open(out) if ln and ln[0] in '0123456789abcdef')
    print(f'sweep {i}: {n} 样本, {dt:.1f}s, rc={r.returncode} {r.stdout.strip()[:80]} {r.stderr.strip()[:80]}', flush=True)
    if r.returncode != 0:
        print('ABORT: 扫描失败，检查 PCIe 通道（setpci COMMAND.w=0x0006）', flush=True)
        sys.exit(1)
print('ALL_SWEEPS_DONE', flush=True)
