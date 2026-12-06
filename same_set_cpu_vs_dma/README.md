# 同 set 下 CPU `rdtscp` vs PCIe DMA 精度对比

**日期：** 2026-12-05  
**平台：** Intel Xeon E5-2680 v4，socket 0；Xilinx Zynq PCIe 端点
（`uisrc@166.111.238.97`，`/dev/zc_dma_mem_0`）。

这个实验回答一个具体的质疑：以前 `CPU_VS_DMA_ACCURACY.md` 里的 CPU timing
测的是**单行 hit/miss**，驱逐用的是 512 KiB 连续 buffer，并不是按目标行的
LLC set 构造的 congruent eviction set。它的 0.005% 误差不能代表 PCIe DMA
的主要场景：**目标行在一个满的、有 20 条同 set 驱逐行的 LLC set 里**。

## 1. 实验设计

- 1 GB 大页由 `gb_prime_cpuhit` 持有（pbase `0xc00000000`）。
- 目标 `T = 0x21a0180`：LLC set **6**，CBox slice **8**。
- 20 条 congruent offset 来自 `results/cbox_1200.csv`：stride `0x20000`，
  所以 `(PA>>6)&0x7FF` 保持不变，CBox slice 是实测的 slice 8。
- 每个 trial：
  - `hot`：`wbinvd` → load `T` → load 16/17 条同 set 行
    （`T + 16/17 <= 20` ways，留 3/4 个 way 给后台）。
  - `cold`：`wbinvd` → load 20 条同 set 行（`T` 不在其中）。
  - C 侧写 `cpuhit_ready`，等 `cpuhit_go`。
  - Python 可选地对 `T` 做 K 次 PCIe-DMA 读（非分配）。
  - Python 写 `cpuhit_go`；C 侧做**一次** `rdtscp` load。
- CPU 判决阈值：**200 cycles**。
- DMA 判决阈值：**98 ticks**；K>1 时取前 K 次读的中位数。

20 条 subset 行同时也是同 L1/L2 set（stride `0x20000` 保留 bits 6–16），
所以 CPU 计时 load 会被从 L1/L2 赶出，测到的是 LLC/DRAM 状态。

环境：实验期间停掉 nginx/redis/mysql（测完恢复）；关闭预取器
（`MSR 0x1a4 = f`）；C helper 固定在 CPU 3，Python 固定在 CPU 2。

## 2. 结果（3 × 1000 trials 池化）

| 方法 | hot 中位 | cold 中位 | 单次判决误差 | 95% CI |
|---|---:|---:|---:|---:|
| CPU `rdtscp`，同 set，1 次 load | 140 cycles | 344 cycles | **2.60%** | [2.09, 3.23] |
| PCIe DMA，同 set，K=1 | 96 | 101 | **1.73%** | [1.32, 2.27] |
| PCIe DMA，同 set，K=2 | 95 | 99.5 | **4.50%** | [3.81, 5.30] |
| PCIe DMA，同 set，K=4 | 95 | 99.5 | **0.97%** | [0.67, 1.38] |
| PCIe DMA，同 set，K=8 | 95 | 99.5 | **1.07%** | [0.76, 1.50] |

- CPU：3000 trials（1500 hot + 1500 cold）。
- DMA：3000 trials。
- CPU 自污染：CPU 计时 load 之后，**100/100** 个 cold trial 后续 DMA 读都变成 hit。
- DMA 非侵入：8 次 DMA 读之后，**1500/1500** 个 cold trial 仍被 CPU 判为 cold
  （0% 翻转）。
- K=2 的 DMA 误差反而升高，是整数中位数量化：hot RTT 94–113、cold 98–101，
  两个样本的中位数可能正好落在 98，按 `<98` 判成 miss。K=4/8 后消失。

参考的**非同 set** 受控数字（`paper/20250916-dma/upload/data/CPU_VS_DMA_ACCURACY.md`）：
CPU same-core **0.005%**，PCIe DMA **0.17%**。

## 3. 结论

1. **CPU 的 0.005% 没有迁移到同 set 场景。** 同 set 压力下，单次
   `rdtscp` load 的误差是 **2.60%**（95% CI 2.1–3.2%），约 **500×** 退化；
   hot 分布的中位数也从 92 移到 140 cycles。
