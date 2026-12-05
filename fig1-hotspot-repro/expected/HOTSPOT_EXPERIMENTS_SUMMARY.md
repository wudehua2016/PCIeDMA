# LLC 热点观测实验汇总（2026-11）

本文件把 2026-11 期间围绕"LLC 热点能否用于识别利用原语/侧信道"的全部实验整理成一份可引用的总账：
**结论、数字、被推翻的说法、以及每个数字对应的原始文件**。

单实验的详细记录仍在同目录的各 `*.md` 中，本文件只做汇总与索引。

---

## 0. 一页结论

> **LLC 热点能看见"足迹规模"，看不见"行为意图"。**
> 大工作集（MB 级、持续触碰）稳定可见；小工作集（KB 级、短驻留）只能在
> "已知目标集合 + 同 socket + 高统计量"的条件下被观测到，且无法与同构的良性负载区分。
> 因此热点只能做**分诊与触发**，判决必须交给内容层（分配器元数据、栈完整性、CFI）。

五条支撑性结论：

| # | 结论 | 关键数字 |
|---|---|---|
| 1 | 可检测性由工作集相对 L2 容量决定 | 0.25 MB→37%，2.5 MB→81%，3.2 MB→90%；停手→0.1% |
| 2 | 已知集合的定点观测成立（同 socket） | 20/20 行、3/3 重复；净效应 −4.46 tick（≈−71 ns），效应比 3.58× |
| 3 | 跨 socket 会让信号坍缩 | 动态范围 6 tick → 2 tick；同一集合差异 ≤1 tick |
| 4 | 同构负载不可分 | 良性 mmap 池 3/3 被判 `heap_target`；fastbin vs calloc 精确率 ≈50% |
| 5 | 内核代码不随 syscall 强度变化 | 百万级 syscall 下 ≤1.5 tick |

---

## 1. 平台与通用方法

| 项 | 值 |
|---|---|
| CPU | 2 × Intel Xeon E5-2680 v4（Broadwell-EP），每 socket 14 核 |
| LLC | 每 socket 35 MB，20 路，14 slice，2048 set/slice；**L3 为包容式**（L2 内容也在 L3） |
| L1 / L2 | 32 KB / 256 KB（每核，8 路） |
| 观测设备 | Xilinx Zynq PCIe 端点（`02:00.0`，`10ee:7011`），NUMA node 0；板端 `/dev/zc_dma_mem_0` 按物理地址做 DMA 读，返回 RTT |
| 时间单位 | 1 tick = 16 ns（板端时钟） |
| 探针成本 | 约 265 µs/次（`lseek`+`read`+`ioctl`），即约 3.8 k 次/秒、0.24 MB/s |
| 采样窗口 | 0.5 s；每轮以冷行中位数作基线，`Δ = base − rtt`，`Δ ≥ 5` 记为驻留 |

方法学控制（后期实验强制要求）：

1. **逐行基线**：不同物理区域的固定 RTT 偏置可达 6–8 tick，必须按行扣除；
2. **同集合对照**：同一 `(slice,set)` 内留一组"从不被碰"的行；
3. **三次重复 + 全窗统计**：burst 会污染固定窗口；
4. **先测动态范围与拓扑**：同 socket vs 跨 UPI 差 3 倍。

---

## 2. 实验总表

