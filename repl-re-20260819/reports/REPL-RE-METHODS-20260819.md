# Broadwell-EP L3 替换策略逆向复现——具体实验方法

**文档 ID**：REPL-RE-METHODS-20260819（配套报告：REPL-RE-REPORT-20260819.md）
**平台**：E5-2680 v4，L3: 20-way / 28672 sets = 14 CBox × 2048 sets / 64B line，set_index = PA[16:6]，slice = hash(PA)
**核心方法论**：同一套策略代码双运行——cacheSim 纯软件预测 + 真硬件 PMU 实测——比对提取参数

---

# 第 0 部分：环境准备（每轮实验前必须执行）

## 0.1 加载内核模块并分配 R14 内存

```bash
cd /home/riscv/nanoBench
sudo insmod kernel/nb.ko
sudo chmod 666 /sys/nb/*
echo "512" | sudo tee /sys/nb/r14_size >/dev/null
head -3 /sys/nb/r14_size    # 确认: R14 size / vaddr / 物理基址
ls -la /dev/nb_r14          # R14 mmap 设备（nb_km.c 已含 mmap 修改）
```

**R14 基址注意**：每次 insmod 物理基址不同（本日 = 0x117a8a000）。7 月调校的地址生成与旧基址绑定——基址变化后 getNewAddressesInCBox 对 cBox=0 会 MAX_TRIALS=100000 失败。

## 0.2 关闭硬件预取器（全部核心）

```bash
sudo wrmsr -a 0x1a4 15      # bits 0-3: L2 硬件预取器全关
```

## 0.3 CBox 探针冒烟测试

```bash
sudo taskset -c 0 pmutest/r14_probe 4096   # 期望输出 argmax=CBox_NN（clflush 隔离的 CBox PMU argmax）
```

**探针原理**：对单个地址做 clflush + 重载 + 读取全部 14 个 CBox 的 LLC_LOOKUP 计数器，argmax CBox = 该地址的归属 slice。每次探测 ~2-4 秒（200k 次 flushload + 基线）。置信度 = winner/runner-up 比（5x-999x 即稳定）。

---

# 第 1 部分：replPolicy 全策略排名（Phase 1）

## 1.1 实验目的
对 329 种 QLRU 变体 + 经典策略（FIFO/LRU/PLRU/MRU/NRU/SRRIP）逐一评估"其预测命中序列与硬件实测的偏差"，输出距离排名。

## 1.2 实验原理
1. 生成随机访问序列：nRandSeq 条，每条含 lRandSeq 个块（唯一块名 I0..In，随机顺序拼接），其中随机一半块带 `?` 后缀 = 探测块（其访问命中被计数）
2. 硬件实测：getActualHits(seq) 在真硬件执行该序列，用 L3_HIT 性能计数器统计探测块的总命中数（wbinvd 隔离 + 中位数聚合）
3. 模拟器预测：cacheSim.getHits(seq, 策略类, assoc=20) 对同一序列做纯软件模拟，输出同口径命中数
4. 距离：全序列累计的 |预测−实测| 偏差（或失配序列数）
5. 排名：距离最小 = 最匹配策略

## 1.3 具体命令

```bash
cd /home/riscv/nanoBench/tools/CacheAnalyzer

# 快速版（先看趋势, ~15-30 min）
sudo python3.8 -u replPolicy.py -level 3 -nRandSeq 50 -lRandSeq 80 \
    -nMeasurements 3 -best -allQLRUVariants \
    -output ../../output/replPolicy_quick_20260819.html -logLevel WARNING \
    > ../../output/replPolicy_quick_20260819.log 2>&1

# 全量版（正式结果, ~1-2 h；本日实测快速完成因缓存）
sudo python3.8 -u replPolicy.py -level 3 -nRandSeq 200 -lRandSeq 80 \
    -nMeasurements 7 -best -allQLRUVariants \
    -output ../../output/replPolicy_full_20260819.html -logLevel WARNING \
    > ../../output/replPolicy_full_20260819.log 2>&1
```

## 1.4 关键参数与函数

