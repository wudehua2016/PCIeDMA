# Broadwell-EP LLC 年龄图：复现文档

**版本**：2026-12-02
**平台**：Xeon E5-2680 v4（Broadwell-EP，2 路，14 CBox/socket，L3 20-way / 28672 sets / 35 MB）
**测量手段**：Xilinx PCIe FPGA 板卡发起 DMA 读，单发判命中（LLC 命中 ≈ 94–96 cyc，落到 DRAM ≈ 98–101 cyc）

本文档覆盖四件可独立复现的事：

| 编号 | 内容 | 产物 |
|---|---|---|
| **A** | 插入年龄曲线（k=0..40） | `results/agegraph_age.csv` |
| **B** | 命中提升曲线（同批次交错，r=0..3） | `results/sharp40/` |
| **C** | 占用饱和（k=0..40） | `results/agegraph_occupancy.csv` |
| **D** | 论文 Fig.3 版式复现 | `results/fig3_repro14.csv` |
| **E** | 对「条件插入年龄」模型的回测 | `output/model_cond_age_fit.json` |

图：`results/agegraph.png`（A+B+C 三联）、`results/fig3_repro.png`（D）、
`results/model_backtest.png`（E）。

---

## 0. 一分钟总览

```
宿主机                               FPGA 板卡 (166.111.238.97)
─────────                            ──────────────────────────
gb_prime (root)                       dma_scan_server_v3.py :9903
  ├ 在 1GB 大页里构造缓存状态           ├ 收到 "PROBE <pa>"
  ├ 完成一次试验后写 /tmp/mes/*_done    ├ lseek + read8 + ioctl(GPIO1) 读 rtt
  └ 静默                                └ 回一行 "PROBE <pa> rtt=<cyc>"
        ▲                                      ▲
        └──── mes_*.py 驱动（poll 完成标志 + 发 TCP 探针）────┘
```

关键点：**rtt 全部在 FPGA 时钟域内测量**，主机只负责“先把状态建好，再去探”。
所以两端不需要时钟同步，只需要先后顺序。

---

## 0.5 ⚠️ 必读：满集协议必须在「填充」和「命中」之间留 settle

**如果不加这个等待，命中提升会被测成 0（我们一开始就栽在这里）。**

```c
for (i) maccess(B_i);          /* 填充：load 结果没人消费，fill 是异步的 */
/* ← 必须在这里等 ~200k cycles（≈80 µs），让 fill 真正落盘 */
maccess(B_hit);                /* 这次命中才会更新年龄 */
```

驱动侧对应参数：`mes_repro_fig3.py --delay 200000`（`repro_delay.txt`），
`mes_agegraph.py --delay 200000`（同文件，作用在插入 T 之后）。

实测对比（填 14 路，200 trials/点）：

| 条件 | B4（多命中一次）50% 交点 |
|---|---|
| 无 settle（命中紧跟填充） | 7.9（与邻居无异） |
| **settle 200k cycles** | **>20（到 N=20 仍有 58%）** |
| 无命中 + settle（负对照） | 7.2 |

结论：**满集里一次命中给出极强保护**；空集语境（agegraph sharp）即使加了 settle
位移仍只有 +0.1~0.2 → **提升是状态依赖的**。


---

## 1. 环境前提

### 1.1 FPGA 侧

```bash
ssh pciefpga "lsmod | grep zc_dma_mem"          # 必须已加载
ssh pciefpga "cd /home/uisrc && nohup python3 dma_scan_server_v3.py 9903 \
              > /tmp/dma9903.log 2>&1 &"
python3 /home/riscv/PCIeDMA/scripts/tcp/dma_client.py ping --port 9903
# 期望：PONG
```

### 1.2 宿主侧

```bash
# 1GB 大页必须空闲 1 页
cat /sys/kernel/mm/hugepages/hugepages-1048576kB/free_hugepages     # 期望 1
# 若为 0 且分配失败（内存碎片化），只能重启；cmdline 已含 hugepagesz=1G hugepages=1

# 工作目录
sudo mkdir -p /tmp/mes && sudo chmod 777 /tmp/mes

# 关硬件预取器（否则 flush+access 的语义会被污染）
sudo wrmsr -a 0x1a4 15
sudo rdmsr -p 3 0x1a4            # 期望 f

# 编译并启动 prime 服务（必须 root：pagemap 读 PFN）
cd /home/riscv/PCIeDMA/scripts/mes
gcc -O2 -w -o gb_prime gb_prime.c
sudo nohup ./gb_prime 2 > /tmp/mes/gb_prime.log 2>&1 &
sleep 2
cat /tmp/mes/gb_page.txt
# 第一行 "vbase,pbase"，第二行 R14 信息（未加载 nb.ko 时为 0,0,0）
```

