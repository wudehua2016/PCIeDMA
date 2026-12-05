复现指南见 [`REPRODUCE.md`](REPRODUCE.md)；一键重跑分析：`./analyze_all.sh`；混合背景 per-primitive 精度：`./run_mixed_precision.sh analyze`。

# 三类攻击算法的热点特征实验

用 PCIe DMA 时间序列采样，比较：

- `easy-linux-pwn` / `overflowme` 的栈溢出；
- `CTF-All-In-One` 的 5 个堆利用算法（2.31 适配）；
- 无攻击 / 正常 malloc-free / 正常 calloc-free 对照。

结果见 `data/ATTACK_HOTSPOT_RESULTS.md` 和 `figs/attack_hotspots_zh.png`。

## 采样协议

1. 负载启动后先完成 heap 布局，导出 chunk/target 虚拟地址；
2. 主机端把地址映射为物理地址，板端开始轮询采样；
3. 板端输出第一行 CSV 头后，主机等待 1.4 s，运行 96 MB 顺序写清空 LLC；
4. 再等待 0.7 s，创建 `go` 文件（堆用例）或写入攻击 payload（栈用例）；
5. 负载收到 `go` 后执行攻击，堆用例随后进入 3 s 的稀疏 touch “use” 阶段。

这样攻击起点固定在采样时间 ≈2.1 s，前后窗口可比。

## 关键适配

- **libc 代码页归因**：`privatize.h` 对 2.31 分配器代码页做 COW，避免共享 libc 物理页被其他进程影响。
- **栈用例 shim**：`shim.c` 通过 `LD_PRELOAD` 注入，做 COW + 冷页 + 导出一个 heap chunk。
- **2.31 堆适配**：
  - `fastbin_dup` 先填满 0x20 tcache；
  - `unsafe_unlink` 使用 0x420 大小（绕过 tcache/fastbin）；
  - `house_of_spirit` 先填满 0x30 tcache；
  - `large_bin_attack` 使用 2.30+ 的新路径。
- **hold/use 阶段**：一次性攻击（unlink/spirit/largebin）在触发后稀疏 touch 目标页 3 s，模拟 exploit 使用被破坏的指针；tcache/fastbin 用可重复循环。
- **overflowme hold**：`overflowme_hold.s` 在原 `level_1/overflowme.s` 的 `call echo_print` 后加自循环，并让 `hidden_print` 直接 `ret`；payload 额外放入自循环地址，进程在攻击后保持存活。

## 构建

```bash
LIBC=/home/riscv/how2heap/glibc-all-in-one/libs/2.31-0ubuntu9.18_amd64
for n in tcache fastbin; do
  gcc -g -O0 -o a_$n w_$n.c -ldl
  patchelf --set-interpreter $LIBC/ld-linux-x86-64.so.2 --set-rpath $LIBC a_$n
done
for n in unlink spirit largebin; do
  gcc -g -O0 -o a_$n a_$n.c -ldl
  patchelf --set-interpreter $LIBC/ld-linux-x86-64.so.2 --set-rpath $LIBC a_$n
done
for n in idle benign benign_fb; do
  gcc -g -O0 -o w_$n w_$n.c -ldl
  patchelf --set-interpreter $LIBC/ld-linux-x86-64.so.2 --set-rpath $LIBC w_$n
done

gcc -shared -fPIC -O2 -o libshim.so shim.c -ldl
gcc -O2 -o flush_prog flush_prog.c
as -g -o overflowme_hold.o overflowme_hold.s
gcc -no-pie -o overflowme_hold overflowme_hold.o
```

## 运行

```bash
# 栈用例（easy-linux-pwn）
python3 collect_stack.py \
  stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:3 \
  stack02:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/02-overwrite-ret:easy02:3 \
  overflow1:/tmp/opencode/overflowme_hold:overflow1:3

# 堆用例 + 对照
SERIES_PREFIX=timeseries3 SERIES_DUR=8 python3 collect2.py \
  idle:w_idle:3 benign:w_benign:3 benign_fb:w_benign_fb:3 \
  tcache:a_tcache:3 fastbin:a_fastbin:3 unlink:a_unlink:3 \
  spirit:a_spirit:3 largebin:a_largebin:3

python3 analyze_staged.py
```

## 结果摘要

