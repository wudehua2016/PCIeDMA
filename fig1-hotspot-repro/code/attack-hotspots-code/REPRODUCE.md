# 复现指南

## 0. 代码、数据、结果在哪里

| 内容 | 路径 |
|---|---|
| 全部实验/分析代码 | `data/attack-hotspots-code/` |
| 原始 RTT 时间序列 | `data/timeseries3_*.csv`、`timeseries4_*.csv`、`timeseries5_*.csv`、`timeseries5b_*.csv` |
| 结果 markdown | `data/ATTACK_HOTSPOT_RESULTS.md`、`HOTSPOT_CLASSIFIER_RESULTS.md`、`FPR_EVAL_RESULTS.md`、`SERVER_HOTSPOT_RESULTS.md`、`MIXED_BACKGROUND_RESULTS.md` |
| 图 | `figs/attack_hotspots_zh.*`、`hotspot_classifier_zh.*`、`fpr_eval_zh.*`、`server_hotspots_zh.*`、`mixed_background_zh.*` |

## 1. 只复现分析（不需要 FPGA/板子）

已有 CSV 就可以重跑所有表格和图：

```bash
cd /home/riscv/paper/20250916-dma/upload/data/attack-hotspots-code
python3 analyze_staged.py        # clean 攻击热点 + 分类特征
python3 classify_hotspots.py     # 5 类/9 类分类、ROC、置信度
python3 fpr_eval.py              # 正常软件 FPR（含服务器组）
python3 classify_servers.py      # nginx/redis/mysql + server 类
python3 analyze_mixed.py         # 多应用混合背景
python3 analyze_mixed_precision.py  # 混合背景 per-primitive 精度
python3 plot_academic_figs.py        # 学术化图（figs/academic）
```

依赖：`python3`、`numpy`、`matplotlib`、中文字体 `NotoSansCJK-Regular.ttc`。

这些脚本里的 `BASE` 固定为：

```python
BASE = Path('/home/riscv/paper/20250916-dma/upload')
```

如果仓库换位置，改这一行即可。

## 2. 全量采集（需要 FPGA + 板子）

### 2.1 当前硬件状态

```bash
# 主机侧：FPGA 在 02:00.0
lspci -nn -s 02:00.0
# 02:00.0 Ethernet controller [0200]: Xilinx Corporation Device [10ee:7011]

# 板端：设备节点和驱动
ssh uisrc@166.111.238.97 'ls -l /dev/zc_dma_mem_0; lsmod | grep zc_dma'
# crw-rw-rw- 1 root root 241, 0 /dev/zc_dma_mem_0
# zc_dma_mem 20480 0

# 板端探一个已知内核代码页
ssh uisrc@166.111.238.97 'python3 /tmp/probe_frac_thr.py 0x1524b10000 0 0.2 98'
# 2414,2414,1.000000
```

注意：`/dev/zc_dma_mem_0` 在 **板端**（ARM），不在主机；采样器 `probe_series2.py` 是通过 SSH 上传到板端执行的。

### 2.2 环境

- 主机：Ubuntu 20.04 / glibc 2.31；`gcc`、`patchelf`、`sudo`、`python3`、`paramiko`、`numpy`、`matplotlib`；
- FPGA：`02:00.0`（`10ee:7011`），设备 `/dev/zc_dma_mem_0`，驱动 `/home/uisrc/zc_dma_mem.ko`；
- 板子：`uisrc@166.111.238.97`，密码 `root`；
- 2.31 libc/loader：`/home/riscv/how2heap/glibc-all-in-one/libs/2.31-0ubuntu9.18_amd64`；
- 攻击源码/二进制：
  - `easy-linux-pwn`：`/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow`、`02-overwrite-ret`；
  - `overflowme`：`/tmp/opencode/overflowme_hold`（由 `overflowme_hold.s` 构建）。

设备异常恢复：

```bash
sudo sh -c 'echo 1 > /sys/bus/pci/devices/0000:02:00.0/remove'
sudo sh -c 'echo 1 > /sys/bus/pci/rescan'
sudo setpci -s 02:00.0 COMMAND.w=0x0006
# 板端
# rmmod zc_dma_mem; insmod /home/uisrc/zc_dma_mem.ko
```

### 2.3 构建

```bash
cd data/attack-hotspots-code
./build_all.sh
```

`build_all.sh` 会：

- 把代码复制到 `/tmp/opencode`（采集脚本按这个路径找二进制）；
- 构建 `libshim.so`、`flush_prog`、`busy`、`busy_mmap`；
- 用 2.31 loader 构建 `a_tcache`、`a_fastbin`、`a_unlink`、`a_spirit`、`a_largebin`；
- 构建 `w_idle`、`w_benign`、`w_benign_fb`；
- 构建 `overflowme_hold`；
- 生成 HTTP/大文件测试数据（`httpdir/big.bin`、`benign_big.txt`）。

