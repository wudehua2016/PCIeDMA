#!/usr/bin/env python3.8
"""年龄图 v4 —— PCIe DMA 单发探测 + 每次试验自带参考线

修正 mes_agecurve.py 的三个缺陷：
  A. 一次试验只探测一次（DMA 读会分配：探测 20 条同 set 行即可把 T 顶掉，
     所以连探 N 次会人为制造命中，系统性高估存活率）
  B. 每次试验内同窗测 hit 参考 C（prime）与 miss 参考 F（flush），
     用最近质心分类，抵消 rtt 命中带的整段漂移（实测 1-3 cycles/分钟）
  C. 插入次数 k 用「flush+access 循环复用池行」构造，不受 20 行池大小限制

一次试验由 gb_prime 的 age 模式原子完成：
  清场 → access T（插入）→ r 次命中 → k 次真插入 → prime C / flush F → 静默
驱动侧随即按 T→C→F 各探一次。

用法：
  mes_agegraph.py --phase alloc
  mes_agegraph.py --phase mes  --trials 20
  mes_agegraph.py --phase age  --trials 30 --kmax 24
  mes_agegraph.py --phase promo --trials 20
"""
import argparse, os, random, socket, statistics, time

MES = '/tmp/mes'
HOST, PORT = '166.111.238.97', 9903
SENT = 0xFFFFFFFF            # r=SENT：只清场不访问（miss 参考点）

POOL = [0x180, 0x260180, 0x4c0180, 0x6a0180, 0x840180, 0x880180, 0xae0180,
        0xc40180, 0xcc0180, 0xe20180, 0x1100180, 0x1360180, 0x13a0180,
        0x15c0180, 0x17a0180, 0x1980180, 0x1be0180, 0x1d40180, 0x1f20180,
        0x2160180]
T = 0x21a0180
C = 0x21a01c0        # 同页、相邻 set（不冲突）→ 本次试验的 hit 参考
F = 0x3ffe0000       # 远处冷行，每次试验都 flush → miss 参考


def load_pool(csv_path, t_off=T, nwant=20):
    """从 CBox 扫描结果里取与 T 同 slice 的偏移（stride 已保证 set_index 相同）。
    旧基址下手挑的 21 行在新基址会散到不同 slice，必须每次都按实测重建。"""
    d = {}
    for ln in open(csv_path):
        if ln.startswith('#') or ln.startswith('offset,'):
            continue
        p = ln.strip().split(',')
        if len(p) >= 2:
            d[int(p[0], 16)] = int(p[1])
    if t_off not in d:
        raise SystemExit('pool 表里没有 T=0x%x，先跑 mes_cboxmap.py' % t_off)
    c = d[t_off]
    same = [o for o in sorted(d) if d[o] == c and o != t_off]
    if len(same) < nwant:
        raise SystemExit('同 slice 只有 %d 个，不够 %d（扩大扫描范围）' % (len(same), nwant))
    return same[:nwant], c


class Dma:
    """常驻连接：省掉每次探测的 python 启动 + TCP 握手（~50 ms）"""

    def __init__(self, host, port):
        self.s = socket.create_connection((host, port), timeout=15)
        self.f = self.s.makefile('rwb', buffering=0)
        self.f.readline()

    def probe(self, pa):
        self.f.write(('PROBE %x\n' % pa).encode())
        ln = self.f.readline().decode(errors='replace')
        if 'rtt=' not in ln:
            return None
        return int(ln.split('rtt=')[1].split()[0])

    def close(self):
        self.s.close()


def wa(path, data):
    with open(path + '.tmp', 'w') as f:
        f.write(data)
    os.replace(path + '.tmp', path)