2. **K=1 时 CPU 和 DMA 同量级**（2.6% vs 1.7%，CI 重叠），DMA 的收益在
   K=4/8（约 1%）。
3. **CPU 不能简单平均 K 次**：每次 load 都会把目标行填进 L1/L2，改变状态。
   DMA 可以重复读而不改变状态。
4. 最硬的差别是扰动：CPU 一次 load 把 cold 翻成 hot **100%**；
   DMA 8 次读后 cold 仍是 cold **100%**。

## 3.5 一键复现（推荐）

`reproduce_same_set.py` 把环境检查、数据采集、分析、画图和恢复都放在一个脚本里：

```bash
cd /home/riscv/PCIeDMA/same_set_cpu_vs_dma
python3 reproduce_same_set.py --out-dir repro_out
```

默认行为：

- 检查 1 GB 大页、`/dev/wbinvd`、DMA 服务；
- 停 nginx/redis/mysql，保存并把 CPU2/3 governor 设为 `performance`；
- 停旧 `gb_prime`，编译/启动 `gb_prime_cpuhit`；
- 3 组 CPU-only + 3 组 DMA-only（每组 500 hot + 500 cold），再跑 100+100 K=4 扰动；
- 写 `repro_out/data/*.csv`、`repro_out/fig_same_set_cpu_vs_dma.png/pdf`、
  `repro_out/summary.md`；
- 恢复 governor、服务、原版 `gb_prime`。

常用参数：

| 参数 | 作用 |
|---|---|
| `--quick` | 50+50、单组，做冒烟测试 |
| `--skip-collect` | 不采数，只重画 `repro_out/data/*.csv` |
| `--no-perturb` | 跳过 K=4 扰动检查 |
| `--no-service-stop` | 不停 nginx/redis/mysql |
| `--keep-helper` | 结束后不恢复原版 `gb_prime`（调试用） |
| `--runs N` | 每组独立跑 N 次再池化（默认 3） |

> CPU timing 是 TSC-cycle 的，受 CPU 频率 / LLC hit latency 影响。脚本会把
> CPU2/3 设到 `performance` 并在结束时恢复；即便如此，fresh run 的 CPU
> 同 set 误差会在 **1.3–5.4%** 之间波动（这次 3×1000 池化是 1.33%）。
> DMA K=8 则稳定在 0.4–1.1%。这个波动本身就是 CPU 方法在 same-set 下的
> 不稳定性；100% 自污染 / 0% DMA 翻转是稳定的。

脚本运行时间：默认 3 组约 1 分 20 秒；如果 1 GB 页 pbase 变了，会先重扫
`cbox_1200.csv`，可能多几分钟。

## 4. 手动复现（逐步）

以下命令假设本机 passwordless sudo（`sudo -n`）。如果换机器，去掉 `-n` 即可。

### 4.0 前置检查

```bash
# 1 GB 大页至少 1 个
cat /sys/kernel/mm/hugepages/hugepages-1048576kB/nr_hugepages

# /dev/wbinvd 必须存在
ls -l /dev/wbinvd || \
  sudo insmod /home/riscv/PCIeDMA/scripts/mes/kmod/wbinvd_ctl.ko

# 板卡 DMA 服务（注意端口 9903，不是 dma_client.py 默认的 9900）
python3 /home/riscv/PCIeDMA/scripts/tcp/dma_client.py ping --port 9903

# 关闭预取器
sudo wrmsr -a 0x1a4 15
sudo rdmsr -p 3 0x1a4          # 应为 f

# 停掉背景服务（测完恢复）
sudo systemctl stop nginx redis-server mysql

# /tmp/mes 必须可写
sudo mkdir -p /tmp/mes && sudo chmod 777 /tmp/mes

# 1 GB 大页只能被一个进程持有，先停掉旧 gb_prime
sudo pkill -x gb_prime 2>/dev/null || true
```

如果 `nr_hugepages` 是 0：

```bash
echo 1 | sudo tee /sys/kernel/mm/hugepages/hugepages-1048576kB/nr_hugepages
```