| 编号 | 目的 | 关键结果 | 记录（简名） |
|---|---|---|---|
| clean6 | clean 环境原语签名 | target 12/12；fastbin 3/3；stack 9/9；strict FP 3/15 | CLEAN_HOTSPOT |
| 分类器 | 5 类/9 类 LORO | 粗类 97.0%；细类 81.8% | HOTSPOT_CLASSIFIER |
| 混合背景 | 6 个背景应用 | target 8/8；栈 0/6；fastbin 精确率 ≈50% | MIXED_BACKGROUND |
| FPR | 真实软件与服务器 | 18% / 36% / strict 0%·candidate 67% | FPR_EVAL, SERVER |
| 盲测 | 新数据 + 密封密钥 | 有 oracle 90%；无 oracle 47–60% | BLIND_TEST |
| spray | spraying 规模扫描 | 37%→81%→90%；停手 0.1% | SPRAY |
| meta | 无 oracle 推导元数据地址 | 20/20 成功；元数据行 5.7%/0.6% | META_PROBE |
| 判决链 | 停驻态成环判定 | 3/3 vs 3/3；紧循环 0/10；500 ms 10/10 | VERDICT_CHAIN |
| SC2 | 侧信道热点（初版） | ±1–2 tick，与冷行同量级 | SC2 |
| SC3 | 构建阶段全局足迹 | 0.2%；无法分辨 280 条候选 | SC3_EVINIT |
| SC4 | 同集 80 条全枚举 | 被 prime 与未触碰差 ≤1 tick | SC4_FULLSET |
| SC5 | 128 MB 全空间扫描 | 5 次重复后三阶段无差别 | SC5_SWEEP |
| SC6 | 驻留地址特征 | 无 slice/set 聚集 | SC6_RESIDENCY |
| SC7 | RDT/CMT 占用 | 攻击 0.27 MB；构建峰值 36 MB | SC7_LLC_OCCUPANCY |
| SC8 | 均匀刺探影响 | 四档速率无影响 | SC8_DMA_INTERFERENCE |
| SC9 | 高统计量定点测量 | 精度 0.07 tick，仍 ≤1 tick | SC9_TARGETED |
| SC12 | 观测拓扑对比 | 本地 6 tick；跨 UPI 2 tick | SC12_TOPOLOGY |
| SC13 | socket 0 定点观测 | target −6.17；驱逐集 −6.52 | SC13_SOCKET0 |
| 审计后 | 3 次重复 × 三条件 | target −2.71±0.06；净效应 −4.46；3.58× | SC14/SC15 |
| K1 | 内核 text 热点 | 百万级 syscall 下 ≤1.5 tick | K1_KERNEL_TEXT |
| test22 | 命中/缺失分布 | 96 / 104 中位；阈值 98；误差 0.17% | TEST22_DIST |

---

## 3. 大足迹：heap spraying

同一份代码、同一套探针，只切换 `malloc` 与 `mmap`：

| 配置 | 工作集 | alloc | heap | 对照 |
|---|---:|---:|---:|---|
| 1k × 256B | 0.25 MB | 0.0 | **36.9%** | 未跨 L2 |
| 10k × 256B | 2.5 MB | 0.0 | **81.0%** | 跨 L2 |
| 100k × 32B | 3.2 MB | 0.0 | **90.4%** | 对象数主导 |
| 10k × 4KB | 40 MB | 0.2 | **85.6%** | 页粒度 |
| 10k × 256B（停手） | 2.5 MB | 0.3 | **0.1%** | 不再触碰 |
| mmap 1k × 256B | 0.25 MB | 0.1 | 93.9% | 与堆同构 |
| mmap 10k × 4KB | 40 MB | 0.1 | 78.7% | 与堆同构 |

三个要点：

1. **阈值在 L2 容量附近**：跨过 256 KB 后热比例从 37% 跳到 81%；
2. **依赖持续触碰**：停手 6 秒后回落到 0.1%，LLC 只保留最近访问的行；
3. **堆与 mmap 不可分**：两种分配路径的热点签名重叠，说明"大足迹"本身不携带意图。

---

## 4. 小足迹：堆/栈原语与侧信道

### 4.1 clean 环境（单应用）

| 原语 | alloc | bin | heap | target | 判定 |
|---|---:|---:|---:|---:|---|
| tcache | 96% | 33% | 37% | 33% | heap_target |
| unlink | 48% | 33% | 24% | 40% | heap_target |
| spirit | 49% | 28% | 38% | 55% | heap_target |
| largebin | 28% | 29% | 35% | 38% | heap_target |
| fastbin | 76% | 0% | 36% | 0% | calloc_path（候选） |
| stack-01/02/overflow | 0% | 13–45% | 0% | 0% | stack |

- target-based 12/12、fastbin 3/3、stack 9/9；
- strict 误报 **3/15 = 20%**，全部为正常 mmap 池；排除后 **0/12**。
- 独立重复采集（2026-11-27，39 个 CSV 全量重采）为 **4/15 = 27%**：多出的 1 次是 `busy` 忙循环的代码页被判为 stack 候选；排除 mmap 池后为 **1/12**。两次采集把 strict FP 定位在 20%–27%，且误报来源不止 mmap 池。

### 4.2 混合背景与盲测

| 场景 | 结果 |
|---|---|
| 6 个背景应用同时运行 | target-based 8/8；fastbin 2/2（对抗正常 calloc 精确率 50%）；栈 **0/6** |
| 盲测（新数据、密封密钥、含未见二进制） | 有 oracle 粗类 **90%**；无 oracle **47%–60%**；`heap_target` 召回 **0/12** |
| 同构对照（double free vs 正常 churn） | 2/4（良性全对、攻击全错） |

### 4.3 侧信道：从"看不见"到"同 socket 可测"

这是本批次最大的一次结论翻转。

**早期（跨 socket，CPU 8/9，目标在 socket 1）**：目标行与 20 条驱逐行的偏移 ≤1–2 tick，与冷行同量级 → 曾误判为"不可见"。

