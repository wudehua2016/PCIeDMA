# 三类攻击算法的热点特征（PCIe-DMA）

## 测试对象

| 类别 | 用例 | 来源 |
|---|---|---|
| 栈溢出 | `stack01` | `easy-linux-pwn/bin/x86-64/01-local-overflow`，覆盖结构体变量并 `system("/bin/sh")` |
| 栈溢出 | `stack02` | `easy-linux-pwn/bin/x86-64/02-overwrite-ret`，覆盖返回地址 + `ret` 对齐 |
| 栈溢出 | `overflow1` | `overflowme/level_1/overflowme.s`，覆盖返回地址跳 `hidden_print`（加 hold 循环） |
| 堆 | `tcache` | `CTF-All-In-One/4.14_glibc_tcache/tcache_poisoning`（2.31 适配） |
| 堆 | `fastbin` | `CTF-All-In-One/3.1.6_heap_exploit/fastbin_dup`（2.31 适配，先填 tcache） |
| 堆 | `unlink` | `CTF-All-In-One/3.1.6_heap_exploit/unsafe_unlink`（2.31 适配） |
| 堆 | `spirit` | `CTF-All-In-One/3.1.6_heap_exploit/house_of_spirit`（2.31 适配） |
| 堆 | `largebin` | `CTF-All-In-One/3.1.6_heap_exploit/large_bin_attack`（2.31 适配） |
| 对照 | `idle` / `benign` / `benign_fb` | 之前的无攻击、malloc/free、正常 calloc/free |

## 方法

- 每轮用冷代码/冷数据行 RTT 中位数做基线，`delta >= 5` 记为 hot；
- 攻击前用 96 MB 顺序写清空 LLC，避免启动页的“陈旧热”；
- `alloc` = malloc/free/_int_malloc/_int_free；`bin` = 被攻击二进制代码页；
  `heap` = heap chunk 页；`target` = 堆外目标页；`cold` = 冷基线与冷数据；
- 栈用例：`easy-linux-pwn` 二进制 + LD_PRELOAD shim（COW libc 代码页 + 冷页）；
- 堆用例：2.31 适配版，触发后进入 3 s 的稀疏 touch “use” 阶段。

## 结果（后段均值 / 0.5 s 峰值）

| 用例 | alloc | bin | heap | target | cold |
|---|---:|---:|---:|---:|---:|
| idle | 0.0% / 0.0% | 0.0% / 0.1% | 0.0% / 0.0% | 0.0% / 0.0% | 0.0% |
| benign | 92.3% / 94.2% | 48.6% / 49.5% | 35.6% / 41.3% | 0.0% / 0.0% | 0.0% |
| benign_fb | 73.5% / 74.3% | 0.1% / 0.1% | 37.6% / 41.3% | 0.0% / 0.0% | 0.0% |
| stack01 | 0.0% / 0.1% | 48.9% / 49.5% | 0.0% / 0.0% | 0.0% / 0.0% | 0.0% |
| stack02 | 0.0% / 0.0% | 64.0% / 72.8% | 0.0% / 0.0% | 0.0% / 0.0% | 0.0% |
| overflow1 | 0.0% / 0.0% | 43.2% / 49.7% | 0.1% / 0.2% | 0.0% / 0.0% | 0.0% |
| tcache | 96.6% / 98.1% | 30.7% / 42.8% | 41.1% / 46.3% | 39.7% / 43.1% | 0.0% |
| fastbin | 84.4% / 90.2% | 0.0% / 0.0% | 30.9% / 34.7% | 0.0% / 0.0% | 0.0% |
| unlink | 69.5% / 71.3% | 54.5% / 55.1% | 38.3% / 43.7% | 43.7% / 50.6% | 0.0% |
| spirit | 75.1% / 80.4% | 28.1% / 29.3% | 41.9% / 46.8% | 42.4% / 47.5% | 0.1% |
| largebin | 45.4% / 49.7% | 28.0% / 28.9% | 42.4% / 44.9% | 49.2% / 56.4% | 0.0% |

（每格为“后段均值 / 峰值”；峰值是攻击后 0.5 s 窗口的最大 hot 比例。）

## 结论

1. **栈溢出有“代码页热点”，没有堆热点**：三个栈用例的 `bin` 均值 49–64%、峰值 50–73%，而 `alloc`、`heap`、`target` 都接近 0。
2. **tcache poisoning 特征最完整**：`alloc` 约 97%，`heap` 约 41%，`target` 约 40%；三者同时出现。
3. **fastbin dup 没有堆外目标信号**：`alloc` 约 84%，`heap` 约 31%，`target` 为 0；只能靠 allocator/heap 组合做候选。
4. **unsafe unlink / house of spirit / large bin attack 都会出现目标页热点**：`target` 均值 42–49%、峰值 48–56%，`heap` 也升高到 38–42%；其中 large bin attack 的 allocator 代码热点很短，稳态主要剩 `heap` + `target`。
5. **冷代码/冷数据在所有用例中接近 0**：说明热点不是全局漂移，而是目标页自身的 LLC 驻留。
6. **堆用例的 `bin` 是程序自身文本页，等待循环也会使它变热**，不作为攻击判据；栈用例的 `bin` 在攻击前为 0、攻击后升高，才是栈攻击信号。

## 数据与图

- `data/timeseries3_<case>_<rep>.csv`：原始 RTT
- `figs/attack_hotspots_zh.png` / `.pdf`
  - (a) 后段均值；(b) 0.5 s 峰值；(c) 二进制代码页时间序列；
  - (d) 堆外目标页时间序列。