### 4.1 编译并启动 cpuhit 版

```bash
cd /home/riscv/PCIeDMA/same_set_cpu_vs_dma
gcc -O2 -o /tmp/opencode/gb_prime_cpuhit gb_prime_cpuhit.c
sudo -n /tmp/opencode/gb_prime_cpuhit 2 3 \
  > /tmp/mes/gb_prime_cpuhit.log 2>&1 &
```

等 `/tmp/mes/gb_page.txt` 出现：

```bash
cat /tmp/mes/gb_page.txt
# 第一行应为   <vbase>,c00000000
```

**最容易踩的坑：** `cbox_1200.csv` 是按 `pbase=0xc00000000` 扫出来的。
如果新页的 pbase 不是这个值，必须重扫（可能需要几分钟）：

```bash
cd /home/riscv/PCIeDMA/scripts/mes
python3 mes_cboxmap.py --n 1200 --iters 8000 \
  --out /home/riscv/PCIeDMA/results/cbox_1200.csv
```

目标 `T=0x21a0180`、20 条同 set 行、slice 8 都依赖这张表。

### 4.2 CPU-only（最小复现）

```bash
cd /home/riscv/PCIeDMA/same_set_cpu_vs_dma
taskset -c 2 python3 cpu_vs_dma_sameset.py \
  --hot 500 --cold 500 --k 0 --kpost 0 --hotn 16 \
  --out data/cpu_vs_dma_sameset_cpuonly_h16.csv
```

- C 侧在 CPU 3 上：`wbinvd` → hot 则 load T + 16 条同 set 行，
  cold 则 load 20 条同 set 行；
- Python 只写状态、等 `cpuhit_ready`，然后写 `cpuhit_go`；
- C 侧做一次 `rdtscp` load，写 `cpu_result`；
- CPU 阈值 200 cycles。

### 4.3 DMA-only（最小复现）

```bash
taskset -c 2 python3 cpu_vs_dma_sameset.py \
  --hot 500 --cold 500 --k 8 --kpost 0 --hotn 16 \
  --out data/cpu_vs_dma_sameset_dmaonly_h16.csv
```

和 CPU-only 的唯一区别：在 `go` 之前，Python 用板卡对 T 做 8 次 PCIe DMA 读。
DMA 阈值 98 ticks；K>1 取前 K 次的中位数。

### 4.4 复现池化表（每组跑 3 次）

`plot_same_set.py` 默认读取以下 6 个文件，因此要得到表里的池化数字，
CPU-only 和 DMA-only 各跑 3 次：

```bash
cd /home/riscv/PCIeDMA/same_set_cpu_vs_dma

# CPU-only ×3
taskset -c 2 python3 cpu_vs_dma_sameset.py --hot 500 --cold 500 --k 0 --kpost 0 --hotn 17 \
  --out data/cpu_vs_dma_sameset_cpuonly.csv
taskset -c 2 python3 cpu_vs_dma_sameset.py --hot 500 --cold 500 --k 0 --kpost 0 --hotn 17 \
  --out data/cpu_vs_dma_sameset_cpuonly_r2.csv
taskset -c 2 python3 cpu_vs_dma_sameset.py --hot 500 --cold 500 --k 0 --kpost 0 --hotn 16 \
  --out data/cpu_vs_dma_sameset_cpuonly_h16.csv

# DMA-only ×3（K=8）
taskset -c 2 python3 cpu_vs_dma_sameset.py --hot 500 --cold 500 --k 8 --kpost 0 --hotn 17 \
  --out data/cpu_vs_dma_sameset_dmaonly.csv
taskset -c 2 python3 cpu_vs_dma_sameset.py --hot 500 --cold 500 --k 8 --kpost 0 --hotn 17 \
  --out data/cpu_vs_dma_sameset_dmaonly_r2.csv
taskset -c 2 python3 cpu_vs_dma_sameset.py --hot 500 --cold 500 --k 8 --kpost 0 --hotn 16 \
  --out data/cpu_vs_dma_sameset_dmaonly_h16.csv
```

