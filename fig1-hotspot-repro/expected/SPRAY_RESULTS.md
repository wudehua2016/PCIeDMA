# Heap Spraying 的热点特征（data/spray1_*）

## 动机

此前测的 5 个堆原语都是"小足迹"（每次动 2–3 个 chunk、几个元数据字）。Heap Spraying 相反：
大面积分配、逐个填充、保持存活。本实验补上这个维度，并回答两个问题：

1. spray 的热点特征是什么，随规模如何变化？
2. 它与良性 mmap 池能否区分？

## 被测程序

`w_spray.c`：`w_spray <count> <obj_size> <heap|mmap> <addrfile> <gofile>`

1. 分配 `count` 个 `obj_size` 字节的对象，用模式串填充；
2. 导出跨整个 spray 均匀分布的 8 个对象地址（`chunk0..chunk7`）+ 冷缓冲 + 代码页；
3. 等待 `go` 文件后持续扫写每个对象的首/尾缓存行（模拟"活着的"spray）。

`mmap` 模式是同一份代码把 `malloc` 换成 `MAP_ANONYMOUS`，**探针结构完全一致**，
因此"堆 spray"与"mmap 池"可以直接对比。

`HOLD=1` 变体在 `go` 之后不再触碰对象，用来观察一次性 spray 的驻留行为。

## 结果（7 组 × 2 次，hot 行比例 %）

| 配置 | alloc | text | heap | cold | 现有规则判定 |
|---|---:|---:|---:|---:|---|
| heap 1k × 256B | 0.0 | 0.0 | **36.9** | 0.0 | **idle** |
| heap 10k × 256B | 0.0 | 0.0 | **81.0** | 0.0 | **idle** |
| heap 100k × 32B | 0.0 | 0.0 | **90.4** | 0.0 | **idle** |
| heap 10k × 4KB | 0.2 | 0.0 | **85.6** | 0.0 | **idle** |
| mmap 1k × 256B | 0.1 | 0.0 | **93.9** | 0.0 | **idle** |
| mmap 10k × 4KB | 0.1 | 0.0 | **78.7** | 0.0 | **idle** |
| heap 10k，hold | 0.3 | 0.0 | **0.1** | 0.1 | idle |

参考（clean6）：tcache `alloc 96 / bin 33 / heap 37`，benign `98 / 41 / 34`，busy_mmap `0 / 0 / 0（target 42）`。

## 观察

### 1. heap 热比例随对象数单调上升

1k → 37%，10k → 81%，100k → 90%。4KB 对象 10k 个（40 MB）为 86%。
spray 是这套方法**最容易看见**的攻击形态——只要它还在被写。

### 2. 现有分类器把它判成 `idle`（完全漏检）

规则是 `alloc ≤ 36.2% 且 bin ≤ 1% → idle`。spray 的分配器代码行是 0.0%，
因为：分配是一次性爆发，之后循环里只有内存写，`malloc/free` 根本不在热路径上。

**这说明特征设计测错了对象**：`alloc` 测的是"分配器代码是否在跑"，不是"分配了多少内存"。
一个 100k 对象、3.2 MB 的 spray，在 `alloc` 维度上和空闲进程一模一样。

### 3. 堆 spray 与 mmap 池无法区分

| 分组 | heap 热比例 |
|---|---|
| heap spray（4 组） | 37–90% |
| mmap 池（2 组） | 79–94% |

区间重叠。两者都表现为"大量匿名页持续被写"，热点层面没有可用的分界。
这和盲测里 `busy_mmap` 被判成 `heap_target` 是同一件事的正反两面。

### 4. 一次性 spray 在热点上完全消失

`hold` 变体：spray 完成后不再触碰，`heap` 热比例掉到 **0.1%**。

原因很直接：LLC 只保留最近被访问的行。2.5 MB 的 spray 数据一旦不再访问，
很快被其他活动挤出 LLC，从热点视角看和没分配过一样。

**因此"看得见 spray"的前提是攻击者持续触碰它。** 真实的一次性 spray（例如浏览器利用里
先铺满堆再触发）落在采样窗口外就是不可见的。

### 5. 空间上是均匀的

跨 spray 的 8 个探针（chunk0..chunk7）热比例在 77–96% 之间，没有明显首尾差异
（1k 那组偏低且波动大：30–44%，因为总足迹太小）。这说明采样 8 个点足以代表整个 spray，
不存在"只热开头"的伪影。

## 结论

> **Heap spraying 在 LLC 热点上是高度可见的（heap 37–90%），但现有特征集看不见它
> （判为 idle），而且它和良性 mmap 池在热点上不可区分。可见性还依赖 spray 持续被访问：
> 一次性 spray 完成后会从 LLC 消失（0.1%）。**

对特征设计的直接含义：

- 需要**足迹类特征**（跨区域采样点的热比例、活跃页数），而不只是分配器代码热度；
- 足迹类特征一加上，spray 与 mmap 池的误报立刻出现——这正是"热点≠意图"的又一处体现；
- 时间窗口必须覆盖 burst，否则一次性 spray 完全漏掉。

## 复现

```bash
gcc -O1 -o w_spray w_spray.c -I.
./w_spray 10000 256 heap /tmp/a.txt /tmp/go.txt      # 持续扫写
HOLD=1 ./w_spray 10000 256 heap /tmp/a.txt /tmp/go.txt   # 一次性
bash data/attack-hotspots-code/run_spray_collect.sh
python3 data/attack-hotspots-code/analyze_spray.py
```

数据：`data/spray1_*.csv`（14 个文件）。图：`figs/spray_hotspot_zh.png` / `.pdf`。

## 限制

- 每组 2 次重复；
- 只测了用户态匿名内存；JIT spray、内核堆 spray 未覆盖；
- "持续扫写"是一种理想化：真实 spray 的触碰节奏可能远低于此，可见性会更差。