**`gb_prime` 的 `2` 是主循环间隔（毫秒）**，决定驱动等完成标志的最坏延迟。

---

## 2. 代码地图

### 硬件侧：`/home/riscv/PCIeDMA/scripts/mes/`

| 文件 | 作用 |
|---|---|
| `gb_prime.c` | 状态构造服务。mode：`age` / `agefill` / `repro3` / `cbox` / `flushmb`（另有旧 mode） |
| `mes_agegraph.py` | 主驱动。phase：`alloc` / `mes` / `age` / `promo` / `victim` / `sharp` / `occ` |
| `mes_cboxmap.py` | 扫偏移 → slice（14 个 uncore CBox 的 LLC_LOOKUP argmax） |
| `mes_agefill.py` | 满态插入年龄实验（先填满再插 T） |
| `mes_repro_fig3.py` | 论文 Fig.3 协议驱动 |
| `plot_agegraph.py` | A+B+C 三联图 |
| `plot_fig3.py` | D 图 + bootstrap CI |

`gb_prime.c` 关键位置：

| 行 | 内容 |
|---|---|
| 33–38 | `maccess` / `flush_line`（**clflush 后必须 mfence**） |
| 76–89 | `read_subset()`：依赖空 bsearch 表，**恒返回 0**，勿用于新文件 |
| 91–106 | `read_lines_checked()`：范围校验版，新代码一律用它 |
| 324–396 | `cbox`：逐地址 flush+load + CBox 计数 |
| 397–433 | `agefill`：填 kfill → 插 T → rhits → kafter 次压力 |
| 434–499 | `age`：清场 → 插 T → r 次命中 → k 次插入 → prime C / flush F |
| ~470–515 | `repro3`：填 B0..B(n-1) → 再命中 B_hit → N 条新鲜行 |
| 300–323 | `flushmb`：连续 clflush N MB（验证探针是否真看 LLC） |

### 模型侧：`/home/riscv/nanoBench/output/`

| 文件 | 作用 |
|---|---|
| `model_cond_age.py` | QLRU 策略空间（H×M×R×U×UMO + 条件插入年龄 + Uinc） |
| `model_cond_age_fit.py` | 只用 r=0 拟合有效容量，r=1/2/3 留出检验 |
| `model_compare.py` | 预测/实测 50% 交点对拍表 |
| `plot_model_backtest.py` | 回测图 |

---

## 3. 复现步骤

> 所有命令都在 `cd /home/riscv/PCIeDMA/scripts/mes` 下执行。
> `R=/home/riscv/PCIeDMA/results`

### 步骤 ①：重建 slice 映射（**每次 pbase 变化都必须重跑**）

本仓库用了两张映射表，作用不同，都要生成：

```bash
# 1a) 400 个偏移 —— A/B/C 三组默认用这张（每 slice ~29 个候选，取 20 条做池）
python3 mes_cboxmap.py --n 400  --iters 10000 --out $R/cbox_400.csv

# 1b) 1200 个偏移 —— D（Fig.3）用这张（每 slice ~86 个候选，需要 14+60 条）
python3 mes_cboxmap.py --n 1200 --iters 8000  --out $R/cbox_1200.csv
```

- 耗时：①a ≈ 1 s，①b ≈ 3 s
- 输出：偏移 → slice；打印 14 个 slice 的分布（应各约 1/14）
- **默认值与实测口径**：`mes_agegraph.py` 的 `--pool-map` 默认值就是 `cbox_400.csv`，
  `mes_repro_fig3.py` 默认 `cbox_1200.csv`。想换池子请显式传 `--pool-map`。
  本文档 §4 的数字，A/B/C 用 `cbox_400.csv`、D 用 `cbox_1200.csv` 得到。

原理：stride `0x20000` 保证 `set_index=(PA>>6)&0x7FF` 不变；slice 由地址高位 hash 决定，
必须实测。**同一个偏移在不同 pbase 下可能属于不同 slice**，所以不能复用旧表。

### 步骤 ②：插入年龄曲线（A）

```bash
python3 mes_agegraph.py --phase age --trials 30 --kmax 40
```

- 耗时 ≤1 分钟（41 个 k × 30 次试验，每试验约 7 ms）
- 产物 `$R/agegraph_age.csv`，列：`k,rttT,rttC,rttF,hit`

一次试验（`age` 模式，原子完成）：

```
clflush 全部 20 条池行 + T
→ access T（真 miss，按硬件插入年龄落位）
→ r 次命中 T
→ k 次「clflush 池行[i%20] + access」（每次都是真插入）
→ 同试验参考：C 先 flush 再 prime（hit 参考）、F 只 flush（miss 参考）
驱动侧随后探 T → C → F，各一次
```

判定：`|rtt_T − rtt_C| ≤ |rtt_T − rtt_F|` 记为命中。

