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
