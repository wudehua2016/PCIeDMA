#!/usr/bin/env python3.8
"""DMA 连续扫描版 MES 验证：
FPGA 紧循环探测 T（44µs/次），期间 CPU 触发 prime+淹没，
rtt 时间序列自对齐分析转换点（prime 下探 + 淹没后状态）。
条件: MES20 / MES19 / EMPTY × N 轮
"""
import os, time, subprocess, statistics

MES_DIR = '/tmp/mes'
SSH = ['ssh', 'pciefpga']
STREAM_BIN = '/home/uisrc/stream_probe'
GB_PAGE = open(f'{MES_DIR}/gb_page.txt').readline().strip().split(',')
GB_V, GB_P = int(GB_PAGE[0], 16), int(GB_PAGE[1], 16)
T_OFF = 0x21a0180
T_PADDR = GB_P + T_OFF
MES20 = [0x180, 0x260180, 0x4c0180, 0x6a0180, 0x840180, 0x880180, 0xae0180,
         0xc40180, 0xcc0180, 0xe20180, 0x1100180, 0x1360180, 0x13a0180,
         0x15c0180, 0x17a0180, 0x1980180, 0x1be0180, 0x1d40180, 0x1f20180,
         0x2160180]
TEST_ID = [int(time.time() * 1000) * 1000]


def wa(p, d):
    open(p + '.tmp', 'w').write(d)
    os.replace(p + '.tmp', p)


def trigger(mode_name, flood_offs):
    """gb_prime 触发: mode_name ∈ {flushonly, floodonly}"""
    TEST_ID[0] += 1
    wa(f'{MES_DIR}/subset.txt',
       ''.join(f'{GB_V + o:x},{GB_P + o:x}\n' for o in flood_offs))
    wa(f'{MES_DIR}/target.txt', f'{GB_V + T_OFF:x} {TEST_ID[0]}\n')
    wa(f'{MES_DIR}/mode', f'{mode_name}\n')


def run_stream_round(flood_offs):
    """一轮: 清T → 启动流 → 单ssh等待文件出现 → floodonly 触发 → 返回 rtt 序列"""
    trigger('flushonly', [])          # 起点: T 为 miss
    time.sleep(0.02)
    out = f'/tmp/stream_r_{TEST_ID[0]}.csv'
    ssh = subprocess.Popen(SSH + [f'{STREAM_BIN} {T_PADDR:x} 40000 {out}'],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # 单 ssh 连接在板卡侧本地等待文件出现（避免每轮 100-300ms 的连接开销）
    subprocess.run(SSH + [f'for i in $(seq 1 1000); do test -f {out} && break; sleep 0.005; done; test -f {out} && echo READY'],
                   capture_output=True, text=True, timeout=30)
    time.sleep(0.02)                  # 流已跑 ~20ms
    trigger('floodonly', flood_offs)  # flush+prime+淹没（100 遍，~200µs）
    ssh.wait(timeout=40)
    scp = subprocess.run(['scp', '-q', f'pciefpga:{out}', f'{MES_DIR}/stream.csv'],
                         capture_output=True, timeout=30)
    if scp.returncode != 0:
        return None
    vals = []
    for ln in open(f'{MES_DIR}/stream.csv'):
        if ',' in ln:
            vals.append(int(ln.split(',')[1]))
    return vals


def smooth(vals, w=15):
    out = []
    for i in range(len(vals)):
        s = max(0, i - w // 2)
        e = min(len(vals), i + w // 2 + 1)
        out.append(statistics.median(vals[s:e]))
    return out


def analyze(vals):
    """以 '下探窗口' 为指标: 连续 ≤98 的探针段 = prime 后的驻留窗口
    （hit/miss 分界 = 98: 在缓存 ≤98, 不在缓存 >98 —— 用户实测规则）
    返回 (窗口起点, 窗口长度, 窗口内中位 rtt, 基线中位 rtt)"""
    if not vals:
        return None
    base = statistics.median(vals[:500])
    # 标记 ≤98 的探针
    marks = [1 if v <= 98 else 0 for v in vals]
    # 找最长的连续段（允许 2 个断点容错）
    best_start, best_len = 0, 0
    i = 0
    while i < len(marks):
        if marks[i]:
            j = i
            gap = 0
            while j < len(marks) and gap <= 2:
                if marks[j]:
                    gap = 0
                    j += 1
                else:
                    gap += 1
                    j += 1
            ln = j - i - min(gap, 1)
            if ln > best_len:
                best_len = ln
                best_start = i
            i = j
        else:
            i += 1
    if best_len < 5:
        return None
    win = vals[best_start:best_start + best_len]
    return dict(start=best_start, length=best_len,
                dip=statistics.median(win), base=base, total=len(vals))


def main():
    print(f"T = {T_PADDR:#x}  流速率 ~44µs/探  指标=下探窗口长度\n")
    for label, floods in [('EMPTY', []), ('MES19', MES20[:19]), ('MES20', MES20)]:
        rows = []
        for r in range(6):
            vals = run_stream_round(floods)
            a = analyze(vals)
            if a:
                rows.append(a)
                print(f"{label} r{r}: 窗口起点=@{a['start']} 长度={a['length']}探 "
                      f"({a['length'] * 44:.0f}µs) 下探中位={a['dip']:.0f} 基线={a['base']:.0f}",
                      flush=True)
            else:
                print(f"{label} r{r}: 未检测到下探窗口", flush=True)
        if rows:
            lens = [x['length'] for x in rows]
            print(f"== {label} 窗口长度均值: {statistics.mean(lens):.0f} 探 "
                  f"(min {min(lens)}, max {max(lens)})\n", flush=True)


if __name__ == '__main__':
    main()