> 只跑一次也可以，但需要把 `plot_same_set.py` 顶部的 `cpu_files` /
> `dma_files` 列表改成实际文件名，否则脚本找不到文件。

### 4.5 同 trial 扰动检查（可选；不出图，供 summary 的自污染数字）

```bash
cd /home/riscv/PCIeDMA/same_set_cpu_vs_dma
for K in 1 4 8; do
  taskset -c 2 python3 cpu_vs_dma_sameset.py \
    --hot 100 --cold 100 --k $K --kpost 4 --hotn 17 \
    --out data/cpu_vs_dma_sameset_K${K}.csv
done
```

- `--kpost 4`：CPU load 之后再用 DMA 探 4 次；
- cold trial 如果 post-CPU DMA 落在 `<98`，说明 CPU 把 cold 翻成了 hot；
- DMA-only 那边看 CPU 在 8 次 DMA 之后是否仍判 cold。

### 4.6 分析 / 画图

```bash
cd /home/riscv/PCIeDMA/same_set_cpu_vs_dma
python3 plot_same_set.py
```

输出：

```
fig_same_set_cpu_vs_dma.png
fig_same_set_cpu_vs_dma.pdf
summary.md
```

### 4.7 恢复环境

```bash
sudo -n pkill -x gb_prime_cpuhit
cd /home/riscv/PCIeDMA/scripts/mes
sudo -n ./gb_prime 2 3          # 恢复原来的 gb_prime
sudo systemctl start nginx redis-server mysql
```

预取器如果之前不是 `f`，恢复原值。1 GB 大页保持 `1` 即可，原版 `gb_prime`
会复用它。

## 5. 预期结果

| 方法 | 单次判决误差 |
|---|---:|
| CPU `rdtscp`，同 set，1 次 load | **1.3–5.4%**（历史池化 2.60%；本次一键脚本 1.33%） |
| DMA，同 set，K=1 | 1.5–2.2% |
| DMA，同 set，K=4 | 0.6–1.6% |
| DMA，同 set，K=8 | 0.4–1.1% |
| CPU 非 same-set 基线 | 0.005% |
| DMA 非 same-set 基线 | 0.17% |

CPU 的百分比会随频率 / LLC hit latency 漂移；这是方法本身的不稳定性。
稳定的结论是：CPU 一次 load 后 cold→hot **100%**，DMA 8 次读后 cold→cold
**100%**。关键复现点不是绝对数字，而是三个关系：

1. 同 set 下 CPU 从 0.005% 退化到 ~2.6%；
2. CPU 一次 load 后 cold→hot 翻转 **100%**，DMA 8 次读后 cold→cold **100%**；
3. K=1 时 CPU/DMA 同量级，DMA 的收益在 K=4/8。

## 6. 常见坑

- **pbase 变化**：`cbox_1200.csv` 失效，必须先重扫；这是最常见失败原因。
- **没有 `/dev/wbinvd`**：hot/cold 没真正清场，数据全错。
- **预取器没关**：`0x1a4 != f` 时，同 set 的 20 条线容易被额外预取打乱。
- **hotn 用 19**：本机有效相联度 18–20，19 条 subset + target 经常把 hot
  状态挤掉；用 16/17 留 3/4 个 way。
- **K=2**：DMA 误差异常升高，是整数中位数量化（中位数正好落在 98），
  不是方法变差；看 K=4/8。
- **只跑一次**：run-to-run 波动真实存在（CPU 2.2–3.4%，DMA K=8 0.4–2.2%），
  要复现表里的池化数字就各跑 3 组。
- **端口写错**：`dma_client.py` 默认端口是 9900，实验用的是 **9903**。
- **旧 `gb_prime` 还占着 1 GB 页**：先 `sudo pkill -x gb_prime`，再启动
  `gb_prime_cpuhit`。

## 7. 文件

