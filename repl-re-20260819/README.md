# 替换策略逆向复现实验代码归档（2026-08-19）

本目录包含"Broadwell-EP L3 替换策略逆向复现"实验的完整代码，覆盖宿主机与 FPGA 板卡两侧。
配套报告：`reports/REPL-RE-REPORT-20260819.md`（结果与结论）、`reports/REPL-RE-METHODS-20260819.md`（具体方法）。

## 目录结构

```
repl-re-20260819/
├── host/
│   ├── mes/              # 宿主机 MES/驱逐实验基础设施（gb_prime + 编排脚本）
│   │   ├── gb_prime.c    #   核心：1GB 大页 + R14 双区域 prime 服务
│   │   │                 #   模式: scan/test/cputest/evict21/flushprobe/flood1/seq
│   │   │                 #   seq 模式: clflush 池 → 按序执行序列 → prime/flush 参考基准
│   │   ├── mes_validate2.py / mes_validate3.py   # MES 验证（判别器校准后）
│   │   ├── mes_verify_pmu.py                     # PMU 驱逐集 DMA 统计验证
│   │   ├── mes_setdueling.py / mes_setdueling_dma.py  # set-dueling（CPU 计时版 / DMA 版）
│   │   ├── mes_agecurve.py / mes_agecurve2.py    # 插入年龄曲线（flood1 模式）
│   │   ├── mes_dma_m2m3.py / _v2 / _v3           # DMA 验证 M2/M3（直接/衰减校准/参考基准）
│   │   ├── extend_pool.sh                        # R14 区域 slice-0 行池扩池
│   │   └── mes_reduce*.py, mes_orchestrate.py 等  # 早期尝试（哈希模型阶段）
│   ├── tcp/              # DMA 控制面客户端
│   │   └── dma_client.py #   宿主机 → pciefpga 的 TCP 客户端（PING/PROBE/LIST/BLOCKS/SCAN）
│   └── nanobench/        # nanoBench 侧脚本（PMU+模拟器协作）
│       ├── design_discriminative.py + measure_discriminative.py  # M2 vs Abel/SRRIP/LRU 判别
│       ├── design_m2m3.py + measure_m2m3.py                      # M2 vs M3 判别
│       ├── design_m2m3_dma.py                                    # DMA 版约束设计（≤21 块）
│       ├── mc_mr23.py / mc_psweep.py / mc_randvictim.py          # 随机化假设 MC 检验
│       ├── discriminative_*.json                                 # 判别序列数据
│       ├── ageTransition.py.PATCHED    # 修复 list/dict bug 的版本
│       ├── r14_probe.c.PATCHED         # 跨段 mmap 修复（原版只支持前 4MB）
│       └── replPolicy.py.REF           # 排名工具（参考，未修改）
├── fpga/                 # pciefpga 板卡侧（scp 自 pciefpga:/home/uisrc/）
│   ├── dma_scan_server.py / _v2 / _v3   # TCP 扫描服务器（9901/9902/9903 端口）
│   ├── ReEngineering*.py               # 论文原始 MQTT 扫描脚本
│   ├── zc_dma_mem.ko                   # FPGA DMA 内核模块（/dev/zc_dma_mem_0/_1）
│   └── kernelPrune.py / lru_test.py / 1test_mem.py  # 板卡侧辅助脚本
└── reports/              # 实验报告与方法文档
```

## 关键构建命令

```bash
# gb_prime（宿主机，mes 实验基础设施）
cd host/mes && gcc -O2 -w -o gb_prime gb_prime.c
# r14_probe（跨段版，需放回 nanoBench/pmutest/ 编译）
gcc -O2 -o r14_probe r14_probe.c.PATCHED
# FPGA 内核模块
scp fpga/zc_dma_mem.ko pciefpga:/home/uisrc/ && ssh pciefpga "insmod /home/uisrc/zc_dma_mem.ko"
```

## 运行依赖（环境前提）

- 宿主机：nb.ko 加载 + R14 512MB（`sudo insmod kernel/nb.ko; echo 512 > /sys/nb/r14_size`）、
  预取器关闭（`sudo wrmsr -a 0x1a4 15`）、1GB 大页 1 页空闲、python3.8
- pciefpga：zc_dma_mem.ko 加载、dma_scan_server_v3.py 运行在 9903 端口
- 宿主机与 pciefpga 均免密 sudo

## 复现顺序

见 `reports/REPL-RE-REPORT-20260819.md` 第十三章（R0-R9）。核心链路：
replPolicy 排名（粗筛）→ 判别序列设计+聚焦测量（精判 M=2）→ ageTransition/setDueling（行为参数）
→ DMA 验证（MES 语义级已成立；M 参数级受本机状态衰减限制，见报告 §9）。

## 已知限制（报告 §6/§9）

1. L1/L2 掩蔽：CPU 探针访问到不了 L3
2. 300-380 cycles 区间 L3 命中与干净 DRAM 重叠，不可判驱逐
3. DMA 探针薄分离（~6 cyc），本机背景流量使 L3 驻留状态毫秒级衰减，
   当前 TCP+文件管道的探测延迟（~50-100ms）> 状态寿命——后置驻留测量不可靠，
   需连续扫描架构（FPGA 无触发循环探测）才能完整做 M 参数级 DMA 验证
