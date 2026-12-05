# PCIe-DMA 热点特征分类

## 数据集

- 11 个用例 × 3 次重复，共 33 条 run；
- 每条 run 取攻击后 2.25–4.5 s，0.5 s 窗口、0.25 s 步长，共 264 个窗口；
- 特征：`alloc`、`bin`、`heap`、`target`、`cold`，全部是 0–1 的 hot line 比例；
- 评估：**leave-one-run-out**（同一 run 的窗口不进入训练集），run 级用窗口概率求和投票。

## 标签体系

| 粗类 | 包含 |
|---|---|
| `idle` | 无负载 |
| `malloc` | 正常 malloc/free |
| `calloc_path` | 正常 calloc/free 与 fastbin_dup（热点不可区分） |
| `stack` | stack01 / stack02 / overflowme |
| `heap_target` | tcache / unsafe unlink / house of spirit / large bin |

细类保留 9 类：idle、benign、benign_fb、stack、tcache、fastbin、unlink、spirit、largebin。

## 结果

| 任务 | 决策树 run 准确率 | 规则分类 run 准确率 |
|---|---:|---:|
| 攻击 vs 非攻击 | 87.9% | — |
| 粗分类（5 类） | 90.9% | 57.6% |
| 细分类（9 类） | 66.7% | 24.2% |

窗口级准确率：
- 粗分类 89.8%，细分类 67.8%。

错误分析：
- 粗分类唯一错误：`stack02#3` → `idle`，该 run 的攻击代码热点较弱；
- 细分类主要混淆：`benign_fb` ↔ `fastbin`（3 次）、`tcache` → `fastbin`（1 次）、`unlink` → `spirit`（1 次）、`stack02#3` → `idle`（1 次）。

使用建议：
- 先用粗分类做分诊：`idle` / `malloc` / `calloc_path` / `stack` / `heap_target`；
- 对 `heap_target` 再做细分（tcache / unlink / spirit / largebin）；
- `calloc_path` 只报“fastbin/calloc 路径活跃”的候选，不直接报 double free。

## 规则分类器

```text
if alloc < 0.10 and bin < 0.10 and heap < 0.10: idle
elif alloc < 0.10 and bin > 0.15 and heap < 0.10: stack
elif target > 0.15: heap_target
     if bin > 0.45: unlink
     elif alloc < 0.60: largebin
     elif alloc > 0.88: tcache
     else: spirit
elif alloc > 0.50:
     if bin > 0.20: malloc
     else: calloc_path
```

## 置信度与拒识

树的叶子给出类别分布；run 级置信度 = 最大类别概率 / 总概率。低于阈值可拒识：

| 阈值 | 粗分类覆盖率 | 粗分类准确率 | 细分类覆盖率 | 细分类准确率 |
|---|---:|---:|---:|---:|
| 0.6 | 97% | 91% | 91% | 67% |
| 0.8 | 73% | 96% | 48% | 81% |
| 0.9 | 61% | 100% | 36% | 92% |

## 决策树学到的划分

粗分类树规则：
```text
target <= 0.032: alloc <= 0.346: bin <= 0.002: cold <= 0.001: -> stack
target <= 0.032: alloc <= 0.346: bin <= 0.002: cold >  0.001: -> idle
target <= 0.032: alloc <= 0.346: bin >  0.002: -> stack
target <= 0.032: alloc >  0.346: alloc <= 0.966: -> calloc_path
target <= 0.032: alloc >  0.346: alloc >  0.966: -> malloc
target >  0.032: -> heap_target
```

特征重要性（粗分类，归一化）：

| 特征 | 重要性 |
|---|---:|
| alloc | 0.482 |
| target | 0.477 |
| cold | 0.023 |
| bin | 0.019 |
| heap | 0.000 |

## 结论