### 2.4 clean 攻击 + 对照（`timeseries3`）

```bash
export SERIES_PREFIX=timeseries3 SERIES_DUR=8

python3 collect2.py \
  idle:w_idle:3 benign:w_benign:3 benign_fb:w_benign_fb:3 \
  tcache:a_tcache:3 fastbin:a_fastbin:3 unlink:a_unlink:3 \
  spirit:a_spirit:3 largebin:a_largebin:3

python3 collect_stack.py \
  stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:3 \
  stack02:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/02-overwrite-ret:easy02:3 \
  overflow1:/tmp/opencode/overflowme_hold:overflow1:3

REPS=1 SERIES_PREFIX=timeseries3 python3 collect_busy.py
```

说明：

- `collect2.py` 走 `go` 文件握手：先映射目标，再 96 MB flush，再触发攻击；
- `collect_stack.py` 用 `LD_PRELOAD=libshim.so` + 1.4 s flush + payload；
- `collect_busy.py` 采 `busy`（CPU 循环）和 `busy_mmap`（mmap 池）。

### 2.5 真实正常软件（`timeseries4`）

```bash
REPS=2 python3 collect_benign.py \
  py_alloc py_cpu node_alloc node_cpu openssl_aes openssl_rsa \
  ffmpeg sort gzip py_http node_http

REPS=2 python3 collect_benign.py --anon py_alloc node_alloc ffmpeg py_http
```

`--anon` 会把最大匿名 rw 映射的一条线当作 `target`，测试 mmap 池误报。

### 2.6 服务器（`timeseries4`）

安装和服务配置：

```bash
sudo apt-get install -y nginx redis-server redis-tools mysql-server mysql-client
sudo systemctl stop nginx redis-server mysql

# MySQL 独立 datadir
mysqld --initialize-insecure --datadir=/tmp/opencode/mysql-data --basedir=/usr
mysqld --no-defaults --datadir=/tmp/opencode/mysql-data --port=13306 \
  --socket=/tmp/opencode/mysql.sock --pid-file=/tmp/opencode/mysql.pid \
  --log-error=/tmp/opencode/mysql.log --skip-log-bin --mysqlx=0 \
  --bind-address=127.0.0.1 --innodb-buffer-pool-size=128M --skip-name-resolve

# 建 bench 用户（只做一次）
mysql -S /tmp/opencode/mysql.sock -uroot -e \
  "CREATE USER IF NOT EXISTS 'bench'@'127.0.0.1' IDENTIFIED WITH mysql_native_password BY ''; GRANT ALL ON *.* TO 'bench'@'127.0.0.1';"
```

MySQL 的 AppArmor 本地规则（`/etc/apparmor.d/local/usr.sbin.mysqld`）：

```text
/tmp/opencode/libshim.so mr,
/tmp/opencode/srv_*.txt rw,
/tmp/opencode/shim_*.txt rw,
/tmp/opencode/mysql.sock rw,
/tmp/opencode/mysql.pid rw,
/tmp/opencode/mysql.log rw,
/tmp/opencode/mysql-data/** rwk,
```

然后：

```bash
sudo apparmor_parser -r /etc/apparmor.d/usr.sbin.mysqld
REPS=3 python3 collect_servers.py nginx redis mysql
```

### 2.7 多应用混合背景（`timeseries5`）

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
```

背景：nginx、redis、mysql、busy、Python 分配循环、ffmpeg，固定在 1–6 号核；攻击在 0 号核。

8 条代码线诊断（`timeseries5b`）：

```bash
BIN_LINES=8 SERIES_PREFIX=timeseries5b SERIES_DUR=8 python3 collect_stack.py \
  stack01:/home/riscv/nanoBench/easy-linux-pwn/bin/x86-64/01-local-overflow:easy01:1
```

### 2.8 混合背景 per-primitive 精度

```bash
# 只重算（用现有 timeseries5 CSV）
./run_mixed_precision.sh analyze

# 重采 + 重算（需要板子/背景服务）
REPS=2 ./run_mixed_precision.sh collect
./run_mixed_precision.sh all       # collect + analyze