class Runner:
    def __init__(self, pool=None, delay=0.003, settle=0, wbinvd=0):
        self.pool = pool if pool else POOL
        self.delay = settle
        self.wbinvd = wbinvd
        lines = open('%s/gb_page.txt' % MES).read().strip().splitlines()
        self.gb_v, self.gb_p = (int(x, 16) for x in lines[0].split(','))
        self.dma = Dma(HOST, PORT)
        self.tid = int(time.time() * 1000) * 1000
        self.delay = delay
        wa('%s/subset.txt' % MES,
           ''.join('%x,%x\n' % (self.gb_v + o, self.gb_p + o) for o in self.pool))
        wa('%s/ref.txt' % MES,
           '%x,%x\n%x,%x\n' % (self.gb_v + C, self.gb_p + C,
                               self.gb_v + F, self.gb_p + F))
        wa('%s/repro_delay.txt' % MES, '%d\n' % getattr(self, 'delay', 0))
        wa('%s/use_wbinvd.txt' % MES, '%d\n' % getattr(self, 'wbinvd', 0))
        wa('%s/mode' % MES, 'age\n')
        time.sleep(0.05)

    def trigger(self, k, r):
        self.tid += 1
        wa('%s/target.txt' % MES, '%x %d %d %d\n' % (self.gb_v + T, self.tid, k, r))
        wa('%s/mode' % MES, 'age\n')
        deadline = time.time() + 5.0
        while time.time() < deadline:
            try:
                if ('id=%d' % self.tid) in open('%s/age_result' % MES).read():
                    return True
            except Exception:
                pass
            time.sleep(0.0005)
        return False

    def trial(self, k, r=0):
        """返回 (rtt_T, rtt_C, rtt_F)；rtt_C=hit 参考，rtt_F=miss 参考"""
        if not self.trigger(k, r):
            return None
        time.sleep(self.delay)
        return (self.dma.probe(self.gb_p + T),
                self.dma.probe(self.gb_p + C),
                self.dma.probe(self.gb_p + F))


def is_hit(tri):
    """最近质心：T 更靠近本次试验的 hit 参考还是 miss 参考"""
    if tri is None or None in tri:
        return None
    t, c, f = tri
    return 1 if abs(t - c) <= abs(t - f) else 0


def frac_hit(tris):
    v = [is_hit(x) for x in tris]
    v = [x for x in v if x is not None]
    return (sum(v), len(v))