| 参数 | 值 | 含义 |
|---|---|---|
| -level 3 | L3 | 目标缓存层 |
| -nRandSeq 50/200 | | 随机序列条数 |
| -lRandSeq 80 | | 每条序列的访问块数 |
| -nMeasurements 3/7 | | 每条序列硬件重复测量次数 |
| -best | | 排名模式（不因单一失配中止） |
| -allQLRUVariants | | 展开全部 329 种 QLRU 参数组合 |
| assoc | 20（getCacheInfo(3).assoc） | 路数（硬件实测） |
| getActualHits | runCacheExperiment(level=3, clearHL=True, loop=1, **wbinvd=True**, agg='med') | wbinvd 每次测量前清空缓存；中位数抗噪 |

## 1.5 测量结果获取
排名行格式 `策略名: 距离`，`grep -E "^[A-Za-z_0-9]+: [0-9]+\.[0-9]+$" LOG | sort -t: -k2 -n`。

## 1.6 已知局限（重要）
随机序列区分度不足——全量 200 条时 TOP-25 并列 187.0（93% 错配地板）。7 月文档已记录此现象；解决路径 = 第 2 部分的判别序列。

---

# 第 2 部分：模拟器判别序列 + 聚焦测量（Phase 4，决定性）

## 2.1 实验目的
解决随机序列区分度不足：由模拟器搜索"候选策略预测分歧最大"的序列，再在硬件上聚焦实测，用少数高信息量序列直接判谁是真身。

## 2.2 第一步：判别序列设计（纯软件）

脚本：`output/design_discriminative.py`
```bash
cd /home/riscv/nanoBench/output
python3.8 design_discriminative.py    # 无需 sudo，纯 cacheSim
```

方法细节：
1. **候选策略**（待区分）：`QLRU_H11_M2_R2_U1`（排名第一）、`QLRU_H11_M1_R0_U0`（Abel 桌面）、`SRRIP`、`LRU`
2. **序列生成**：`rand_seq(nblocks, nprobe)`——21-45 个唯一块 `I0..In` + 10-25 个随机探测块（`Ii?`），随机打乱拼接
3. **模拟**：`cacheSim.getHits(seq, 策略类, 20, '0')` 对每个候选计算预测总命中数（getHits 只计 `?` 块）
4. **分歧度** = max(预测命中) − min(预测命中)，5000 条序列中取分歧度 top-10
5. **stub 导入**：必须先 `sys.modules['kernelNanoBench'] = types.ModuleType('kernelNanoBench')` 再 import cacheSim（绕过硬件层）

产出：`discriminative_seqs.json`（top10 序列 + 各策略预测命中数）。

## 2.3 第二步：硬件聚焦实测

脚本：`output/measure_discriminative.py`
```bash
cd /home/riscv/nanoBench/output
sudo python3.8 measure_discriminative.py 5   # 前 5 条判别序列
```

方法细节：
1. 对每条判别序列：`actual = getActualHits(seq, 3, '0', 0, 0, nMeasurements=7)`（与 replPolicy 同口径：wbinvd + L3_HIT + 中位数）
2. 对每个候选策略：`pred = cacheSim.getHits(seq, 策略类, 20, '0')`
3. 误差 = |pred − actual|；该序列的"胜者" = 误差最小的策略
4. 总得分 = 胜出序列数（并列都计）

## 2.4 结果判读
- M=2 家族（H11_M2_R2_U1 + H00_M2_R2_U0 + H21_M2_R2_U0）得分 7/15
- Abel M=1：1/15；SRRIP：0/15 → **M=2 确立**
- seq5 实测 13，M2R2U1 预测 13（零误差），LRU 差 5、Abel 差 3

---

# 第 3 部分：setDueling 检测（Phase 2）

## 3.1 实验目的
检测不同 L3 set 是否运行不同替换策略（Intel set-dueling 机制）。

## 3.2 原版 CacheAnalyzer 方法（本日失效，原因记录）
```bash
sudo python3.8 -u setDuelingLarge.py -nSets 300 -loop 5 -length 21 \
    -nMeasurements 5 -output ../../output/setDueling_large_20260819.html
```
方法：随机采样 500 个 L3 set，每 set 执行 21 访问序列（assoc+1 块，全 `?`），测 L3_HIT 分布。
**失败原因**：地址生成对 cBox=0 过滤依赖 7 月 R14 基址，本日基址下 MAX_TRIALS fallback → "memory area too small"。

## 3.3 替代方法：DMA 探测版（论文仪器口径）

脚本：`PCIeDMA/scripts/mes/mes_setdueling_dma.py`