### 步骤 ③：占用饱和（C）

```bash
python3 mes_agegraph.py --phase occ --trials 8 \
        --ks 0,4,8,12,14,15,16,17,18,20,22,25,28,30,35,40
```

- 耗时 ≤1 分钟
- 产物 `$R/agegraph_occupancy.csv`，列：`k,resident_median,T_missing,N`
- 每次试验扫全部 21 个候选（打乱顺序），判据 `rtt_X − rtt_C < 2.5` 记为驻留
- **探针不分配**（见 §6.2），所以全组扫描是非破坏性的

### 步骤 ④：命中提升（B，同批次交错）

```bash
python3 mes_agegraph.py --phase sharp --trials 50 --kmin 0 --kmax 40 --out $R/sharp40
```

- 耗时 ≈ 1 分钟（41 k × 4 r × 50 次）
- 产物 `$R/sharp40/agegraph_sharp_r{0..3}.csv`，列：`k,hits,n`
- **四档 r 必须在同一批次内交错测**，否则批次漂移会被误读成“提升”（见 §6.1）

### 步骤 ⑤：论文 Fig.3 复现（D）

```bash
python3 mes_repro_fig3.py --fills 14 --nmax 20 --trials 200 \
        --out $R/fig3_repro14.csv
python3 plot_fig3.py $R/fig3_repro14.csv $R/fig3_repro.png
```

- 耗时 ≈ 75 s
- 协议（`repro3` 模式）：clflush 全部 → 顺序访问 B0..B13 → 再访问一次 B4 → N 条新鲜行 → 参考行
- 产物列：`fill,N,idx,rttX,rttC,hit`

### 步骤 ⑥：出三联图

```bash
python3 plot_agegraph.py
# 读 $R/agegraph_age.csv、$R/sharp40/、$R/agegraph_occupancy.csv
# 写 $R/agegraph.png
```

### 步骤 ⑦：模型回测（E）

```bash
cd /home/riscv/nanoBench/output
python3 model_cond_age_fit.py     # 2880 变体 × 容量拟合，1–2 分钟
python3 model_compare.py          # 打印对拍表
python3 plot_model_backtest.py    # 写 results/model_backtest.png
```

---

## 4. 结果预期（2026-12-02 的实测值，供校验）

| 量 | 值 | 备注 |
|---|---|---|
| A：k=0–10 存活 | 85–100% | |
| A：k=16→20 | 70% → 63% → 43% → 23% → 17% | |
| **A：50% 交点** | **17.67**（另两次独立测量 15.44 / 15.72） | **批间漂移 ±1.5** |
| A：k=21–40 尾部 | 均值 14% | 缓慢下降，k=40 约 7% |
| C：驻留行数 | 13–15 / 21 | k≥14 后饱和 |
| B：四档 r 的交点 | 17.25 / 17.33 / 17.45 / 17.44 | 位移 +0.08 / +0.20 / +0.19 |
| D：B0 | 4.42 | 最先被淘汰 |
| D：B3 / **B4** / B5 | 7.96 / **7.91 [7.32, 8.44]** / 9.17 | 若 +1 位置应为 8.96 → 被排除 |
| D：B13 | 15.67 | 最后被淘汰 |
| E：M=2 + U0/U1 | 预测提升位移 **+15** | 与实测 +0.3 冲突 |
| E：M=0 或 Uinc | 预测位移 0 | 与实测一致 |

---

## 5. 故障排查

| 症状 | 原因 | 处理 |
|---|---|---|
| 怎么插都驱逐不了 T / 曲线恒 100% | **pbase 变了**，池不再是同 set 同 slice | 重跑步骤 ①，确认 `pbase` 一致 |
| `pbase=0` 或全部地址相同 | `gb_prime` 不是 root，pagemap 读不到 PFN | `sudo` 启动 |
| 所有 phase 超时、返回 `None` | `gb_prime` 挂了 | `pgrep -x gb_prime`；看 `/tmp/mes/gb_prime.log` |
| `scan_result` 空 / 探针无响应 | 板卡服务没起 | `ssh pciefpga` 起 `dma_scan_server_v3.py:9903` |
| DMA 读卡死（后续全超时） | 读了 <4 GB 的地址，FPGA 挂起 | `sudo setpci -s 02:00.0 COMMAND.w=0x0006`，再 `rmmod/insmod zc_dma_mem` |
| `/tmp/mes` 里的文件消失 | tmpfs，重启即丢 | 重新跑 §1.2 |
| 命中带整体漂到 99+ | 机器跑久了，背景流量大 | 重启；或接受漂移并只用同批次比较 |

---

## 6. 方法论注意事项（这些会决定结论对错）

### 6.1 批间漂移 > 被测效应

同一个 50% 交点在四次独立运行中：**15.44 / 15.72 / 17.25 / 17.67**。
而“命中提升”的效应只有 **+0.2**。

