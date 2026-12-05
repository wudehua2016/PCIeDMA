# 热点分类器的 FPR 评估

## 数据集

- 原对照：idle、正常 malloc/free、正常 calloc/free、CPU 循环、mmap 池；
- 真实正常软件：Python/Node 分配与 CPU、OpenSSL AES/RSA、FFmpeg、sort、gzip、Python/Node HTTP 服务；
- 真实软件 + 匿名 target：在最大匿名 `rw-p` 映射上取一条线作为 `target`，测试 mmap 池误报；
- 每个窗口 0.5 s，取 2.25–4.5 s；run 级用窗口多数投票。
- 分类规则（与粗分类树一致）：
```text
target > 0.08 -> heap_target
alloc <= 0.362: bin <= 0.003 -> idle, else stack
alloc > 0.362: bin <= 0.236 -> calloc_path, else malloc
```

## 结果

| 组 | run 数 | strict alert (stack/heap_target) | candidate (calloc_path) | benign (idle/malloc) |
|---|---:|---:|---:|---:|
| 原对照 | 11 | 18% | 27% | 55% |
| 真实正常软件 | 22 | 36% | 18% | 45% |
| 真实软件 + 匿名 target | 8 | 12% | 25% | 62% |
| 服务器 (nginx/redis/mysql) | 9 | 0% | 67% | 33% |

## 每个负载的标签

| 负载 | 标签分布 |
|---|---|
| benign | malloc:3 |
| benign_fb | calloc_path:3 |
| busy | stack:1 |
| busy_mmap | heap_target:1 |
| idle | idle:3 |
| ffmpeg | calloc_path:2 |
| gzip | stack:2 |
| node_alloc | malloc:2 |
| node_cpu | idle:1, stack:1 |
| node_http | malloc:2 |
| openssl_aes | idle:2 |
| openssl_rsa | calloc_path:2 |
| py_alloc | malloc:1, stack:1 |
| py_cpu | stack:2 |
| py_http | malloc:2 |
| sort | stack:2 |
| ffmpeg_anon | calloc_path:2 |
| node_alloc_anon | malloc:2 |
| py_alloc_anon | stack:1, malloc:1 |
| py_http_anon | malloc:2 |
| mysql | calloc_path:3 |
| nginx | calloc_path:3 |
| redis | idle:3 |

## 解释

- **strict alert FPR 很高**：CPU 密集但分配很少的正常软件（Python/Node CPU、OpenSSL、sort/gzip 等）被分成 `stack`。这再次说明 `stack` 类的真实语义是 “code-active”，不是栈溢出。
- **candidate FPR**：calloc/fastbin 路径活跃的正常软件会被标成 `calloc_path`，但这是候选类，不应直接告警。
- **匿名 target**：把正常 mmap 池当成 `target` 时，`heap_target` 会被触发；这类误报必须靠元数据校验排除。
- `malloc` 和 `idle` 是正常标签；真实软件中以 `malloc` 为主。

## 第二级元数据校验的可行性（补充实验）

对 3 个真实正常负载运行 `metadata_check.py`：

| 负载 | 结果 | 说明 |
|---|---|---|
| `gzip` | clean | 单线程，tcache 链表一致 |
| `openssl_rsa` | inconclusive | 并发更新导致 tcache count/list 读竞争；两次确认后仍不一致 |
| `ffmpeg` | suspicious / unreadable | 多线程；tcache 是 per-thread 的，检查器假设 main-thread tcache 在 heap 起点 |

这说明第二级校验不是“万能消误报”：
- 多线程程序需要先定位每个线程的 tcache，或者用 `SIGSTOP`/seqlock 做原子快照；
- 并发读竞争会把正常软件判成 `inconclusive`，而不是 `clean`；
- 之前单线程的 `benign_hold`/`benign_fb` 可以 clean，但不能外推到所有软件。

## 结论

1. 阶段一热点分类**不能直接当攻击检测器**：原对照 strict FPR 18%，真实正常软件 36%，主要由 CPU/IO 密集负载被分成 `stack` 导致；
2. 它适合做**分诊**：`stack`/`heap_target`/`calloc_path` 都是候选，必须加第二级证据；
3. 第二级证据：`stack` 用控制流/栈完整性，`heap_target`/`calloc_path` 用 tcache/fastbin 元数据；
4. 第二级元数据校验在多线程/并发软件上会 `inconclusive` 或不可读，需要 per-thread tcache 和原子快照；
5. 真实部署需要按进程/负载做基线，并用更大语料校准阈值；当前结果说明“热点-only”FPR 不可接受。
6. 服务器组：5 类下 strict 0%、candidate 66.7%（nginx/mysql 被分成 `calloc_path`）、benign 33.3%（redis 被分成 `idle`）；加入 `server` 类（`heap <= 0.10`）后 nginx/mysql 变为 benign，详见 `SERVER_HOTSPOT_RESULTS.md`。

## 数据与图

- `data/timeseries4_<workload>_<rep>.csv`
- `figs/fpr_eval_zh.png` / `.pdf`