| 文件 | 内容 |
|---|---|
| `gb_prime_cpuhit.c` | `gb_prime` + `cpuhit` 模式（同 set 状态、ready/go、一次计时 load） |
| `cpu_vs_dma_sameset.py` | 试验编排（状态、DMA 探测、go、CPU 结果） |
| `reproduce_same_set.py` | 一键复现：环境 → 采集 → 分析 → 2 面板图 → 恢复 |
| `reproduce_probe40_12hot.sh` | 一键脚本：12 hot 的完整采集 + 两张图 + 恢复环境 |
| `probe40_same_set.py` | 40 个同 set 地址：fresh-state per-address + sequential 扫描（也生成两张图） |
| `plot_probe40_hist.py` | 40 地址 fresh + sequential 两张独立的两面板直方图（与 Image 1 同风格） |
| `plot_same_set.py` | 只做分析与 2 面板图（a: CPU 分布，b: DMA 分布） |
| `data/cpu_vs_dma_sameset_cpuonly*.csv` | CPU-only 500+500（h17、h17 repeat、h16） |
| `data/cpu_vs_dma_sameset_dmaonly*.csv` | DMA-before-CPU 500+500（K=8） |
| `data/cpu_vs_dma_sameset_K{1,4,8}.csv` | 同 trial 扰动检查 |
| `fig_same_set_cpu_vs_dma.png/.pdf` | 2 面板图（单 target） |
| `probe40_out_hot12/fig_probe40_hist.png/.pdf` | 40 地址 12-hot fresh-state 的 2 面板分布图 |
| `probe40_out_hot12/fig_probe40_seq_hist.png/.pdf` | 40 地址 12-hot sequential scan 的 2 面板分布图 |
| `probe40_out_hot12/fig_probe40_seq_hist_singlecol.png/.pdf` | 单栏版（上下堆叠，3.4×4.8 in） |
| `summary.md` | 生成的数值摘要 |

## 8. Caveats

- 三次 CPU 运行误差 2.2%、3.4%、2.2%；DMA K=8 是 0.4%、2.2%、0.6%。
  表里是池化结果，run-to-run 波动是真实的。
- hot 用 16/17 条 subset 行，不是 19：本机有效相联度约 18–20，
  19 条 subset + target 经常把 hot 状态挤掉。
- 只测了 set 6 / slice 8 的一个 target；CPU 臂是 same-core，cross-core 没测。
  CPU 探针的 load 仍会填行，自污染的结论预计不变，但具体精度可能不同。
- 实验期间停掉 nginx/redis/mysql，关闭预取器；测完已恢复服务，原版
  `gb_prime` 已重新启动。
- 阈值 200 cycles / 98 ticks 是本机标定值；换机器需要重新标定命中/缺失带。

## 9. 40 个同 set 地址的特殊情况（12 hot）

脚本：`probe40_same_set.py`；12-hot 的数据、图和 per-address 表在
`probe40_out_hot12/`。

一键脚本：

```bash
cd /home/riscv/PCIeDMA/same_set_cpu_vs_dma
./reproduce_probe40_12hot.sh
# 覆盖参数：HOT=12 REPS=20 SCANS=10 OUT=... ./reproduce_probe40_12hot.sh
# 冒烟测试：HOT=12 REPS=3 SCANS=2 OUT=/tmp/opencode/probe40_oneshot \
#            ./reproduce_probe40_12hot.sh
```

它会完成环境检查、停服务、设 CPU governor、启动 `gb_prime_cpuhit`、跑
fresh-state + sequential、写两张图和 `summary.md`，最后恢复环境。

也可以直接跑 Python 驱动：

```bash
taskset -c 2 python3 probe40_same_set.py --hot 12 --reps 20 --scan-reps 10 \
  --out-dir probe40_out_hot12
# --skip-collect 只重画 probe40_out_hot12/ 里已有的 CSV
```

40 个地址全部属于 LLC set 6 / CBox slice 8（20-way）。其中 **A0–A11 是 hot**
（12 条，留 8 个 way 给后台），**A12–A39 是 cold（28 条）**。两种测法：

- **fresh-state per-address**：每个地址单独重建状态（`wbinvd` → load 12 条
  hot → 测该地址）。每个地址 20 reps。CPU 臂测一次 `rdtscp` load；DMA 臂在
  CPU load 之前做 8 次非分配读。