| 用例 | alloc | bin | heap | target |
|---|---:|---:|---:|---:|
| 栈 01 | 0 | 49 | 0 | 0 |
| 栈 02 | 0 | 64 | 0 | 0 |
| overflowme | 0 | 43 | 0 | 0 |
| tcache | 97 | 31 | 41 | 40 |
| fastbin | 84 | 0 | 31 | 0 |
| unlink | 70 | 55 | 38 | 44 |
| house of spirit | 75 | 28 | 42 | 42 |
| large bin | 45 | 28 | 42 | 49 |
| benign | 92 | 49 | 36 | 0 |
| idle | 0 | 0 | 0 | 0 |

（后段均值，单位 %；冷基线在所有用例中约为 0。）

## 结论

- 栈溢出：只有二进制/攻击代码页热，allocator、heap、target 都不热。
- tcache：allocator + heap + 堆外 target 三者同时出现。
- fastbin：allocator + heap，target 为 0；与正常 calloc 流量仍不可区分。
- unsafe unlink / house of spirit / large bin：heap + 堆外 target 明显，allocator 代码热度取决于触发方式。
- 热点不是全局漂移：冷基线在所有用例中接近 0。

## 热点分类器

`classify_hotspots.py` 用 0.5 s 窗口的 5 个特征（alloc、bin、heap、target、cold）
做 run 级分类，评估方式为 leave-one-run-out（同一 run 的窗口不进训练集）。

### 粗分类（5 类）

学到的决策树：

```text
if target > 0.080:              heap_target
elif alloc <= 0.362:
    if bin <= 0.003:            idle
    else:                       stack
else:
    if bin <= 0.236:            calloc_path
    else:                       malloc
```

- LORO run 准确率：97.0%（决策树）/ 97.0%（规则）；
- 置信度 ≥0.6 时覆盖率 97%，置信 run 准确率 100%（把信号弱的 `stack02#3` 拒识）；
- 特征重要性：target 0.41、bin 0.34、alloc 0.25、heap 0、cold 0。

### 细分类（9 类）

- LORO run 准确率 81.8%；
- 主要混淆：`benign_fb` ↔ `fastbin`（本质不可分）、`tcache` → `fastbin`（1 次）、
  `unlink` → `spirit`（1 次）、`stack02#3` → `idle`（1 次）。
- 置信度 ≥0.8 时覆盖率 79%，置信 run 准确率 92.3%。

```bash
python3 classify_hotspots.py
```

输出：`data/HOTSPOT_CLASSIFIER_RESULTS.md`、`data/hotspot_classifier_predictions.csv`、
`figs/hotspot_classifier_zh.png`。

## FPR 评估

`collect_benign.py` 采样一批正常软件，`fpr_eval.py` 用粗分类树计算 FPR：

- 原对照：idle、malloc/free、calloc/free、CPU 循环、mmap 池；
- 真实软件：Python/Node 分配与 CPU、OpenSSL AES/RSA、FFmpeg、sort、gzip、Python/Node HTTP 服务；
- 可选 `--anon`：把最大匿名 rw 映射的一条线当作 target，测试 mmap 池误报。

```bash
REPS=2 python3 collect_benign.py py_alloc py_cpu node_alloc node_cpu \
  openssl_aes openssl_rsa ffmpeg sort gzip py_http node_http
REPS=2 python3 collect_benign.py --anon py_alloc node_alloc ffmpeg py_http
python3 fpr_eval.py
```

结果：

| 组 | run 数 | strict alert (stack/heap_target) | candidate (calloc_path) | benign (idle/malloc) |
|---|---:|---:|---:|---:|
| 原对照 | 11 | 18% | 27% | 55% |
| 真实正常软件 | 22 | 36% | 18% | 45% |
| 真实软件 + 匿名 target | 8 | 12% | 25% | 62% |

主要误报来源：

- CPU/IO 密集、分配少的正常软件被分成 `stack`（`gzip`、`sort`、`py_cpu`、`node_cpu` 等）；
- calloc/fastbin 路径活跃的正常软件被分成 `calloc_path`（`ffmpeg`、`openssl_rsa`）；
- mmap 池被分成 `heap_target`（`busy_mmap`）。

第二级元数据校验：

- `gzip` clean；
- `openssl_rsa` inconclusive（并发 tcache 读竞争）；
- `ffmpeg` unreadable/suspicious（多线程 per-thread tcache）。

因此当前的正确结论是：**热点分类只能做分诊，不能直接当攻击检测器；要降低 FPR，必须加控制流/元数据，并解决多线程 tcache 与原子快照问题。**

## nginx / redis / mysql 服务器负载

安装并手动运行（系统服务先停掉，避免后台噪声）：

