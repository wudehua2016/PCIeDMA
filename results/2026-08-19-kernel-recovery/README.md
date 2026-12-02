# 内核物理地址恢复实验数据（2026-08-19）

复现论文 Case II（LLC 热函数定位 / KASLR 绕过）的完整数据。

## 文件清单

| 路径 | 内容 |
|---|---|
| `block_scan_283rounds/` | 主实验：283 轮 × 13,313 个 2MB 块（4GB–30GB）的 DMA 读延迟。每行 `addr_hex,rtt_hex`（rtt<100 = LLC 命中）。共 377 万条 |
| `block_scan_283rounds.tar.gz` | 同上，打包版（11MB） |
| `kernel_text_64B_4sweeps/` | 细粒度扫描：内核代码段 0x2ed800000-0x2ee802401，64B 步长 × 4 轮，每轮 262,289 行。用于函数级热区指纹 |
| `kernel_text_64B_4sweeps.tar.gz` | 同上，打包版（3MB） |
| `blocks.txt` | 2MB 块地址列表（13,313 条，4GB–30GB，由 /proc/iomem System RAM 生成） |
| `pilot.csv` | 8KB 步长试点扫描（2050 条，热/冷验证用） |
| `llc_heatmap.png` | 论文图 8 风格热图（283 轮驻留率） |
| `report.txt` | 分析报告（TOP20 热块 + 内核段统计 + ASCII 热图） |

## 关键结果

- 热块 19 个（0.14%），与论文的 20 个（0.13%）吻合
- **盲恢复内核物理位置：0x2ed800000（误差 0 字节）**——指纹 = 代码尾块(0x2ee8, 100%) + 数据头块(0x2ef6, 99.6%) 间距 0xE00000 唯一匹配
- 尾块内容：`__x86_return_thunk`/retpoline thunk + `__do_softirq`（retbleed 缓解最热代码）
- 数据头块：`init_stack`/`tasklist_lock`/`softirq_vec`
- 神秘热簇：0x46f6-0x46fc（17.7GB，连续 4 块 93-100%，kpageflags 与内核文本同为特殊页 0x100000000，待确认）

## 复现/分析工具

见 `../../scripts/tcp/`：`build_kernel_blocklist.py`、`run_kernel_blocks.py`、
`analyze_blocks.py`、`analyze_hotfuncs.py`、`make_heatmap.py`（python3.8）。

## 采集环境

- 宿主机：Broadwell-EP E5-2680 v4，31GB，IOMMU 关，内核 KASLR 本 boot 滑到 0x2ed800000
- FPGA：pciefpga（Xilinx 7 系，PCIe Gen2 x1），zc_dma_mem 驱动，TCP 控制面（dma_scan_server.py，端口 9903）
- 阈值：rtt < 100 cycles = LLC hit（1 cycle ≈ 16ns，hit≈1500ns / miss≈1600ns）