**修正后（socket 0，CPU 4/5，目标与板卡同 node）**：

| 对象 | 攻击 − 空闲 | 对照 − 空闲 | 一致性 |
|---|---:|---:|---|
| target 行 | **−2.71 ± 0.06** tick | −1.63 ± 0.11 | 3/3 重复同向 |
| 20 条驱逐行（逐行中位） | **−6.18** tick（范围 −6.44…−5.11） | −1.72 tick | **20/20 行 × 3/3 重复** |
| 净效应 | **−4.46** tick（≈ −71 ns） | — | 效应比 **3.58×** |

- 每行每条件约 3 800–4 700 个样本，逐行跨重复标准差中位 0.08 tick、最大 0.57；
- 独立审计从原始 `probe.csv` 复算 189/189 个单元、63/63 offsets、9/9 批次，字节级一致；
- 审计同时确认：**目标集合的驻留状态可被 PCIe DMA 观测**。

**但边界依旧清晰**：

- 该效应约为攻击自身信号（slow-hops 100+ cycles）的 1/20；
- 观测需要已知目标集合；跨 socket 时坍缩到 ≤1 tick；
- 单次探针会占用该集合的一个 way，观测者本身参与占用。

### 4.4 侧信道攻击自身的性能（用于对照）

修复后（socket 0、`SC_NOFLUSH=1`、攻击 CPU 4 / 受害 CPU 5）：

| 运行 | 样本 | TPR | FPR |
|---|---:|---:|---:|
| 5 组 × 20 000 | 100 000 | **100%** | 0.16 / 0.22 / 0.50 / 0.52 / 0.80% |
| 合并 | 100 000 | 100% | **0.44%** |

这组数字说明"攻击是有效的"，与"外部能否观测到它"是两件事。

---

## 5. 内核 text：热点不随 syscall 强度变化

| 项 | 值 |
|---|---|
| 内核 | 5.15.0-139-generic；text 16.0 MB = 262 144 条 line |
| 全扫成本 | 262 144 × 265 µs ≈ **19.3 小时**（不可行，只能选函数） |
| 探针 | 20 个符号：`do_syscall_64`、`entry_SYSCALL_64`、`__x64_sys_sendto/recvfrom`、`udp_sendmsg`、`handle_mm_fault`、`do_mmap`、`__schedule` 等 + 6 个 `acpi_ec_*`/`ipmi_*` 冷对照 |
| 条件 | 空闲 / 构建（数百万 pagemap+ioctl）/ UDP 攻击（~10 kHz） |
| 结果 | 除 `do_mmap` 的 +3.5 tick（无法与冷对照的 −1.5 区分）外，**全部 ≤1.5 tick** |

`sys_call_table` 本身只有 347 项 ≈ 43 条 line，可全探，但**无区分度**（任何进程的 syscall 都读它）；`kallsyms` 是静态数据，运行时不被访问，探它没有意义。

---

## 6. 聚合占用（RDT/CMT）与观测者效应

### 6.1 进程级 LLC 占用

| 对象 | 平均 | 峰值 |
|---|---:|---:|
| 攻击稳态（P+P） | **0.27 MB** | 0.57 MB |
| 受害进程 | 1.30 MB | 2.58 MB |
| 构建/缩减 | 6.52 MB | **36.24 MB**（吃满 LLC，平台 12–15 MB 约 6 s） |
| 良性 128 MB 新分配 | — | 35.6 MB（>10 MB 持续 5.3 s） |
| 良性 32 MB 循环访问 | — | 34.3 MB（持续 8.8 s，比构建更久） |

结论：**构建期的高占用与良性大块分配不可分**，且攻击稳态只占 0.27 MB。

### 6.2 均匀刺探是否拖慢 CPU

四档探针速率（0 / 2.2 k / 3.5 k / 3.8 k 次每秒，最大 0.24 MB/s），对 64 MB 指针追逐负载：

| 速率 | 每跳中位 |
|---|---:|
| 无探针 | 463.6 cycles |
| 2 157/s | 462.5 |
| 3 477/s | 463.6 |
| 3 753/s | 463.4 |

**无影响**。真正会造成干扰的是"反复打同一批行"，而不是"均匀刺探"。

---

## 7. 被推翻或修正的说法

