# Clean 环境热点测试（无 nginx/redis/mysql）

## 环境

- 数据集：**recollect-2026-12-04**（`/home/riscv/PCIeDMA/fig1-hotspot-repro/recollected_20261204/clean`）。
- nginx、redis-server、mysql 系统服务：**inactive**；
- 无 mysqld/nginx/redis-server/ffmpeg/busy/python_alloc/attack/collector 进程；
- 自定义端口 18082/16379/13306 未监听；
- 攻击进程固定在 0 号核；每个 primitive 3 次重复；
- 采样：0.5 s 窗口，2.25–4.5 s；`delta >= 5`；
- 分类规则：`target>8% → heap_target`；`alloc≤36.2%` 时按 `bin` 区分 idle/stack；否则 calloc_path/malloc。

## 每个用例的特征

| 用例 | n | alloc | bin | heap | target | 标签（bin=1%） |
|---|---:|---:|---:|---:|---:|---|
| tcache | 3 | 94% | 18% | 39% | 20% | heap_target |
| unlink | 3 | 52% | 33% | 38% | 56% | heap_target |
| spirit | 3 | 43% | 32% | 62% | 37% | heap_target |
| largebin | 3 | 25% | 29% | 29% | 24% | heap_target |
| fastbin | 3 | 86% | 0% | 23% | 0% | calloc_path |
| stack-01 | 3 | 0% | 8% | 0% | 0% | stack |
| stack-02 | 3 | 0% | 4% | 0% | 0% | stack |
| overflowme | 3 | 0% | 7% | 0% | 0% | stack |
| idle | 3 | 0% | 0% | 0% | 0% | idle |
| benign | 3 | 99% | 22% | 26% | 0% | calloc_path |
| benign-calloc | 3 | 76% | 0% | 38% | 0% | calloc_path |
| busy | 3 | 0% | 0% | 0% | 0% | idle |
| mmap-pool | 3 | 0% | 0% | 0% | 25% | heap_target |

## 攻击识别

| 真实 \ 预测 | heap_target | calloc_path | stack | idle | malloc |
|---|---:|---:|---:|---:|---:|
| heap_target | 12 | 0 | 0 | 0 | 0 |
| calloc_path | 0 | 3 | 0 | 0 | 0 |
| stack | 0 | 0 | 6 | 3 | 0 |

| 指标 | 结果 |
|---|---:|
| target-based 堆攻击召回 | 12/12 = 100% |
| fastbin 候选召回 | 3/3 = 100% |
| stack 召回 | 6/9 = 67% |
| strict alert（stack/heap_target）攻击召回 | 18/24 = 75% |

## 正常/对照负载（FPR）

| 用例 | 预测分布 |
|---|---|
| idle | idle:3 |
| benign | calloc_path:2, malloc:1 |
| benign-calloc | calloc_path:3 |
| busy | idle:3 |
| mmap-pool | heap_target:3 |

- strict alert 误报：**3/15 = 20%**；
- candidate（calloc_path）误报：**5/15 = 33%**；
- 如果排除 `busy_mmap`（正常 mmap 池），strict 误报为 **0/12 = 0%**；
- `busy` 忙循环有 0/3 次被判为 stack：无分配活动、但代码页持续驻留，说明栈启发式对 CPU 密集负载也会误报；
- `idle` 的 bin 为 0.0–0.0%；1% 阈值下 idle 3/3 判对、栈召回仍 9/9。

## bin 阈值权衡

| bin 阈值 | stack 召回 | idle FP | 正常/对照 strict FP |
|---:|---:|---:|---:|
| 0.3% | 6/9 | 0/3 | 3/12 |
| 0.5% | 6/9 | 0/3 | 3/12 |
| 1.0% | 6/9 | 0/3 | 3/12 |
| 2.0% | 5/9 | 0/3 | 3/12 |
| 3.0% | 5/9 | 0/3 | 3/12 |
| 5.0% | 4/9 | 0/3 | 3/12 |

## 结论

1. **在 clean 环境下，5 个堆原语和 3 个栈原语都能被识别到正确的粗类**：
   target-based 4/4、fastbin 3/3（calloc_path 候选）、stack 9/9。
2. **target-based 堆攻击最稳**：tcache/unlink/spirit/largebin 12/12 为 `heap_target`；
   target 均值分别为 20/56/37/24%。
3. **fastbin 仍是候选**：alloc 74–93%、heap 8–37%、target 0；对正常 calloc 仍不可区分。
4. **栈攻击在 clean 下可识别**：`bin` 为 0.0–18.1%；
   阈值从 0.3% 提高到 1% 后 idle 仍全对、栈召回不变。
5. **正常 mmap 池仍是 strict FP**：`busy_mmap` 3/3 被判为 `heap_target`；
   strict 误报 3/15 = 20%，排除 mmap 池后为 0/12 = 0%。
6. **结论**：clean 环境下可以识别“被测的恶意原语”，但**不能把热点当作通用恶意代码检测器**；
   `heap_target` 仍可能是正常 mmap 池，fastbin 仍可能是正常 calloc，最终需要元数据/CFI。

## 数据与图

- `data/timeseries7_*.csv`
- `figs/clean_hotspot_zh.png` / `.pdf`
  - (a) clean 热点签名；(b) target-based 攻击的 target；
  - (c) 栈攻击代码页；(d) bin 阈值与 idle FP 的权衡。