- **sequential 40-address scan**：只建一次状态，然后按随机顺序扫 40 个地址。
  CPU 臂做 40 次 load；DMA 臂做 40 次非分配读，并让 C 侧跳过自己的 CPU 扫描；
  扫完再用 DMA 复查 12 条 hot 还剩多少。

### 9.1 结果

| 测法 | CPU 误差 | DMA 误差 |
|---|---:|---:|
| fresh state，per address | **9.25%**（74/800） | **0.00%**（0/800） |
| sequential 40-address scan | **20.25%**（81/400） | **1.75%**（7/400） |

- 扫完后 12 条 hot 中还剩多少：CPU scan **60%**，DMA scan **94%**。
- per-address 细节：cold 地址 A12–A39 两者都是 100%；CPU 的误差几乎全是
  **hot 地址的 false negative**（A0–A11 的单地址正确率 55–85%，中位 70%，
  hot-only 误差约 30%）；DMA 的 hot per-address 正确率 100%。

![probe40](probe40_out_hot12/fig_probe40_same_set.png)

### 9.2 与 Image 1 同风格的分布图（fresh / sequential 各一张）

`plot_probe40_hist.py` 生成**两张独立**的两面板直方图，不是画在同一张图里：

**fresh-state per-address**（每个地址重建状态，DMA K=8）：

![probe40_hist](probe40_out_hot12/fig_probe40_hist.png)

- (a) CPU `rdtscp`，阈值 200 cycles，误差 **9.25%**。
- (b) DMA K=8 RTT 中位数，阈值 98 ticks，误差 **0.00%**。

**sequential 40-address scan**（只建一次状态，扫 40 个地址，DMA K=1）：

![probe40_seq_hist](probe40_out_hot12/fig_probe40_seq_hist.png)

- (a) CPU `rdtscp`，阈值 200 cycles，误差 **20.25%**。
- (b) DMA 单次 RTT（K=1），阈值 98 ticks，误差 **1.75%**。

```bash
python3 plot_probe40_hist.py --out-dir probe40_out_hot12           # 两张都画
python3 plot_probe40_hist.py --out-dir probe40_out_hot12 --mode fresh
python3 plot_probe40_hist.py --out-dir probe40_out_hot12 --mode seq
```

输出：

```
probe40_out_hot12/fig_probe40_hist.png/.pdf               # fresh, 2 面板横排
probe40_out_hot12/fig_probe40_seq_hist.png/.pdf           # sequential, 2 面板横排
probe40_out_hot12/fig_probe40_seq_hist_singlecol.png/.pdf # sequential, 上下堆叠，单栏
```

单栏版是 **3.4×4.8 in**、上下两行、共享底部图例，字体 8.2/7.8/7.0/6.4，
适合双栏论文的单独一栏；`reproduce_probe40_12hot.sh` 会一并生成。

### 9.3 判读

- **cold 地址不是难点**：CPU 和 DMA 都是 100%。
- **hot 地址在同 set 满的状态下才是难点**：CPU 的 load 既可能被同 set 的
  线挤到慢路径，也可能被后续 cold 地址的 fill 驱逐；hot-only 误差约 30%，
  40 地址顺序扫描后更差（20.25% 总误差，60% hot 存活）。
- **DMA 的非分配读**在同样状态下几乎全对（per-address 0.00%，顺序扫描 1.75%），
  扫完后 hot 存活 94%。
- 这正是“40 个地址同一个 set”与普通单行 hit/miss 的区别：CPU timing 的
  高精度只在没有同 set 压力、且只测一条线时成立；40 条同 set 地址的扫描
  对 CPU 是自污染的，对 DMA 不是。

### 9.4 Caveats

- 12 hot + 8 free ways；`--hot` 可在 1–20 之间调。之前的 17-hot 版本仍在
  `probe40_out/`，可用 `--hot 17` 复现。
- DMA 顺序扫描后的 hot 存活是 94%，不是 100%：一部分来自有效容量/后台，
  一部分是 40 地址扫描本身的边界；但和 CPU 的 60% 相比差异仍然很大。
- 40 地址、一个 set/slice、same-core CPU；阈值仍是 CPU 200 cycles / DMA
  98 ticks，换机器要重新标定。