1. **组构造**（每组 21 个同槽位行）：
   - 从 7 月 slicehash 成果 `nanoBench/pmutest/slicehash/output/eviction-sets.csv` 取 (slice,set) 组的 19 个唯一偏移（注意：每行 addr_0 是绝对地址、其余是偏移；且 0x180 与 addr_0 重复 → 实际 19 唯一）
   - 用 uncore-pmu-monitor --probe 在 1GB 大页（pbase=0x400000000）stride 候选（k×0x20000，保持 set_index 不变）中 PMU 探测补第 20 行
   - 用 r14_probe 在 R14 区域补第 21 行（R14 的切片哈希窗口与 1GB 页不同，slice 密度分布不同）
   - gb_prime 双区域映射：1GB hugepage + /dev/nb_r14 mmap
2. **prime**：gb_prime scan 模式 + subset=[]（对 21 行各 maccess 一次，不淹没）
3. **探测**：dma_client blocks（FPGA 批量 MRd 21 个物理地址），rtt < 100 cycles = LLC 驻留
4. **统计**：每组 10 轮，跨组命中数分布

**跨区组构造的验证链**（回应"跨区 slice 不一致"疑虑）：
- **set_index**：set_index = PA[16:6] 是**纯位段切片、无哈希**（7 月 slicehash 工作已确证）——R14 行的 set_index 由 offset 算术保证（(R14基址+offset)>>6 & 0x7FF = 目标 set）
- **slice**：每行用 r14_probe **逐行实测**（clflush 隔离 + CBox PMU argmax），argmax=CBox_0/1/2 与目标 slice 匹配才采用——不是按"哈希窗口"假设的
- "R14 哈希窗口不同"只影响**哪些 offset 恰好落在目标 slice**（故需探测找行），不影响"已实测验证的行是否在目标 slice"
- **本日 60% vs 7 月 90% 驻留率的真实原因**：测量协议差异——DMA 探测发生在 prime 之后 50-200ms（文件同步+TCP），期间背景进程/OS 会驱逐 L3 行（衰减窗口）；7 月用 L3_HIT 计数器在访问序列执行期间统计（微秒级窗口，无衰减）。另有 DMA 探针薄分离（~6 cyc）的分类噪声。该衰减噪声未量化，故本日 set-dueling 证据维持"弱"。

## 3.4 判定标准
单峰（众数集中、无两个分离峰）= 未检测到 dueling 特征；双峰 = 有 dueling。本日 4 组分布 {8..16} 单峰（证据弱：衰减噪声未量化）；7 月 500 sets 的 min=18.80/max=19.00/stdev=0.033/kurtosis=10.09 单峰（较强但仍有稀疏采样局限）。**严谨表述：在现有采样密度与组构造精度下，未检测到 set dueling 的统计特征**。

---

# 第 4 部分：ageTransition 年龄迁移实验（Phase 3）

## 4.1 实验目的
直接测量插入年龄（新块进入时的 age）与命中提升（hit 后 age 归 0 的强度）。

## 4.2 实验设计（4 个子实验，工具脚本 ageTransition.py）

**Exp1 插入年龄**：填满缓存（20 块 B0..B19）→ 访问 B0 → 依次插入 N 个 fresh 块 → 探测 B0。B0 首次被驱逐时的 N = 插入年龄函数。

**Exp2 命中提升**：填满 20 块 → 对 B0 命中 nHits 次（nHits=1,2,3）→ 插入 1 个 fresh 块 → 探测 B0。存活 = 提升生效。

**Exp3 受害者选择**：执行 21 访问序列 → 逐个探测 B0..B20 找被驱逐者。

**Exp4 完整年龄图**：getAgesOfBlocks——对每个 nFresh∈[0,assoc)，在序列后追加 nFresh 个新块 + 探测块，nMeasurements=20 中位数聚合，输出每个事件（L3_HIT/L3_MISS）随 nFresh 的变化。

## 4.3 具体命令

```bash
cd /home/riscv/nanoBench/tools/CacheAnalyzer
sudo python3.8 -u ageTransition.py -output ../../output/ageTransition_20260819.html \
    -logLevel INFO > ../../output/ageTransition_20260819.log 2>&1
```

## 4.4 本次修复的遗留 bug
`ageTransition.py` 第 135 行：`nbDict[b]` 是**测量 dict 的 list**（每次 nFresh 一个），7 月代码对其调 `.items()` → `'list' object has no attribute 'items'` 崩溃（Exp4 从未跑完）。修复：遍历 series，聚合各事件序列后再输出。

