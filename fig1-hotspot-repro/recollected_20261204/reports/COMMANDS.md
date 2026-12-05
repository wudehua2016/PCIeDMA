# 2026-12-04 重采命令记录

所有路径以本机为准。原始数据与报告在
`/home/riscv/PCIeDMA/fig1-hotspot-repro/recollected_20261204/`。

## 0. 编译（面板 a/c 的攻击/工作集程序）

```bash
cd /home/riscv/PCIeDMA/fig1-hotspot-repro
./run_repro.sh --stage build
```

## 1. 面板 (a)：heap spraying

```bash
cd /tmp/opencode
SERIES_PREFIX=spray2 SERIES_DUR=8 python3 \
  /home/riscv/PCIeDMA/fig1-hotspot-repro/code/attack-hotspots-code/collect2.py \
  h1k_256:/tmp/opencode/ws_h1k_256:2 \
  h10k_256:/tmp/opencode/ws_h10k_256:2 \
  h100k_32:/tmp/opencode/ws_h100k_32:2 \
  h10k_4k:/tmp/opencode/ws_h10k_4k:2 \
  m1k_256:/tmp/opencode/ws_m1k_256:2 \
  m10k_4k:/tmp/opencode/ws_m10k_4k:2 \
  h10k_hold:/tmp/opencode/ws_h10k_hold:2
```

分析：`verify_a` 同款口径（`chunk*`，2.25–4.5 s，cold 中位数基线，Δ≥5）。

## 2. 面板 (c)：clean 环境

采集前停止服务，采集后恢复：

```bash
sudo -n systemctl stop nginx redis-server mysql
```

```bash
cd /tmp/opencode
SERIES_PREFIX=timeseries7 SERIES_DUR=8 python3 \
  /home/riscv/PCIeDMA/fig1-hotspot-repro/code/attack-hotspots-code/collect2.py \
  tcache:/tmp/opencode/a_tcache:3 \
  fastbin:/tmp/opencode/a_fastbin:3 \
  unlink:/tmp/opencode/a_unlink:3 \
  spirit:/tmp/opencode/a_spirit:3 \
  largebin:/tmp/opencode/a_largebin:3 \
  idle:/tmp/opencode/w_idle:3 \
  benign:/tmp/opencode/w_benign:3 \
  benign_fb:/tmp/opencode/w_benign_fb:3

SERIES_PREFIX=timeseries7 SERIES_DUR=8 python3 \
  /home/riscv/PCIeDMA/fig1-hotspot-repro/code/attack-hotspots-code/collect_stack.py \
  stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:3 \
  stack02:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/02-overwrite-ret:easy02:3 \
  overflow1:/tmp/opencode/overflowme_hold:overflow1:3

REPS=3 SERIES_PREFIX=timeseries7 python3 \
  /home/riscv/PCIeDMA/fig1-hotspot-repro/code/attack-hotspots-code/collect_busy.py
```

```bash
sudo -n systemctl start nginx redis-server mysql
```

分析：

```bash
python3 /home/riscv/PCIeDMA/fig1-hotspot-repro/code/attack-hotspots-code/analyze_clean6.py \
  --prefix timeseries7 \
  --data-dir /home/riscv/PCIeDMA/fig1-hotspot-repro/recollected_20261204/clean \
  --fig-dir /home/riscv/PCIeDMA/fig1-hotspot-repro/recollected_20261204/reports/clean_figs \
  --json /home/riscv/PCIeDMA/fig1-hotspot-repro/recollected_20261204/reports/clean7_summary.json
```

## 3. 面板 (b)：audited r005 逐行配对

大页与镜像：

```bash
sudo -n sysctl -w vm.nr_hugepages=200
sudo -n mount -t hugetlbfs none /mnt/hugetlbfs   # 若尚未挂载
sudo -n truncate -s 128M /mnt/hugetlbfs/evset.img
sudo -n chmod 666 /mnt/hugetlbfs/evset.img
```

重建 evset（目标本轮落在 set 596 / s0_cbox8）：

```bash
cd /home/riscv/nanoBench/reload_refresh
sudo -n env LD_LIBRARY_PATH=/home/riscv/nanoBench/reload_refresh \
  python3 build_evset.py --image /mnt/hugetlbfs/evset.img --cpu 4 --no-model \
  --out /tmp/opencode/evset_r005.txt --flush-out /tmp/opencode/flush_r005.txt
```

每个 rep 起一个 fresh holder：

```bash
W=/tmp/opencode/dma_measure_r005
sudo -n taskset -c 6 python3 \
  /home/riscv/nanoBench/data/attack-hotspots-code/dma_addr_gate_r003.py resolve \
  --outdir $W/rep1/gate --image /mnt/hugetlbfs/evset.img \
  --evset /tmp/opencode/evset_r005.txt --hold-seconds 0
```

等 `$W/rep1/gate/READY` 出现后跑三组；`run_group.sh` 使用 r004 的
audited 流程（verify-live → emit-plan → flush → stimulus → board probe）：

```bash
cd $W
bash run_group.sh rep1 idle    15
bash run_group.sh rep1 attack  15
bash run_group.sh rep1 control 15
```

分析：

```bash
python3 /home/riscv/nanoBench/data/attack-hotspots-code/dma_runs_r004/analyze_dma_r004.py \
  /home/riscv/PCIeDMA/fig1-hotspot-repro/recollected_20261204/dma_r005 \
  /home/riscv/PCIeDMA/fig1-hotspot-repro/recollected_20261204/dma_r005/analysis
```

面板 (b) 的数值用 `analysis/per_line.csv` 的 `mean` 列，按
`verify_b` 同款方法（每行先跨 rep 取中位，再跨 20 行取中位）计算。