# 只看命令，不真正执行
DRY_RUN=1 ./run_mixed_precision.sh collect
```

脚本会：

1. `start_bg.py` 启动 nginx/redis/mysql/busy/python_alloc/ffmpeg；
2. 用 `collect2.py` 采 tcache/fastbin/unlink/spirit/largebin + idle/benign；
3. 用 `collect_stack.py` 采 stack01/stack02/overflow1；
4. 无论成功失败都 `stop_bg.py`（trap）；
5. 调 `analyze_mixed_precision.py` 生成 per-primitive 精度。

输出：

- `data/MIXED_PRECISION_RESULTS.md`
- `data/mixed_precision_summary.json`
- `figs/mixed_precision_zh.png` / `.pdf`

默认 `SERIES_PREFIX=timeseries5`、`REPS=2`；可用环境变量覆盖。

### 2.9 学术化图

```bash
python3 plot_academic_figs.py
```

输出到 `figs/academic/`：

- `fig1_hotspot_signatures.{pdf,png}`：clean 热点签名、target 保留、栈代码页坍缩；
- `fig2_mixed_precision.{pdf,png}`：混合背景 target、混淆矩阵、signature precision/recall；
- `fig3_fpr_servers.{pdf,png}`：正常软件 FPR、服务器特征；
- `fig4_classifier.{pdf,png}`：LORO 准确率、per-class recall。

风格沿用 `figures4papers/scientific-figure-making`：DejaVu Sans、紧凑多面板、无上/右边框、无图例边框、浅点状 y 网格、PDF+PNG。

### 2.10 分析


```bash
python3 analyze_staged.py
python3 classify_hotspots.py
python3 fpr_eval.py
python3 classify_servers.py
python3 analyze_mixed.py
```

## 3. 数据 → 脚本 → 结果对照

| 数据 | 采集脚本 | 分析脚本 | 结果 |
|---|---|---|---|
| `timeseries3_{idle,benign,benign_fb,tcache,fastbin,unlink,spirit,largebin,stack01,stack02,overflow1,busy,busy_mmap}_*` | `collect2.py` / `collect_stack.py` / `collect_busy.py` | `analyze_staged.py`、`classify_hotspots.py` | `ATTACK_HOTSPOT_RESULTS.md`、`HOTSPOT_CLASSIFIER_RESULTS.md` |
| `timeseries4_{py_*,node_*,openssl_*,ffmpeg,sort,gzip,*_http,*_anon}_*` | `collect_benign.py` | `fpr_eval.py` | `FPR_EVAL_RESULTS.md` |
| `timeseries4_{nginx,redis,mysql}_*` | `collect_servers.py` | `classify_servers.py`、`fpr_eval.py` | `SERVER_HOTSPOT_RESULTS.md`、`FPR_EVAL_RESULTS.md` |
| `timeseries5_*` | `start_bg.py` + `collect2.py`/`collect_stack.py` + `stop_bg.py` | `analyze_mixed.py`、`analyze_mixed_precision.py` | `MIXED_BACKGROUND_RESULTS.md`、`MIXED_PRECISION_RESULTS.md` |
| `timeseries5b_stack01_*` | `BIN_LINES=8` + `collect_stack.py` | `analyze_mixed.py`（补充说明） | `MIXED_BACKGROUND_RESULTS.md` |

## 4. 硬编码参数

| 参数 | 值 | 位置 |
|---|---|---|
| 实验根目录 | `/home/riscv/paper/20250916-dma/upload` | 所有采集/分析脚本的 `BASE` |
| 工作目录 | `/tmp/opencode` | 采集脚本、`build_all.sh` |
| 板子 | `166.111.238.97` / `uisrc` / `root` | `collect*.py` |
| 设备 | `/dev/zc_dma_mem_0`、ioctl `0x8004cc03` | `probe_series2.py`、`metadata_check.py` |
| 2.31 loader | `/home/riscv/how2heap/glibc-all-in-one/libs/2.31-0ubuntu9.18_amd64` | `build_all.sh`、`collect*.py` |
| Attack CPU | `taskset -c 0` | 采集脚本 |
| 背景 CPU | `1–6` | `start_bg.py` |
| 采样窗口 | 8 s / 10 s；0.5 s 窗、0.25 s 步长 | `SERIES_DUR`、分析脚本 |
| hot 阈值 | `delta >= 5 cycles` | 分析脚本 |
| flush | 96 MB cached store | `flush_prog`、C 代码 |

## 5. 注意事项

1. **采集需要这套 FPGA/板子**：当前环境是有板子的（主机 `02:00.0` = `10ee:7011`，板端 `166.111.238.97`，板端 `/dev/zc_dma_mem_0`）。如果换到没有这套硬件的机器，只能做第 1 节的分析复现；原始 CSV 是权威数据。
2. **权限**：`/proc/pid/pagemap`、`/dev/zc_dma_mem_0`、`insmod` 需要 root；采集脚本用 `sudo -n`。
3. **设备安全**：不要扫未映射/高物理地址；异常时按 2.1 恢复。
4. **MySQL**：AppArmor 本地规则是系统级改动；不需要时删除并重载 profile。
5. **路径**：采集脚本把结果写到 `BASE/data/`；分析脚本从 `BASE/data/` 读。换目录时统一改 `BASE`。
6. **分类器**：`server`/`stack`/`heap_target` 是行为类，不是攻击判决；最终确认仍需控制流/元数据校验。
7. **数据规模**：每个攻击 2–3 次重复；`fpr_eval` 的正常软件每组 2 次。扩大重复数可提高统计置信度。