| 原说法 | 修正 | 原因 |
|---|---|---|
| "clean 环境识别率 100%" | 盲测 90%（有 oracle）/ 47–60%（无 oracle） | 设计集=评估集；`target` 探针需 oracle，且集合验证只对模型自洽 |
| "侧信道在 LLC 上不可见" | 同 socket 可测（−4.46 tick 净效应） | 跨 socket 观测把动态范围从 6 tick 压到 2 tick |
| "小足迹在 L1/L2，所以 LLC 看不见" | （否） 该解释错误 | Broadwell-EP 的 L3 是**包容式**，L2 内容也在 L3 |
| "我构造的驱逐集 20/20 已验证" | 审计发现只有 2/20 落在目标 CBox | 目标页在两次之间被重新 fault，`set` 对但 `slice` 变了 |
| "构建期有 2.58% 均匀抬升" | 5 次重复后与空闲无差别（0.16 vs 0.17%） | 单次运行 + 固定窗口把 burst 当成稳态 |
| "DMA 探针让攻击慢 2.7×" | 受控实验显示均匀刺探无影响 | 非受控 A/B；该效应更可能来自聚焦探针 |
| "−6.5 cycles 的集合偏移" | 未通过审计，改用 −2.71 / −4.46 | 早期统计层有口径错误（sd、n 列、哈希引用） |

---

## 8. 可检测性模型

把全部数据压成一条经验规则：

```
可见性 ≈ f( 工作集 / L2容量 , 持续触碰 , 与观测端同 socket , 采样率 × 窗口 )
```

| 工作集 | 典型行为 | 结果 |
|---|---|---|
| 2.5–40 MB，持续 | heap spray | 81–90% （是） |
| 128 MB，一次性 | 构建期 memset | 36 MB 冲顶，但**与良性同构** （注意） |
| 4 KB | 堆攻击的 target 页 | 仅在 oracle 指定时可见 （注意） |
| 3.3 KB | P+P 驱逐集 | 同 socket 可测（统计量足够时）；跨 socket 不可见 （否） |
| 代码页 | 内核 syscall 路径 | ≤1.5 tick （否） |

---

## 9. 部署建议

1. **热点做分诊**：输出"大足迹活动""某个已知集合被占满"这类候选，附置信度；
2. **判决交给内容**：tcache/fastbin 指针一致性、chunk size/对齐、栈 canary/返回地址、CFI；
3. **已知受害者优先**：只盯它的 set（金丝雀），成本可控；
4. **必须同 socket**：跨 UPI 观测会损失约 2/3 的动态范围；
5. **报告动态范围**：任何"没看见"的结论都必须先给出该配置下的 hot/cold 差值。

---

## 10. 复现索引

| 内容 | 路径 |
|---|---|
| 采集/分析脚本 | `data/attack-hotspots-code/`（`collect_*.py`、`analyze_*.py`、`build_evset.py`、`make_targets_meta.py` 等） |
| 原始时间序列 | `data/timeseries3_*`、`timeseries5_*`、`timeseries6_*`、`blind1_*`、`spray1_*`、`meta1_*`、`sc2_*`…`sc13_*`、`k1_*` |
| 分布校准 | `data/test22_hit_rtt.csv`、`data/test22_miss_rtt.csv` |
| 侧信道审计数据 | `data/attack-hotspots-code/dma_runs_r004/`（9 批 `probe.csv` + canonical 统计层） |
| 图 | `figs/*.png`（`spray_hotspot_zh`、`sc12`、`sc13`、`sc7_llc_occupancy_zh` 等） |

典型命令：

```bash
# clean 环境原语
bash data/attack-hotspots-code/run_clean_hotspot.sh
python3 data/attack-hotspots-code/analyze_clean6.py --prefix timeseries6

# heap spray 规模扫描
bash data/attack-hotspots-code/run_spray_collect.sh
python3 data/attack-hotspots-code/analyze_spray.py

# 侧信道（需先建 socket 0 驱逐集）
sudo -n python3 data/attack-hotspots-code/collect_s0.py none attack
```

---

## 11. 局限与未覆盖

1. **无真实恶意软件**：全部是 how2heap / CTF / easy-linux-pwn 等教学原语；
2. **单机单卡**：换硬件、换核、换 socket 都需要重新校准；
3. **相位未分辨**：窗口均值无法区分 prime / victim / chase，F+R 的 flush/reload 会互相抵消；
4. **缺 placebo 集合对照**：尚未用"prime 另一组不同 set"来证明信号跟随集合；
5. **内核只测了 text 行**，未测 per-CPU 数据、页表、调度器队列；
6. **内容校验未集成到实时链路**：元数据校验在多线程程序上仍会 `inconclusive`；
7. **未覆盖**：内核 rootkit、自定义分配器、低频/休眠规避、L1/L2 内不进入 LLC 的短操作。

---

*本汇总的数字均取自对应的单实验记录与原始 CSV；涉及侧信道的最终数字以审计后的 canonical 统计层为准（3 次重复、逐行配对、对照扣除）。*
