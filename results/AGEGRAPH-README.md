> **复现请先看 [`../AGEGRAPH-REPRODUCE.md`](../AGEGRAPH-REPRODUCE.md)**（环境、命令、校验值、故障排查都在那里）。
> 本文件只是逐次运行的原始记录。

# 年龄图（DMA 单发探测）—— 协议、坑、复现

产物：`results/agegraph.png`、`results/agegraph_age.csv`、`results/agegraph_promo_r{0..3}.csv`、
`results/agegraph_occupancy.csv`、`results/cbox_400.csv`

## 结论（本次实测，2026-12-02，pbase=0xc00000000）

| 图 | 结果 |
|---|---|
| A 插入年龄曲线 | k=0..12 存活 93–100%，k=13 起下滑，**50% 交点 k≈16.4**，k≥20 落到 10–20% 地板 |
| B 命中提升 | 50% 交点：r=0 → 15.5，r=1 → **17.7**，r=2 → 17.9，r=3 → 17.4；一次命中约换取 +2 次插入的寿命，2 次以上饱和 |
| C 占用饱和 | 同 set 实际驻留 ~13–15 行（规格 20 way），T 在 k=15–16 起基本必被驱逐 |
| 负对照 | 换用**异 slice** 的 20 行池，k=24 时 T 仍 10/10 存活 → 驱逐确由同 set 同 slice 冲突造成 |

## 一次试验做了什么

`gb_prime` 的 `age` 模式（一次原子完成，避免多文件分步写的竞态）：

```
清场（池行 + T 全 clflush） → access T（插入，硬件按插入年龄 M 放置）
→ r 次命中 T（提升） → k 次真插入（每次 flush+access，所以是插入不是命中）
→ prime 参考行 C / flush 参考行 F → 静默
```

驱动侧随后按 **T → C → F 各探一次**，用「T 更像 C 还是更像 F」判命中。

## 六个必须知道的坑

1. **大页物理基址每次启动都变**。8 月那套 21 行偏移是在 pbase=0x400000000 下挑的；
   现在 pbase=0xc00000000，同样的偏移会散到不同 slice，完全不冲突（实测 k=40 也驱逐不了 T）。
   → 必须先用 `mes_cboxmap.py` 在当前基址重建 slice 映射，再挑同 slice 的 20 行。
2. **DMA 读不分配**。三条证据：冷行连探 6 次始终 100；64MB CPU flush 后 T 从 93 变 100；
   用 DMA 探同 slice 的 20 行并不驱逐 T。所以探针是非破坏性的，可以全组扫描。
3. **命中带会漂移**（几分钟内 92→95）。固定阈值必翻车 →
   每次试验内同窗测 hit/miss 参考，用最近质心分类。
4. **参考行 C 必须先 flush 再 prime**。否则它一直待在 L1/L2，LLC 里早已没有，
   探出来是 miss（表现为 C≈100，等于没有参考）。
5. `read_subset()` 依赖 bsearch 表，该表默认为空 → **恒返回 0**，静默空转。
   新文件一律用范围校验版 `read_lines_checked()`。
6. `mode`/`target.txt` 多个 mode 共用 id，跨 mode 切换要带唯一 id 并等 `age_result` 回执。

## 复现

```bash
# 0. 依赖：FPGA 侧 zc_dma_mem.ko + dma_scan_server_v3.py:9903；宿主 1GB 大页 1 页空闲
ssh pciefpga "cd /home/uisrc && nohup python3 dma_scan_server_v3.py 9903 > /tmp/dma9903.log 2>&1 &"
sudo mkdir -p /tmp/mes && sudo chmod 777 /tmp/mes
cd /home/riscv/PCIeDMA/scripts/mes && gcc -O2 -w -o gb_prime gb_prime.c
sudo ./gb_prime 2 &                       # 打印 vbase/pbase 到 /tmp/mes/gb_page.txt
sudo wrmsr -a 0x1a4 15                    # 关预取器

# 1. 在当前基址重建 slice 映射（400 个偏移，~40s）
python3 mes_cboxmap.py --n 400 --iters 10000 --out ../results/cbox_400.csv

# 2. 三条曲线
python3 mes_agegraph.py --phase age    --trials 30 --kmax 24
python3 mes_agegraph.py --phase promo  --trials 15 --kmax 24
python3 mes_agegraph.py --phase victim --trials 10

# 3. 出图
python3 plot_agegraph.py
```

## 悬而未决

- **有效容量 ~13–15 而不是 20**。20 行同 set 同 slice 的池，稳态只驻留 13–15 行；
  是背景流量占 way、分类保守（阈值 2.5 cyc），还是 20 way 存在结构性保留，未定。