1. **粗分类是可行的**：`idle` / `malloc` / `calloc_path` / `stack` / `heap_target` 五类在 LORO 下达到 90.9%（决策树）和 57.6%（规则）。
2. **栈与堆可以稳定区分**：栈的 `alloc≈0`、`bin>0.2`、`heap≈0`、`target≈0`；堆的 `alloc/heap` 明显升高。
3. **堆外目标是强判据**：`target>0.08`（树）/ `0.15`（规则）把 tcache/unlink/spirit/largebin 与 fastbin/calloc 流量分开。
4. **fastbin_dup 与正常 calloc 流量不可分**：两者在五个特征上几乎重合；`calloc_path` 只能作为候选类，不能单独确认双释放。
5. **细分类会混淆 tcache/spirit/fastbin**：tcache 与 spirit 都是 allocator 高、target 中等；`unlink` 可靠 `bin` 区分，`largebin` 可靠低 `alloc` 区分；`benign_fb` 与 `fastbin` 在所有特征上重合。
6. **冷特征没有贡献**：`cold` 在所有窗口接近 0，说明分类不是背景漂移，而是目标页的热点模式。
7. **仅靠热点不能区分所有正常软件行为**：`busy`（CPU 循环）被分成 `stack`，`busy_mmap`（mmap 池）被分成 `heap_target`；必须加控制流/元数据等第二级证据。

## 对未见正常软件行为的泛化

用两个不在训练集里的正常负载测试：

| 负载 | alloc | bin | heap | target | 粗分类 | 真实 |
|---|---:|---:|---:|---:|---|---|
| busy（纯 CPU 循环） | 0.0% | 0.0% | 0.0% | 0.0% | idle | 正常 |
| busy_mmap（mmap 池 + 稀疏 touch） | 0.0% | 0.0% | 0.0% | 24.9% | heap_target | 正常 |

两个都是**误报**：
- `busy` 是“二进制代码热 + 没有分配器活动”，被分成 `stack`；
  但 `stack` 类实际语义只是“code-active”，不是“栈溢出”。
- `busy_mmap` 是“堆外 mmap 页热”，被分成 `heap_target`；
  但 `heap_target` 实际语义只是“out-of-heap activity”，不是“tcache/fastbin 腐蚀”。

因此热点分类器只能做**行为分诊**，不能单独判定攻击。
要区分正常软件行为，必须加第二级证据：

| 候选类 | 第二级证据 |
|---|---|
| `stack` / code-active | 控制流/栈完整性：返回地址、canary、execstack/RWX、`system`/`execve`、SIGSEGV |
| `heap_target` | tcache/fastbin 元数据：指针范围、size、count、重复项（`metadata_check.py`） |
| `calloc_path` | fastbin 元数据：重复 chunk / 环 |
| `malloc` / `idle` | 无需告警 |

融合规则：
```text
c = hotspot_classifier(features)
if c in (idle, malloc): benign
elif c == calloc_path:  attack if fastbin_metadata_anomaly() else benign
elif c == heap_target:  attack if tcache_or_bin_metadata_anomaly() else benign
elif c == stack:        attack if control_flow_violation() else benign
```

## 限制

- 数据集只有 33 条 run / 264 个窗口，LORO 能避免同 run 泄漏，但阈值仍然是小样本上学到的；
- `bin` 是“被攻击二进制/攻击代码页”的一条采样线，依赖具体程序布局；
  真实部署应改成多条代码线 + 进程存活/上下文特征，避免把 `bin` 当成通用攻击签名；
- `heap` 在粗分类中重要性为 0，说明当前 5 类只需要 `target`/`alloc`/`bin`；
  如果要区分具体 heap 技术，需要更多特征（时序形状、元数据、调用序列）；
- 粗分类的 100% 是“置信 run 上”的准确率，覆盖率 97%；低置信 run 被拒识，
  实际使用时应把拒识样本交给元数据校验或人工分诊；
- 本分类器是分诊阶段，不替代 tcache/fastbin 元数据校验。

## 数据与图

- `figs/hotspot_classifier_zh.png` / `.pdf`
  - (a) alloc-target 特征空间；(b) 粗分类混淆矩阵；
  - (c) 细分类混淆矩阵；(d) LORO 准确率。