```bash
sudo apt-get install -y nginx redis-server redis-tools mysql-server mysql-client
sudo systemctl stop nginx redis-server mysql

# MySQL 独立 datadir
mysqld --initialize-insecure --datadir=/tmp/opencode/mysql-data --basedir=/usr
mysqld --no-defaults --datadir=/tmp/opencode/mysql-data --port=13306 \
  --socket=/tmp/opencode/mysql.sock --pid-file=/tmp/opencode/mysql.pid \
  --log-error=/tmp/opencode/mysql.log --skip-log-bin --mysqlx=0 \
  --bind-address=127.0.0.1 --innodb-buffer-pool-size=128M --skip-name-resolve
mysql -S /tmp/opencode/mysql.sock -uroot -e \
  "CREATE USER IF NOT EXISTS 'bench'@'127.0.0.1' IDENTIFIED WITH mysql_native_password BY ''; GRANT ALL ON *.* TO 'bench'@'127.0.0.1';"
```

MySQL 的 AppArmor profile 默认不允许 mmap `/tmp/opencode/libshim.so`，需要本地规则：

```text
/tmp/opencode/libshim.so mr,
/tmp/opencode/srv_*.txt rw,
/tmp/opencode/shim_*.txt rw,
/tmp/opencode/mysql.sock rw,
/tmp/opencode/mysql.pid rw,
/tmp/opencode/mysql.log rw,
/tmp/opencode/mysql-data/** rwk,
```

写入 `/etc/apparmor.d/local/usr.sbin.mysqld` 后 `apparmor_parser -r /etc/apparmor.d/usr.sbin.mysqld`。

采样：

```bash
REPS=3 python3 collect_servers.py nginx redis mysql
python3 classify_servers.py
```

### 热点特征

| 服务 | alloc | bin | heap | target | 5 类 | 6 类 |
|---|---:|---:|---:|---:|---|---|
| nginx | 78–92% | 0 | 0 | 0 | calloc_path | server |
| mysql | 79–97% | 0 | 0 | 0 | calloc_path | server |
| redis | 0 | 0 | 0 | 0 | idle | idle |

结论：

- nginx/mysql 是 **allocator-active**（libc malloc 热），但不碰被监控的 heap chunk 或堆外 target；
- 加一条 `heap <= 0.10 -> server` 后，nginx/mysql 不再产生 candidate 误报；
- redis 当前没有可观测热点，是覆盖缺口，需要监控 `zmalloc`/事件循环代码页或 redis arena；
- `server` 是 benign 类；如果攻击也避开被监控 heap chunk，可能被误分为 server，仍需元数据校验。

## 多应用混合背景

背景应用（socket 0 的 1–6 号核）：

- nginx（18082，curl 拉 50 MB）
- redis（16379，redis-benchmark）
- mysql（13306，mysqlslap）
- busy CPU 循环、Python 分配循环、ffmpeg 转码

攻击固定在 0 号核。

```bash
python3 start_bg.py
SERIES_PREFIX=timeseries5 SERIES_DUR=8 python3 collect2.py \
  tcache:a_tcache:2 fastbin:a_fastbin:2 unlink:a_unlink:2 \
  spirit:a_spirit:2 largebin:a_largebin:2 idle:w_idle:2 benign:w_benign:2
SERIES_PREFIX=timeseries5 SERIES_DUR=8 python3 collect_stack.py \
  stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:2 \
  stack02:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/02-overwrite-ret:easy02:2 \
  overflow1:/tmp/opencode/overflowme_hold:overflow1:2
python3 stop_bg.py
python3 analyze_mixed.py
```

结果：

| 用例 | clean 标签 | mixed 标签 | 关键变化 |
|---|---|---|---|
| tcache | heap_target | heap_target | target 40→14% |
| unlink | heap_target | heap_target | target 44→65% |
| spirit | heap_target | heap_target | target 42→30% |
| largebin | heap_target | heap_target | target 49→50% |
| fastbin | calloc_path | calloc_path | alloc 84→71%，heap 31→24% |
| stack01/02/overflow1 | stack | **idle** | bin 49/55/46→0% |
| benign | malloc | calloc_path | bin 49→0% |
| idle | idle | idle | 全 0 |

- target-based 堆攻击：8/8 仍识别为 `heap_target`；
- fastbin：2/2 仍是 `calloc_path` 候选；
- 栈攻击：0/6 识别，8 条代码线全页检查也都 ≈0%，不是采样线选错；
- benign malloc 失去 `bin`，变成 `calloc_path`（false candidate）。

结论：**多应用背景下，out-of-heap target 是最稳的特征；一次性代码页/分配器热点会被 LLC 压力冲掉，栈攻击无法靠热点识别，必须加控制流/栈完整性证据。**