- **10–20% 的存活地板**：T 已被判为驱逐（中位 rtt=100，同 miss 参考）时仍有 ~15% 的试验读回命中带，
  可能是受害者选择本身带随机性，也可能是判据在边界上仍会漏判。
- 曲线是**统计量**（每点 15–30 次试验），不是单次状态机的确定性轨迹；
  单点 rtt 分辨率只有 5–7 cycles，单发判定的误判率约 5%。


---

## 补充：k 扩到 40（2026-12-02 下午）

命令：

```bash
python3 mes_agegraph.py --phase age   --trials 30 --kmax 40      # A: k=0..40
python3 mes_agegraph.py --phase occ   --trials 8 \
        --ks 0,4,8,12,14,15,16,17,18,20,22,25,28,30,35,40          # C: 占用到 40
python3 mes_agegraph.py --phase sharp --trials 25 --kmin 13 --kmax 24 \
        --out ../results/sharp24                                   # B: 同批次交错
python3 plot_agegraph.py
```

结果：

| 量 | 值 |
|---|---|
| A 50% 交点 | **17.67**（30 trials/点，k=0..40） |
| A 转折区 | k=16:70% → 17:63% → 18:43% → 19:23% → 20:17% |
| A 尾部 k=21..40 | 均值 14%，从 ~20% 缓降到 3–7%（线性斜率 −0.0044/次） |
| B 四个 r 的交点 | 15.72 / 15.62 / 15.53 / 15.42 → **位移 ≈ 0（甚至微负）** |
| C 占用 | k≥14 后稳定在 13–15 行 |

**关于尾部**：k>20 时池子绕回，插入的是之前用过的行；被驱逐过的行再次插入时
flush 是空操作，因此仍会产生新的驱逐压力。所以 10–20% 的"地板"不是纯噪声——
它在 20 次插入内从 ~20% 降到 ~5%，说明多数"暂时幸存"的行最终仍会被顶掉。

**关于漂移**：同一个 50% 交点在三次独立运行里分别是 15.44 / 15.72 / 17.67。
形状稳定，位置随机器背景负载漂移 ±1.5 次插入。跨批次比较位移时必须以同批次交错为准
（这也是之前 +2.2 假象的根因）。

**k>20 的语义**：横轴仍是"插入事件"，但插入的不再是新行，而是池内循环。
图上用 k=20 的竖虚线标出这一点。


---

## 补充 2：B 面板也扩到 k=0..40（同批次交错，50 trials/点）

```bash
python3 mes_agegraph.py --phase sharp --trials 50 --kmin 0 --kmax 40 \
        --out ../results/sharp40          # 41 k × 4 r × 50 = 8200 trials，56 秒
python3 plot_agegraph.py
```

| r | 0 | 1 | 2 | 3 |
|---|---|---|---|---|
| 50% 交点 | 17.25 | 17.33 | 17.45 | 17.44 |
| 相对 r=0 | — | +0.08 | +0.20 | +0.19 |

- 四条曲线在 k=0..15 都贴在 90–100%，在 k=16–18 一起塌落，尾部同样落到 5–25% 噪声带。
- **提升位移只有 ≈ +0.2 次插入**，仍小于判据分辨率（±0.3），只能给出上界"≤0.3 次插入"，不能确认非零。
- 这批的 r=0＝17.25，与 A 面板那批（17.67）在 0.4 之内；而 20 分钟前的另一批（sharp24）是 15.72。
  再次说明**批次间漂移远大于批内误差**：绝对位置不可跨批比较，位移必须同批测。


---

## 补充 3：复现 Abel & Reineke (nanoBench) Fig.3

论文图：`1911.03282v2.pdf` 第 9 页 Fig.3，"Ivy Bridge Age Graph for the Acc. Seq. ⟨wbinvd⟩ B0 … B11 B4"。

```bash
python3 mes_repro_fig3.py --fills 14 --nmax 20 --trials 200 \
        --out ../results/fig3_repro14.csv
python3 plot_fig3.py
```

协议（`gb_prime` 的 `repro3` 模式）：clflush 全部目标行与新鲜行 → 按序访问 B0..B13
→ 再访问一次 B4 → N 次「flush+访问」新鲜行 → prime 参考行 C / flush 参考行 F。
驱动打乱顺序逐行探测，每 trial 只测一次 C 作为同刻参考。

结果（200 trials/点，bootstrap 95% CI）：

