#!/usr/bin/env python3
"""多轮 2MB 块跳跃扫描（论文方法，283 轮），带自动通道恢复。
用法: run_kernel_blocks.py <blocks.txt> <rounds> <port>
"""
import subprocess, sys, os, time

BLOCKS = sys.argv[1]
N = int(sys.argv[2]) if len(sys.argv) > 2 else 283
PORT = sys.argv[3] if len(sys.argv) > 3 else '9903'
OUTDIR = '/tmp/kernel_blocks'
os.makedirs(OUTDIR, exist_ok=True)
CLIENT = '/home/riscv/PCIeDMA/scripts/tcp/dma_client.py'


def recover():
    """AER 失败后恢复通道：setpci + 驱动重载"""
    print('   [recover] setpci COMMAND.w=0x0006 ...', flush=True)
    subprocess.run(['sudo', 'setpci', '-s', '02:00.0', 'COMMAND.w=0x0006'],
                   capture_output=True, timeout=30)
    subprocess.run(['ssh', 'pciefpga',
                    'sudo rmmod zc_dma_mem; sleep 1; sudo insmod /home/uisrc/zc_dma_mem.ko'],
                   capture_output=True, timeout=60)
    time.sleep(1)


n_blocks = sum(1 for ln in open(BLOCKS) if ln.strip())
print(f"blocks={n_blocks} rounds={N} port={PORT}", flush=True)
t_start = time.time()
done = 0
for i in range(N):
    out = f'{OUTDIR}/round_{i}.csv'
    for attempt in range(3):
        t0 = time.time()
        r = subprocess.run([sys.executable, CLIENT, 'blocks', BLOCKS,
                            '--out', out, '--port', PORT],
                           capture_output=True, text=True, timeout=300)
        dt = time.time() - t0
        # 结果在 out 文件里（--out 模式下 stdout 为空）
        try:
            fdata = open(out).read()
        except OSError:
            fdata = ''
        ok = 'DONE n=' in fdata and 'errs=0' in fdata
        if ok:
            done += 1
            break
        print(f'round {i} attempt {attempt}: FAILED rc={r.returncode} '
              f'{r.stdout.strip()[-120:]} {r.stderr.strip()[-80:]}', flush=True)
        recover()
    else:
        print(f'round {i}: 3 attempts failed, giving up', flush=True)
        sys.exit(1)
    if i % 10 == 0 or i == N - 1:
        el = time.time() - t_start
        eta = el / (i + 1) * (N - i - 1)
        print(f'round {i}/{N} ok, {dt:.1f}s/轮, 累计 {el:.0f}s, ETA {eta:.0f}s', flush=True)
print(f'ALL_ROUNDS_DONE ok={done}/{N}', flush=True)