## 4.5 结果与伪影判定
- Exp2：nHits=1/2/3 B0 均存活（L3_HIT=1.00）→ **命中提升存在** ✅
- Exp3：受害者 = **B13, B14, B15**（中间位置，非最早行）→ 按龄淘汰 ✅
- Exp1/Exp4：受 L1/L2 掩蔽伪影影响（见第 6 部分限制 #1）⚠️

---

# 第 5 部分：MES 驱逐行为验证（辅助实验，同方法链）

## 5.1 延迟校准（一切驱逐判定的前提）

**flushprobe 模式**（gb_prime）：`clflush(T)` 后立即计时访问 T → 干净 DRAM 参考延迟。
实测：中位数 **348 cycles**（分布 320-384，个别 1448 = 拥塞）。

**本机延迟地图**（rdtscp 计时，2.4GHz）：
| 状态 | 周期 |
|---|---|
| L1/L2 命中 | 84-168 |
| L3 近 slice 命中 | 200-400 |
| 干净 DRAM | 320-384（中位 348）|
| 拥塞 DRAM | 600-1448 |

## 5.2 驱逐测量协议（关键！）

1. `clflush(T)` + `maccess(T)` → T 驻留且 age 0
2. 淹没：20 行同槽位（flush 后 100 passes 访问）
3. **直接计时访问 T（不再 flush！）**——之前"每次测量前 flush"的错误协议测到的是内存拥塞（1448）而非驻留
4. 判别器：<170 = 驻留（L1/L2），>250 = 驱逐；300-380 区间因 L3/DRAM 重叠不可判（见限制 #2）

## 5.3 验证矩阵
| 测试 | 协议 | 期望 | 实测 |
|---|---|---|---|
| MES20 → T | 20 行淹没 | 驱逐 | 7/7（284-344） |
| MES19 → T | 19 行淹没 | 驻留 | 6/7（84-136） |
| MES20 → T3（异 slice） | 负对照 | 驻留 | 5/5（108-168） |
| evict21 | 20 行 + 第 21 次插入 | T 成受害者 | 328-376 ⚠️ 全部落在 300-380 不可判区间——**不构成硬证据**，仅为逻辑推断的一致性观察 |

---

# 第 6 部分：本机工具链限制（方法学层面必须交代）

1. **L1/L2 掩蔽**：CPU 探针访问命中 L1/L2 时根本不产生 L3 事件 → L3_HIT=0 被误读为"驱逐"（ageTransition Exp1/Exp4 的"插入年龄 0"即此）。DMA 探针天然绕过 L1/L2（论文选用 DMA 的核心动机）。
2. **异步 fill 重叠**：clflush 后第一次 load 无消费者，CPU 不等数据返回；计时访问实测 ~312 = fill 完成延迟。导致 L3 命中（200-400）与干净 DRAM（320-384）重叠 → 300-380 区间无法判驱逐。
3. **DMA 探针薄分离**：hit≈94 vs miss≈100 cycles（仅 ~6 cyc），本机背景噪声下单发不可判，需 100 次统计均值。
4. **R14 基址敏感**：地址生成器与 insmod 时的 R14 物理基址绑定。
   - 澄清：CacheAnalyzer 存在**两条地址路径**——① 探针路径（getCBoxOfAddress / r14_probe）：运行时读取当前基址实测每行 slice，**基址无关**（本日 DMA 方案走此路径）；② 软件哈希生成路径（getNewAddressesInCBox）：绑定 7 月调校基址，基址变化即 MAX_TRIALS 失效
   - 系统修复方向：地址生成改为运行时探针校准（每次启动按当前 R14 基址重建候选集），消除跨会话不可复现性

---

# 第 7 部分：方法学结论

1. 策略族与 M 参数：replPolicy 排名（粗筛）→ 模拟器判别序列 + 聚焦实测（精判）——两级递进，M=2 家族确立
2. 行为参数：ageTransition Exp2（命中提升 ✅）、Exp3（按龄受害者 B13-B15 ✅）、setDueling（无 ✅）
3. 全部判定基于"模拟预测 vs 硬件实测"同源比对，模拟器与测量共用同一份策略代码（cacheSim）
4. 与 7 月方法的关系：沿用 7 月的 PMU+模拟器框架；新增判别序列环节解决 93% 噪声地板；修复 ageTransition 崩溃；DMA 版 setDueling 替代 R14 基址敏感的 CacheAnalyzer 路径