| 行 | 50% 交点（新鲜块数） |
|---|---|
| B3 | 7.96 [7.67, 8.80] |
| **B4（多命中一次）** | **7.91 [7.32, 8.44]** |
| B5 | 9.17 [8.76, 9.62] |

- 相邻中点 = 8.56；若命中带来 **+1 个位置**（论文效应），B4 应落在 **8.96**，在 CI 之外 → **被排除**。
- 结论：本机 B4 的曲线**没有右移**，位移 ≤ +0.5 个位置；论文在 Ivy Bridge 上看到的是 +1。

与论文的差异（图注也写了）：

1. **填 14 路而不是 20 路**：20 路时 N=0 的基线只有 ~65%（有效容量 < 20），填满会破坏基线。
2. **横轴没有 follower-set 压缩**：论文 12 路却画到 200 新鲜块（≈1/16 压缩），本机 1 条新鲜块 = 1 个位置。
3. **聚合口径**：论文是 64 个 set 的命中计数，本机是 200 次试验的命中比例。

异常：B7 的位置（8.75）低于 B6（9.56），三次运行一致；论文正文也提到曲线"shifted by about 16 (except …)"，即存在例外。


---

# ⚠️ 重大更正（2026-12-02 下午，由"改成 B2/B6/B8 命中"触发）

**此前"命中不提升（+0.2）"的结论在满集语境下是错的。**

发现的协议缺陷：
1. 驱动里 `hits = [0] * n`（每行命中计数）覆盖了新增的命中下标列表 `hits`，
   导致 `--hit N` 实际命中到别的行（日志里 `hit=3`、`hit=8` 即此）。
2. 更关键的是**时序**：额外命中紧跟在填充之后发出，此时填充的 fill 还在途中，
   这次命中不更新年龄。在填充与命中之间插入 ~200k cycle 的等待后，保护立刻出现。

修正后的结果（填 14 路，200 trials/点，settle 200k cycles）：

| 行 | 50% 交点（新鲜块） |
|---|---|
| B3（对照） | 6.68 |
| **B4（多命中一次）** | **19.43** |
| B5（对照） | 7.57 |
| **B6 / B8（同时多命中）** | **>20 / 19.83** |
| 其余 | 3.2–12.5 |

即：**满集里一次命中给出极强保护**（B4 到 N=20 仍有 58%，从不跌破 50%），
负对照（`--hits 99` 不命中 + 同样等待）下 B4 正常衰减到 0.13。

**但在空集语境下（agegraph 的 sharp 相位）加了同样的 settle 后，位移仍然是 +0.1~0.2。**
所以正确表述是：**命中提升是状态依赖的** —— 只在 set 接近满时才"粘住"。

产物：`fig3_repro.png`（B4，已用修正数据重画）、`fig3_hits468.png`（B4/B6/B8 同时命中）、
`fig3_settle.csv`、`fig3_hits468_settle.csv`、`fig3_repro_settle.png`。
旧图 `fig3_repro_hit2.png` / `fig3_repro14_hit2.csv` **作废**（无 settle）。


---

## 补充 4：换 cache set 的交叉验证（set 14 / slice 0）

```bash
python3 mes_cboxmap.py --base 0x380 --n 1200 --iters 8000 --out ../results/cbox_380.csv
python3 mes_repro_fig3.py --fills 14 --nmax 20 --trials 200 --hits 4 --delay 200000 \
        --pool-map ../results/cbox_380.csv --pool-t 0x21a0380 \
        --out ../results/fig3_set14.csv
python3 plot_fig3.py ../results/fig3_set14.csv ../results/fig3_set14.png 4
```

| 量 | set 6 / slice 8 | **set 14 / slice 0** |
|---|---|---|
| B0 交点 | 4.12 | 5.49 |
| B3 交点 | 6.50 | 8.17 |
| **B4（多命中一次）** | **>20** | **>20** |
| B5 交点 | 8.70 | 8.97 |
| B13 交点 | 12.98 | 14.65 |
| fill=20 时 B0 驻留 | 3% | 1% |
| fill=20 时 B19 驻留 | 96% | 98% |

结论：**竞争式结构（阶梯）与命中提升在两个 set、两个 slice 上都复现**；
绝对位置差 ~1–1.5 次插入（容量差异），提升幅度同为"到 N=20 仍不跌破 50%"。
容量缺口（14–18 而非 20）在两处都出现 → 是全局背景占用，不是某个 set 的属性。

**顺带排除**：socket 1 不可用。FPGA 在 socket 0 的 PCIe 上，跨 UPI 后
hit/miss 都读 102–105（socket 0 上是 92–96 / 99–101），判决带消失。