def median(xs):
    v = sorted(x for x in xs if x is not None)
    return v[len(v) // 2] if v else None


def phase_alloc(R):
    print('=== Phase 0: DMA 读是否会占 LLC（决定能否连探）===')
    for label, k, r in (('T 已插入', 0, 0), ('T 已清场', 0, SENT)):
        R.trigger(k, r)
        time.sleep(R.delay)
        seq = [R.dma.probe(R.gb_p + T) for _ in range(6)]
        print('  %-10s rtt=%s' % (label, seq))
    print('  连探若变快 → DMA 读会分配 → 必须一次试验一次探测')
    print()


def phase_mes(R, trials):
    print('=== Phase 1: 同余性 / MES 自检 ===')
    ks = [0, 8, 12, 16, 18, 19, 20, 21, 24]
    data = {k: [] for k in ks}
    for _ in range(trials):
        for k in ks:
            data[k].append(R.trial(k))
    print('   k   n  存活率   medT medC medF')
    for k in ks:
        h, n = frac_hit(data[k])
        print('  %2d  %2d   %3d%%    %3s  %3s  %3s' % (
            k, n, 100 * h // max(n, 1),
            median([x[0] for x in data[k] if x]),
            median([x[1] for x in data[k] if x]),
            median([x[2] for x in data[k] if x])))
    return data


def phase_age(R, trials, kmax, r=0, tag=''):
    print('=== %s%s  k=0..%d × %d ===' % (
        '插入年龄曲线' if r == 0 else '命中提升曲线 r=%d' % r, tag, kmax, trials))
    data = {k: [] for k in range(kmax + 1)}
    for _ in range(trials):
        for k in range(kmax + 1):
            data[k].append(R.trial(k, r))
    curve = []
    print('   k   n  存活率   medT  medC  medF')
    for k in range(kmax + 1):
        h, n = frac_hit(data[k])
        medT = median([x[0] for x in data[k] if x])
        medC = median([x[1] for x in data[k] if x])
        medF = median([x[2] for x in data[k] if x])
        curve.append((k, n, h, medT, medC, medF))
        print('  %3d  %2d   %3d%%    %4s  %4s  %4s  %s' % (
            k, n, 100 * h // max(n, 1), medT, medC, medF, '#' * (h * 20 // max(n, 1))))
    return data, curve


def phase_occ(R, trials, ks, out):
    """占用饱和扫描：每个 k 扫一遍全部候选，按「同刻配对」判据统计驻留行数与 T 缺失率。
    配对差值 = rtt_X - rtt_C（C 是本次试验刚 prime 的参考行），<2.5 记为驻留。
    探针不分配（已验证），所以全组扫描是非破坏性的。"""
    print('=== 占用扫描  k=%s × %d ===' % (ks, trials))
    rows = []
    for k in ks:
        res_l, tmiss = [], 0
        for _ in range(trials):
            R.trigger(k, 0)
            time.sleep(R.delay)
            allx = [T] + list(R.pool)
            order = list(range(len(allx)))
            random.shuffle(order)
            res, tm = 0, 0
            for i in order:
                x = R.dma.probe(R.gb_p + allx[i])
                c = R.dma.probe(R.gb_p + C)
                hit = (x - c) < 2.5
                if hit:
                    res += 1
                elif i == 0:
                    tm += 1
            res_l.append(res)
            tmiss += tm
        med = statistics.median(res_l)
        rows.append((k, med, tmiss, trials))
        print('  k=%2d  驻留中位=%4.1f/%d  T缺失 %d/%d  %s' % (
            k, med, len(R.pool) + 1, tmiss, trials, res_l), flush=True)
    with open(out, 'w') as f:
        f.write('# k,resident_median,T_missing,N\n')
        for r in rows:
            f.write('%d,%s,%d,%d\n' % r)
    print('写出', out, flush=True)
    return rows


def phase_victim(R, trials, k=20):
    """填满后谁是受害者：一次试验只扫一遍全组（探针不分配，可安全全扫）"""
    print('=== 受害者定位 k=%d × %d ===' % (k, trials))
    names = ['T'] + ['p%d' % i for i in range(len(R.pool))]
    offs = [T] + list(R.pool)
    cnt = {n: 0 for n in names}
    for t in range(trials):
        R.trigger(k, 0)
        time.sleep(R.delay)
        c = min(R.dma.probe(R.gb_p + C) for _ in range(2))
        f = min(R.dma.probe(R.gb_p + F) for _ in range(2))
        thr = (c + f) / 2
        for n, o in zip(names, offs):
            v = min(R.dma.probe(R.gb_p + o) for _ in range(3))
            if v > thr:
                cnt[n] += 1
        print('  trial %2d: 缺失 %s' % (t, [n for n in names if v > thr] or ['<none>']), flush=True)
    print()
    print('  行     被判缺失次数 / %d' % trials)
    for n in names:
        if cnt[n]:
            print('  %-4s   %2d  %s' % (n, cnt[n], '#' * cnt[n]))
    return cnt


def dump(path, data, header):
    with open(path, 'w') as f:
        f.write('# %s\n# columns: k,rttT,rttC,rttF,hit(T 最近质心判定)\n' % header)
        f.write('k,rttT,rttC,rttF,hit\n')
        for k in sorted(data):
            for tri in data[k]:
                if tri is None:
                    f.write('%d,,,,\n' % k)
                else:
                    f.write('%d,%s,%s,%s,%s\n' % (k, tri[0], tri[1], tri[2], is_hit(tri)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--phase', default='alloc',
                    choices=['alloc', 'mes', 'age', 'promo', 'victim', 'sharp', 'occ'])
    ap.add_argument('--trials', type=int, default=20)
    ap.add_argument('--kmax', type=int, default=24)
    ap.add_argument('--out', default='/home/riscv/PCIeDMA/results')
    ap.add_argument('--pool-map', default='/home/riscv/PCIeDMA/results/cbox_400.csv')
    ap.add_argument('--ks', default='0,5,10,12,14,15,16,17,18,20,22,25,28,30,35,40')
    ap.add_argument('--kmin', type=int, default=13)
    ap.add_argument('--wbinvd', type=int, default=0,
                    help='1=每轮先用 /dev/wbinvd 清空 cache（默认 0=只 clflush 我们的行）')
    ap.add_argument('--delay', type=int, default=0,
                    help='插入 T 之后等待的周期数（等 fill 落盘，便于命中生效）')
    a = ap.parse_args()

    pool, sl = load_pool(a.pool_map)
    R = Runner(pool=pool, settle=a.delay, wbinvd=a.wbinvd)
    print('1GB 大页 vbase=0x%x pbase=0x%x  同 slice=%d 池 %d 行' % (
        R.gb_v, R.gb_p, sl, len(pool)))
    print('T=0x%x  C(hit ref)=0x%x  F(miss ref)=0x%x' % (R.gb_p + T, R.gb_p + C, R.gb_p + F))
    print()

    if a.phase == 'alloc':
        phase_alloc(R)
    elif a.phase == 'mes':
        d = phase_mes(R, a.trials)
        dump('%s/agegraph_mes.csv' % a.out, d, 'mes')
    elif a.phase == 'age':
        d, curve = phase_age(R, a.trials, a.kmax)
        dump('%s/agegraph_age.csv' % a.out, d, 'age k=0..%d' % a.kmax)
    elif a.phase == 'sharp':
        os.makedirs(a.out, exist_ok=True)
        # 在同一批次里交错测 r=0..3 × k=13..20，消除批次漂移后再算提升位移
        KS = list(range(a.kmin, a.kmax + 1))
        data = {(r, k): [] for r in range(4) for k in KS}
        for _ in range(a.trials):
            for r in range(4):
                for k in KS:
                    data[(r, k)].append(R.trial(k, r))
        print('     k   ' + ''.join('   r=%d  ' % r for r in range(4)))
        curve = {}
        for k in KS:
            line = '   %3d  ' % k
            for r in range(4):
                h, n = frac_hit(data[(r, k)])
                curve.setdefault(r, []).append((k, h, n))
                line += ' %3d%%  ' % (100 * h // max(n, 1))
            print(line, flush=True)
        print()
        for r in range(4):
            f = [(k, h / n) for k, h, n in curve[r]]
            x = None
            for i in range(1, len(f)):
                if f[i - 1][1] >= 0.5 > f[i][1]:
                    x = f[i - 1][0] + (f[i - 1][1] - 0.5) / (f[i - 1][1] - f[i][1])
            print('  r=%d  50%% 交点 k=%s' % (r, ('%.2f' % x) if x else '未穿过'))
            with open('%s/agegraph_sharp_r%d.csv' % (a.out, r), 'w') as fo:
                fo.write('# sharp scan r=%d\n' % r)
                for k, h, n in curve[r]:
                    fo.write('%d,%d,%d\n' % (k, h, n))
    elif a.phase == 'occ':
        ks = [int(x) for x in a.ks.split(',')]
        phase_occ(R, a.trials, ks, '%s/agegraph_occupancy.csv' % a.out)
    elif a.phase == 'victim':
        cnt = phase_victim(R, a.trials)
        with open('%s/agegraph_victim.csv' % a.out, 'w') as f:
            f.write('# 缺失次数（k=20, %d trials）\nline,missing\n' % a.trials)
            for n, c in cnt.items():
                f.write('%s,%d\n' % (n, c))
    elif a.phase == 'promo':
        for r in (0, 1, 2, 3):
            d, curve = phase_age(R, a.trials, a.kmax, r)
            dump('%s/agegraph_promo_r%d.csv' % (a.out, r), d, 'promo r=%d' % r)
            print()
    R.dma.close()


if __name__ == '__main__':
    main()
