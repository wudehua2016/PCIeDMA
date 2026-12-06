# Clean 环境热点测试（无 nginx/redis/mysql）

## 环境

- 数据集：**re-collected 2026-12-06 (clean6 protocol, 3 reps)**（`/home/riscv/PCIeDMA/clean6-repro-20261206/run_20261206/data`）。
- nginx、redis-server、mysql 系统服务：**inactive**；
- 无 mysqld/nginx/redis-server/ffmpeg/busy/python_alloc/attack/collector 进程；
- 自定义端口 18082/16379/13306 未监听；
- 攻击进程固定在 0 号核；每个 primitive 3 次重复；
- 采样：0.5 s 窗口，2.25–4.5 s；`delta >= 5`；
- 分类规则：`target>8% → heap_target`；`alloc≤36.2%` 时按 `bin` 区分 idle/stack；否则 calloc_path/malloc。

## 每个用例的特征

| 用例 | n | alloc | bin | heap | target | 标签（bin=1%） |
|---|---:|---:|---:|---:|---:|---|
| tcache | 3 | 95% | 20% | 31% | 31% | heap_target |
| unlink | 3 | 55% | 33% | 48% | 61% | heap_target |
| spirit | 3 | 62% | 31% | 35% | 39% | heap_target |
| largebin | 3 | 46% | 30% | 28% | 71% | heap_target |
| fastbin | 3 | 75% | 0% | 31% | 0% | calloc_path |
| stack-01 | 3 | 0% | 50% | 0% | 0% | stack |
| stack-02 | 3 | 0% | 64% | 0% | 0% | stack |
| overflowme | 3 | 0% | 48% | 0% | 0% | stack |
| idle | 3 | 0% | 0% | 0% | 0% | idle |
| benign | 3 | 98% | 49% | 57% | 0% | malloc |
| benign-calloc | 3 | 71% | 0% | 32% | 0% | calloc_path |
| busy | 3 | 0% | 19% | 0% | 0% | stack |
| mmap-pool | 3 | 0% | 0% | 0% | 55% | heap_target |

## 攻击识别

| 真实 \ 预测 | heap_target | calloc_path | stack | idle | malloc |
|---|---:|---:|---:|---:|---:|
| heap_target | 12 | 0 | 0 | 0 | 0 |
| calloc_path | 0 | 3 | 0 | 0 | 0 |
| stack | 0 | 0 | 9 | 0 | 0 |

| 指标 | 结果 |
|---|---:|
| target-based 堆攻击召回 | 12/12 = 100% |
| fastbin 候选召回 | 3/3 = 100% |
| stack 召回 | 9/9 = 100% |
| strict alert（stack/heap_target）攻击召回 | 21/24 = 88% |

## 正常/对照负载（FPR）

| 用例 | 预测分布 |
|---|---|
| idle | idle:3 |
| benign | malloc:3 |
| benign-calloc | calloc_path:3 |
| busy | stack:2, idle:1 |
| mmap-pool | heap_target:3 |

- strict alert 误报：**5/15 = 33%**；
- candidate（calloc_path）误报：**3/15 = 20%**；
- 如果排除 `busy_mmap`（正常 mmap 池），strict 误报为 **2/12 = 17%**；
- `busy` 忙循环有 2/3 次被判为 stack：无分配活动、但代码页持续驻留，说明栈启发式对 CPU 密集负载也会误报；
- `idle` 的 bin 为 0.0–0.0%；1% 阈值下 idle 3/3 判对、栈召回仍 9/9。

## bin 阈值权衡

| bin 阈值 | stack 召回 | idle FP | 正常/对照 strict FP |
|---:|---:|---:|---:|
| 0.3% | 9/9 | 0/3 | 5/12 |
| 0.5% | 9/9 | 0/3 | 5/12 |
| 1.0% | 9/9 | 0/3 | 5/12 |
| 2.0% | 9/9 | 0/3 | 5/12 |
| 3.0% | 9/9 | 0/3 | 5/12 |
| 5.0% | 9/9 | 0/3 | 5/12 |

## 结论

1. **在 clean 环境下，5 个堆原语和 3 个栈原语都能被识别到正确的粗类**：
   target-based 4/4、fastbin 3/3（calloc_path 候选）、stack 9/9。
2. **target-based 堆攻击最稳**：tcache/unlink/spirit/largebin 12/12 为 `heap_target`；
   target 均值分别为 31/61/39/71%。
3. **fastbin 仍是候选**：alloc 69–82%、heap 25–34%、target 0；对正常 calloc 仍不可区分。
4. **栈攻击在 clean 下可识别**：`bin` 为 16.1–99.5%；
   阈值从 0.3% 提高到 1% 后 idle 仍全对、栈召回不变。
5. **正常 mmap 池仍是 strict FP**：`busy_mmap` 3/3 被判为 `heap_target`；
   strict 误报 5/15 = 33%，排除 mmap 池后为 2/12 = 17%。
6. **结论**：clean 环境下可以识别“被测的恶意原语”，但**不能把热点当作通用恶意代码检测器**；
   `heap_target` 仍可能是正常 mmap 池，fastbin 仍可能是正常 calloc，最终需要元数据/CFI。

## 数据与图

- `data/timeseries6_repro_*.csv`
- `figs/clean_hotspot_zh.png` / `.pdf`
  - (a) clean 热点签名；(b) target-based 攻击的 target；
  - (c) 栈攻击代码页；(d) bin 阈值与 idle FP 的权衡。