> **任何跨批次的绝对量比较都无效。** 位移必须在同一批次内交错测。
> （“一次命中 +2 次插入”的早期结论就是跨批次相减造成的假象。）

### 6.2 DMA 读不分配，但**必须一次试验一次探测**

- 证据一：冷行连探 6 次，rtt 恒 100（若分配，第 2 次应变 94）
- 证据二：64 MB CPU `clflush` 后，T 从 93 变 100
- 证据三：用 DMA 探同 slice 的 20 行，不驱逐 T

因此探针是非破坏性的，**可以全组扫描**（步骤 ③ 依赖这一点）。

### 6.3 判据必须有同试验参考

命中带会随机器负载整体漂移 1–3 cycles。固定阈值必翻车。
每个 trial 内同窗测 C（prime，hit 参考）与 F（flush，miss 参考），用最近质心。

### 6.4 参考行 C 必须先 flush 再 prime

否则它一直待在 L1/L2，LLC 里早已没有，探出来是 miss（表现为 C≈100，等于没有参考）。

### 6.5 k>20 的语义

池子只有 20 条行，k>20 时插入的是**用过的行**：`clflush` 释放它自己的 way，
再插回同一 way —— 不会驱逐别人。所以 k>20 之后的下降来自“之前被驱逐的行重新插回来”，
是缓慢的二次压力，不是线性推进。图 A 用 k=20 的竖虚线标出这一点。

### 6.6 横轴不是时间

每次插入之间隔着 `clflush`（+ mfence），横轴是**插入事件计数**，不是周期、不是字节。

---

## 7. 已知缺陷（供后续修正）

| 位置 | 问题 | 影响 |
|---|---|---|
| `gb_prime.c` 的 `timeload` mode | 7 次连测取中位数，第 1 次填充后其余全是命中 | 恒返回 32–64，**不可用** |
| `gb_prime.c` 的 `read_subset()` | bsearch 表默认为空 → 恒返回 0 | 依赖它的 `seq` mode 是空转 |
| `mes_agegraph.py` 的 `phase_victim` | 打印列表推导引用了循环变量 `v` | 打印的“缺失行”是错的（计数器本身是对的） |
| 测量覆盖 | A / C 各只有 1 个完整批次；B 有 4 批；`agefill` 2 批 | A、C 无法给批次间置信区间 |
| 判据分辨率 | 单发 rtt 差 5–7 cycles | 单点误判率约 5% |
| Fig.3 复现 | 填 14 路而非 20（20 路时基线只剩 65%） | 与论文的“填满 12 路”不完全等价 |
| **时序** | 填充与命中之间必须 settle（见 §0.5），早期脚本没有 | 不加会把“极强提升”测成 0 |
| 驱动 | `hits` 变量被每行计数器覆盖（已修） | 单命中路径曾命中到错误的行 |
| 旧产物 | `fig3_repro_hit2.*`、无 settle 的 `fig3_repro14*.csv` | 作废，勿引用 |

---

## 8. 文件清单

```
/home/riscv/PCIeDMA/
├── AGEGRAPH-REPRODUCE.md            ← 本文档
├── scripts/mes/
│   ├── gb_prime.c  gb_prime         ← 状态构造服务（含 6 个新 mode）
│   ├── mes_agegraph.py              ← 主驱动（7 个 phase）
│   ├── mes_cboxmap.py               ← slice 映射
│   ├── mes_agefill.py               ← 满态插入实验
│   ├── mes_repro_fig3.py            ← Fig.3 驱动
│   ├── plot_agegraph.py             ← 三联图
│   ├── plot_fig3.py                 ← Fig.3 图 + bootstrap CI
│   └── （mes_agecurve*.py 为 8 月旧脚本，已被取代）
└── results/
    ├── agegraph.png  agegraph_age.csv  agegraph_occupancy.csv
    ├── sharp40/agegraph_sharp_r{0..3}.csv
    ├── fig3_repro.png  fig3_repro14.csv
    ├── model_backtest.png
    ├── cbox_400.csv  cbox_1200.csv
    └── AGEGRAPH-README.md           ← 逐次运行的原始记录

/home/riscv/nanoBench/output/
├── model_cond_age.py  model_cond_age_fit.py  model_compare.py
├── plot_model_backtest.py
├── model_cond_age_scan.json  model_cond_age_fit.json
└── REPL-RE-BACKTEST-CONDAGE-20261202.md
```

---

## 9. 一句话

> 复现的核心只有三条：**(1) 用 CBox 实测把地址池约束到同一 set 同一 slice；
> (2) 用 DMA 单发 + 同试验参考判命中；(3) 比位移时只用同批次数据。**
> 违反任意一条，都会得到“看起来合理但错”的曲线。
