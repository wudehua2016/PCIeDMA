/* gb_prime.c — 1GB 大页版 prime/test 程序（验证用户逆出的驱逐集）
 * 分配 1GB 大页，打印物理基址（期望 0x400000000，与 eviction-sets.csv 偏移配套）
 * 循环同 mes_prime：mode=test（访问 T 一次+淹没 subset，新 test_id 触发）
 * mode=cputest（flush+访问 T + 100遍淹没 subset + flush+reload 测 T ×7 中位数）
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <x86intrin.h>
#include <sched.h>
#include <errno.h>
#include <sys/ioctl.h>
#include <sys/syscall.h>
#include <linux/perf_event.h>

static int g_wb_fd = -1;

static int wbinvd_requested(void) {
    int v = 0;
    FILE *f = fopen("/tmp/mes/use_wbinvd.txt", "r");
    if (f) { if (fscanf(f, "%d", &v) != 1) v = 0; fclose(f); }
    return v;
}

#define NCBOX 14
static long perf_open(struct perf_event_attr *a, pid_t pid, int cpu) {
    return syscall(__NR_perf_event_open, a, pid, cpu, -1, 0);
}


#define GB_SIZE (1UL << 30)
#define CACHE_LINE_SIZE 64

typedef struct { uint64_t vaddr, paddr; } cline_t;

static inline void maccess(void *p) {
    asm volatile("mov (%0), %%eax\n" : : "c"(p) : "eax");
}
static inline void flush_line(void *a) {
    asm volatile("clflush 0(%0)\n" : : "c"(a) : "memory");
    _mm_mfence();   /* 序列化: 防后续 load 重排到 flush 之前（否则 prime 会落空） */
}
static inline void maccess_wait(void *p) {
    /* 访问并强制等待数据到达（fill 完成）——结果参与条件, 硬件必须交付 */
    uint32_t v;
    asm volatile("mov (%1), %0\n" : "=r"(v) : "r"(p));
    asm volatile("" : "+r"(v));
    if (v == 0xFFFFFFFFu) {
        volatile uint32_t sink = v;
        (void)sink;
    }
}
static void prime_n(cline_t *c, int n, int passes) {
    for (int i = 0; i < n; i++) flush_line((void *)c[i].vaddr);
    _mm_mfence();
    for (int t = 0; t < passes; t++)
        for (int i = 0; i < n; i++) maccess((void *)c[i].vaddr);
    _mm_mfence();
}
static inline uint64_t rdtscp64(void) {
    uint32_t lo, hi, aux;
    asm volatile("rdtscp" : "=a"(lo), "=d"(hi), "=c"(aux) :: "memory");
    return ((uint64_t)hi << 32) | lo;
}
static uint64_t v2p(int pmfd, void *v) {
    uint64_t ps = sysconf(_SC_PAGESIZE);
    uint64_t off = ((uint64_t)v / ps) * 8, e = 0;
    pread(pmfd, &e, 8, off);
    if (!(e & (1ULL << 63))) return 0;
    return (e & ((1ULL << 55) - 1)) * ps + ((uint64_t)v & (ps - 1));
}
static int cmp_vaddr(const void *a, const void *b) {
    uint64_t va = ((const cline_t *)a)->vaddr, vb = ((const cline_t *)b)->vaddr;
    return va < vb ? -1 : (va > vb ? 1 : 0);
}
static cline_t *g_sorted = NULL;
static int g_sorted_n = 0;
#define MAX_CAND 20000
static int read_subset(const char *path, cline_t *out) {    FILE *f = fopen(path, "r");
    if (!f) return -1;
    int n = 0;
    unsigned long long v, p;
    while (fscanf(f, "%llx,%llx", &v, &p) == 2) {
        cline_t key = {.vaddr = (uint64_t)v, .paddr = (uint64_t)p};
        cline_t *hit = bsearch(&key, g_sorted, g_sorted_n, sizeof(cline_t), cmp_vaddr);
        if (hit) { out[n++] = *hit; }
        if (n >= MAX_CAND) break;
    }
    fclose(f);
    return n;
}

/* 范围校验版读行（read_subset 依赖 bsearch 表，默认表为空 → 恒返回 0，不能用于新文件） */
static int read_lines_checked(const char *path, cline_t *out, int maxn,
                              uint64_t vb, uint64_t gb, uint64_t r14v, uint64_t r14s) {
    FILE *f = fopen(path, "r");
    if (!f) return 0;
    int n = 0;
    unsigned long long v, p;
    while (fscanf(f, "%llx,%llx", &v, &p) == 2) {
        if ((v >= vb && v < vb + gb) || (r14v && v >= r14v && v < r14v + r14s)) {
            out[n].vaddr = v;
            out[n].paddr = p;
            if (++n >= maxn) break;
        }
    }
    fclose(f);
    return n;
}

int main(int argc, char **argv) {
    g_wb_fd = open("/dev/wbinvd", O_RDWR);
    if (g_wb_fd < 0) fprintf(stderr, "note: /dev/wbinvd not available (%s)\n", strerror(errno));
    int interval_ms = (argc > 1) ? atoi(argv[1]) : 2;
    int pin_cpu = (argc > 2) ? atoi(argv[2]) : 3;
    if (argc > 3) {                       /* argv[3] = 强制内存节点（MPOL_BIND） */
        int node = atoi(argv[3]);
        unsigned long mask = 1UL << node;
        long rr = syscall(__NR_set_mempolicy, 2 /*MPOL_BIND*/, &mask, 8 * sizeof(mask));
        if (rr) fprintf(stderr, "set_mempolicy(node %d) failed: %s\n", node, strerror(errno));
        else    fprintf(stderr, "mempolicy bound to node %d\n", node);
    }
    cpu_set_t cs;
    CPU_ZERO(&cs);
    CPU_SET(pin_cpu, &cs);
    if (sched_setaffinity(0, sizeof(cs), &cs) != 0)
        fprintf(stderr, "warning: sched_setaffinity(cpu %d) failed: %s\n",
                pin_cpu, strerror(errno));

    void *p = mmap(NULL, GB_SIZE, PROT_READ | PROT_WRITE,
                   MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB | (30 << 26), -1, 0);
    if (p == MAP_FAILED) { perror("mmap 1GB"); return 1; }
    memset(p, 0, GB_SIZE);
    int pmfd = open("/proc/self/pagemap", O_RDONLY);
    uint64_t pbase = v2p(pmfd, p);
    uint64_t vbase = (uint64_t)p;
    /* 第二区域: /dev/nb_r14 (512MB, 物理 0x117a8a000 附近) */
    uint64_t r14_vbase = 0, r14_pbase = 0, r14_size = 0;
    int r14fd = open("/dev/nb_r14", O_RDWR);
    if (r14fd >= 0) {
        FILE *sf = fopen("/sys/nb/r14_size", "r");
        char buf[256] = {0};
        if (sf) { fread(buf, 1, sizeof(buf) - 1, sf); fclose(sf); }
        long rsz = 0;
        if (sscanf(buf, "R14 size: %ld MB", &rsz) == 1) r14_size = (uint64_t)rsz * 1024 * 1024;
        char *ppa = strstr(buf, "Physical address (page 0): 0x");
        if (ppa) sscanf(ppa, "Physical address (page 0): 0x%llx",
                        (unsigned long long *)&r14_pbase);
        if (r14_size == 0) r14_size = 512U * 1024 * 1024;
        void *rp = mmap(NULL, r14_size, PROT_READ | PROT_WRITE, MAP_SHARED, r14fd, 0);
        if (rp != MAP_FAILED) { r14_vbase = (uint64_t)rp; }
        close(r14fd);
    }
    fprintf(stderr, "1GB hugepage: vbase=%llx pbase=%llx %s\n",
            (unsigned long long)vbase, (unsigned long long)pbase,
            pbase == 0x400000000ULL ? "(=0x400000000 与驱逐集偏移配套)" : "(注意: 非 0x400000000)");
    fprintf(stderr, "R14 region: vbase=%llx pbase=%llx size=%llu\n",
            (unsigned long long)r14_vbase, (unsigned long long)r14_pbase,
            (unsigned long long)r14_size);

    /* 索引：本页全部 64B 行（16M 行）—— bsearch 需要，只对 20 行子集实用，
       这里只建 pages 文件，subset 校验用范围检查 */
    cline_t dummy;
    g_sorted = &dummy; /* 不使用 */
    g_sorted_n = 0;
    FILE *pf = fopen("/tmp/mes/gb_page.txt.tmp", "w");
    fprintf(pf, "%llx,%llx\n", (unsigned long long)vbase, (unsigned long long)pbase);
    fprintf(pf, "%llx,%llx,%llu\n", (unsigned long long)r14_vbase,
            (unsigned long long)r14_pbase, (unsigned long long)r14_size);
    fclose(pf);
    rename("/tmp/mes/gb_page.txt.tmp", "/tmp/mes/gb_page.txt");

    /* subset 用范围校验版读取（本页任意行都合法） */
    #define RANGE_READ 1
    unsigned long iter = 0;
    static uint64_t last_test_id = ~0ULL;
    while (1) {
        cline_t sub[MAX_CAND];
        int n = 0;
        FILE *sf2 = fopen("/tmp/mes/subset.txt", "r");
        if (sf2) {
            unsigned long long v, pa;
            while (fscanf(sf2, "%llx,%llx", &v, &pa) == 2) {
                if ((v >= vbase && v < vbase + GB_SIZE) || (r14_vbase && v >= r14_vbase && v < r14_vbase + r14_size)) {
                    sub[n].vaddr = v; sub[n].paddr = pa; n++;
                }
                if (n >= MAX_CAND) break;
            }
            fclose(sf2);
        }
        char mode[16] = "flood";
        FILE *mf = fopen("/tmp/mes/mode", "r");
        if (mf) { fgets(mode, sizeof(mode), mf); fclose(mf); }
        int is_cputest = (strncmp(mode, "cputest", 7) == 0);
        int is_scan = (strncmp(mode, "scan", 4) == 0 &&
                       strncmp(mode, "scan40", 6) != 0);
        int is_evict21 = (strncmp(mode, "evict21", 7) == 0);
        int is_flushprobe = (strncmp(mode, "flushprobe", 10) == 0);
        int is_flood1 = (strncmp(mode, "flood1", 6) == 0);
        int is_mes = (strncmp(mode, "mes", 3) == 0);
        int is_touch = (strncmp(mode, "touch", 5) == 0);
        int is_seq = (strncmp(mode, "seq", 3) == 0);
        int is_flushonly = (strncmp(mode, "flushonly", 9) == 0);
        int is_floodonly = (strncmp(mode, "floodonly", 9) == 0);
        int is_age = (strncmp(mode, "age", 3) == 0);
        int is_timeload = (strncmp(mode, "timeload", 8) == 0);
        int is_flushmb = (strncmp(mode, "flushmb", 7) == 0);
        int is_cbox = (strncmp(mode, "cbox", 4) == 0);
        int is_agefill = (strncmp(mode, "agefill", 7) == 0);
        int is_repro3 = (strncmp(mode, "repro3", 6) == 0);
        int is_cpuhit = (strncmp(mode, "cpuhit", 6) == 0);
        int is_scan40 = (strncmp(mode, "scan40", 6) == 0);
        int do_flood = 1;
        if (is_flushonly) {
            /* 只 flush T（清状态，不做任何访问） */
            static uint64_t last_fo2 = ~0ULL;
            uint64_t fid2 = 0, fv2 = 0;
            FILE *tf2 = fopen("/tmp/mes/target.txt", "r");
            if (tf2) { fscanf(tf2, "%llx %llu", (unsigned long long *)&fv2, &fid2); fclose(tf2); }
            if (fid2 != last_fo2) {
                if ((fv2 >= vbase && fv2 < vbase + GB_SIZE) ||
                    (r14_vbase && fv2 >= r14_vbase && fv2 < r14_vbase + r14_size))
                    flush_line((void *)fv2);
                _mm_mfence();
                last_fo2 = fid2;
            }
            do_flood = 0;
        }
        if (is_floodonly) {
            /* flush+prime T → 淹没 subset（遍数从 flood_passes.txt 读, 默认 100）→ 停
               （与 CPU 验证的 scan 淹没协议一致） */
            static uint64_t last_fo = ~0ULL;
            uint64_t fid = 0, fv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&fv, &fid); fclose(tf); }
            if (fid != last_fo) {
                int passes = 100;
                FILE *pf = fopen("/tmp/mes/flood_passes.txt", "r");
                if (pf) { fscanf(pf, "%d", &passes); fclose(pf); }
                if ((fv >= vbase && fv < vbase + GB_SIZE) ||
                    (r14_vbase && fv >= r14_vbase && fv < r14_vbase + r14_size)) {
                    flush_line((void *)fv);
                    _mm_mfence();   /* 关键: 防 load 重排到 flush 之前 */
                    maccess((void *)fv);
                    for (int p = 0; p < passes; p++)
                        for (int i = 0; i < n; i++)
                            maccess((void *)sub[i].vaddr);
                    _mm_mfence();
                    FILE *dd = fopen("/tmp/mes/floodonly_done", "w");
                    if (dd) { fprintf(dd, "%llu\n", (unsigned long long)fid); fclose(dd); }
                }
                last_fo = fid;
            }
            do_flood = 0;
        }
        if (is_seq) {
            /* seq 模式: clflush 池行(干净起始) → 按 seq_list 顺序执行访问(允许重复) → 停。
               用于把判别序列映射到物理行执行, 之后由 DMA 探测驻留 */
            static uint64_t last_sq = ~0ULL;
            uint64_t sid = 0;
            FILE *sf = fopen("/tmp/mes/seq_id.txt", "r");
            if (sf) { fscanf(sf, "%llu", (unsigned long long *)&sid); fclose(sf); }
            if (sid != last_sq) {
                /* 1) clflush 池行 */
                cline_t pool[MAX_CAND];
                int pn = read_subset("/tmp/mes/pool.txt", pool);
                for (int i = 0; i < pn && i < MAX_CAND; i++)
                    flush_line((void *)pool[i].vaddr);
                _mm_mfence();
                /* 2) 按序执行序列访问 */
                cline_t sq[MAX_CAND];
                int qn = read_subset("/tmp/mes/seq_list.txt", sq);
                for (int i = 0; i < qn && i < MAX_CAND; i++)
                    if ((sq[i].vaddr >= vbase && sq[i].vaddr < vbase + GB_SIZE) ||
                        (r14_vbase && sq[i].vaddr >= r14_vbase && sq[i].vaddr < r14_vbase + r14_size))
                        maccess((void *)sq[i].vaddr);
                /* 3) 参考基准: prime 已知驻留行 + flush 已知驱逐行（同窗口分类校准用） */
                cline_t rp[MAX_CAND], rf[MAX_CAND];
                int rpn = read_subset("/tmp/mes/ref_prime.txt", rp);
                int rfn = read_subset("/tmp/mes/ref_flush.txt", rf);
                for (int i = 0; i < rpn && i < MAX_CAND; i++)
                    maccess((void *)rp[i].vaddr);
                for (int i = 0; i < rfn && i < MAX_CAND; i++)
                    flush_line((void *)rf[i].vaddr);
                _mm_mfence();
                FILE *df = fopen("/tmp/mes/seq_done", "w");
                if (df) { fprintf(df, "%llu\n", (unsigned long long)sid); fclose(df); }
                last_sq = sid;
            }
            do_flood = 0;
        }
        if (is_timeload) {
            /* timeload: 不 flush，直接计时一次 load（用于判断 clflush 之后该行到底在不在 LLC：
               ~200 = LLC 命中，~300+ = DRAM） */
            static uint64_t last_tl = ~0ULL;
            uint64_t tid = 0, tv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&tv, (unsigned long long *)&tid); fclose(tf); }
            if (tid != last_tl) {
                if ((tv >= vbase && tv < vbase + GB_SIZE) ||
                    (r14_vbase && tv >= r14_vbase && tv < r14_vbase + r14_size)) {
                    uint64_t t[7];
                    for (int i = 0; i < 7; i++) {
                        _mm_mfence();
                        uint64_t t0 = rdtscp64();
                        maccess_wait((void *)tv);
                        uint64_t t1 = rdtscp64();
                        t[i] = t1 - t0;
                    }
                    for (int i = 0; i < 6; i++)
                        for (int j = i + 1; j < 7; j++)
                            if (t[j] < t[i]) { uint64_t x = t[i]; t[i] = t[j]; t[j] = x; }
                    FILE *rf = fopen("/tmp/mes/cpu_result", "w");
                    if (rf) { fprintf(rf, "cycles=%llu test_id=%llu\n",
                                      (unsigned long long)t[3], (unsigned long long)tid); fclose(rf); }
                }
                last_tl = tid;
            }
            do_flood = 0;
        }
        if (is_flushmb) {
            /* flushmb: 从 T 起连续 clflush N MB —— 确定性把 T 挤出 LLC（判 DMA 是否真看 LLC） */
            static uint64_t last_fm = ~0ULL;
            uint64_t tid = 0, tv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&tv, (unsigned long long *)&tid); fclose(tf); }
            if (tid != last_fm) {
                int mb = 64;
                FILE *pf = fopen("/tmp/mes/flood_passes.txt", "r");
                if (pf) { fscanf(pf, "%d", &mb); fclose(pf); }
                if ((tv >= vbase && tv < vbase + GB_SIZE)) {
                    uint64_t off = tv - vbase;
                    uint64_t lim = (uint64_t)mb * 1024 * 1024;
                    if (off + lim > GB_SIZE) lim = GB_SIZE - off;
                    for (uint64_t o = 0; o < lim; o += 64)
                        _mm_clflush((void *)(vbase + off + o));
                    _mm_mfence();
                    FILE *rf = fopen("/tmp/mes/age_result", "w");
                    if (rf) { fprintf(rf, "done id=%llu k=0 r=0 ts=0\n", (unsigned long long)tid); fclose(rf); }
                }
                last_fm = tid;
            }
            do_flood = 0;
        }
        if (is_cbox) {
            /* cbox: 逐个地址做 clflush+load，用 uncore CBox LLC_LOOKUP 计数取 argmax，
               得到该物理地址所属的 slice。用于在新基址下重建同余地址集。 */
            static uint64_t last_cb = ~0ULL;
            uint64_t sid = 0;
            FILE *sf = fopen("/tmp/mes/cbox_id.txt", "r");
            if (sf) { fscanf(sf, "%llu", (unsigned long long *)&sid); fclose(sf); }
            if (sid != last_cb) {
                int iters = 20000;
                FILE *pf = fopen("/tmp/mes/flood_passes.txt", "r");
                if (pf) { fscanf(pf, "%d", &iters); fclose(pf); }
                int fds[NCBOX];
                int nok = 0;
                for (int i = 0; i < NCBOX; i++) {
                    char path[128];
                    snprintf(path, sizeof(path), "/sys/bus/event_source/devices/uncore_cbox_%d/type", i);
                    FILE *f = fopen(path, "r");
                    if (!f) break;
                    uint32_t type = 0;
                    if (fscanf(f, "%u", &type) != 1) type = 0;
                    fclose(f);
                    struct perf_event_attr attr;
                    memset(&attr, 0, sizeof(attr));
                    attr.type = type;
                    attr.size = sizeof(attr);
                    attr.config = 0x1134;
                    attr.config1 = 0x3e0000;
                    attr.disabled = 1;
                    long fd = perf_open(&attr, -1, 0);
                    if (fd < 0) { fprintf(stderr, "perf cbox %d: %s\n", i, strerror(errno)); break; }
                    fds[i] = (int)fd;
                    nok++;
                }
                FILE *lf = fopen("/tmp/mes/cbox_list.txt", "r");
                FILE *rf = fopen("/tmp/mes/cbox_result.txt.tmp", "w");
                if (lf && rf && nok == NCBOX) {
                    unsigned long long v, pa;
                    while (fscanf(lf, "%llx,%llx", &v, &pa) == 2) {
                        if (!(v >= vbase && v < vbase + GB_SIZE)) continue;
                        for (int i = 0; i < NCBOX; i++) {
                            ioctl(fds[i], PERF_EVENT_IOC_RESET, 0);
                            ioctl(fds[i], PERF_EVENT_IOC_ENABLE, 0);
                        }
                        volatile uint64_t *tp = (volatile uint64_t *)(uintptr_t)v;
                        uint64_t sum = 0;
                        for (int it = 0; it < iters; it++) {
                            _mm_clflush((const void *)tp);
                            _mm_mfence();
                            sum += *tp;
                            _mm_lfence();
                        }
                        volatile uint64_t guard = sum; (void)guard;
                        uint64_t best = 0; int besti = -1; uint64_t tot = 0;
                        for (int i = 0; i < NCBOX; i++) {
                            ioctl(fds[i], PERF_EVENT_IOC_DISABLE, 0);
                            uint64_t cnt = 0;
                            if (read(fds[i], &cnt, sizeof(cnt)) != (ssize_t)sizeof(cnt)) cnt = 0;
                            tot += cnt;
                            if (cnt > best) { best = cnt; besti = i; }
                        }
                        fprintf(rf, "%llx %d %llu %llu\n", pa, besti, best, tot);
                    }
                    fclose(rf);
                    rename("/tmp/mes/cbox_result.txt.tmp", "/tmp/mes/cbox_result.txt");
                } else {
                    fprintf(stderr, "cbox: list/result/nok 打开失败 (nok=%d)\n", nok);
                }
                if (lf) fclose(lf);
                for (int i = 0; i < nok; i++) close(fds[i]);
                last_cb = sid;
            }
            do_flood = 0;
        }
        if (is_repro3) {
            /* repro3: Abel&Reineke Fig.3 的复现协议
               clflush 全部目标行与新鲜行 → 按序访问 B0..B(nt-1)（填满 set）
               → 再访问一次 B_hit（一次命中）→ N 次「flush+访问」新鲜行 → 静默
               repro.txt: "<hitidx> <N>"；repro_id.txt: 触发用 id */
            static uint64_t last_r3 = ~0ULL;
            uint64_t tid = 0;
            FILE *tf = fopen("/tmp/mes/repro_id.txt", "r");
            if (tf) { fscanf(tf, "%llu", (unsigned long long *)&tid); fclose(tf); }
            if (tid != last_r3) {
                cline_t tgt[64], fresh[512];
                int nt = read_lines_checked("/tmp/mes/repro_targets.txt", tgt, 64,
                                            vbase, GB_SIZE, r14_vbase, r14_size);
                int nf = read_lines_checked("/tmp/mes/repro_fresh.txt", fresh, 512,
                                            vbase, GB_SIZE, r14_vbase, r14_size);
                int hitidx = -1, N = 0, hit_after = 0, rev = 0;
                FILE *pf = fopen("/tmp/mes/repro.txt", "r");
                if (pf) {
                    int got = fscanf(pf, "%d %d %d %d", &hitidx, &N, &hit_after, &rev);
                    if (got < 3) hit_after = 0;   /* 缺省：填完再命中 */
                    if (got < 4) rev = 0;
                    fclose(pf);
                }
                if (hit_after <= 0 || hit_after > nt) hit_after = nt;
                if (nt > 0) {
                    if (wbinvd_requested() && g_wb_fd >= 0) {
                        /* 真正清空整个 cache hierarchy；随后直接填充（不再逐个 clflush） */
                        ioctl(g_wb_fd, 0, 0);
                    } else {
                        for (int i = 0; i < nt; i++) flush_line((void *)tgt[i].vaddr);
                        for (int j = 0; j < nf; j++) flush_line((void *)fresh[j].vaddr);
                        _mm_mfence();
                    }
                    /* 填充：rev=1 倒序填满；否则只填到 hit_after 条（命中发生在填充中途） */
                    if (rev) {
                        for (int i = nt - 1; i >= 0; i--) maccess((void *)tgt[i].vaddr);
                    } else {
                        for (int i = 0; i < hit_after; i++) maccess((void *)tgt[i].vaddr);
                    }
                    /* 可选：在额外命中之前等待若干周期，让填充的 fill 真正落盘 */
                    {
                        int dly = 0;
                        FILE *df = fopen("/tmp/mes/repro_delay.txt", "r");
                        if (df) { fscanf(df, "%d", &dly); fclose(df); }
                        if (dly > 0) {
                            uint64_t t0 = rdtscp64();
                            while (rdtscp64() - t0 < (uint64_t)dly) { }
                        }
                    }
                    int hits[16], nh = 0;
                    if (!rev) {
                        FILE *hf = fopen("/tmp/mes/repro_hits.txt", "r");
                        if (hf) {
                            while (nh < 16 && fscanf(hf, "%d", &hits[nh]) == 1) nh++;
                            fclose(hf);
                        }
                        if (nh == 0 && hitidx >= 0) hits[nh++] = hitidx;
                        for (int k = 0; k < nh; k++)
                            if (hits[k] >= 0 && hits[k] < hit_after)
                                maccess((void *)tgt[hits[k]].vaddr);
                        for (int i = hit_after; i < nt; i++)   /* 命中之后补完剩下的 */
                            maccess((void *)tgt[i].vaddr);
                    }
                    for (int j = 0; j < N && j < nf; j++) {
                        flush_line((void *)fresh[j].vaddr);
                        maccess((void *)fresh[j].vaddr);
                    }
                    /* 同试验参考行：C 先 flush 再访问（确保在 LLC），F 只 flush */
                    cline_t ref[4];
                    int rn = read_lines_checked("/tmp/mes/ref.txt", ref, 2,
                                                vbase, GB_SIZE, r14_vbase, r14_size);
                    if (rn >= 1) {
                        flush_line((void *)ref[0].vaddr);
                        _mm_mfence();
                        maccess((void *)ref[0].vaddr);
                    }
                    if (rn >= 2) flush_line((void *)ref[1].vaddr);
                    _mm_mfence();
                    FILE *rf = fopen("/tmp/mes/repro_done.txt", "w");
                    if (rf) {
                        fprintf(rf, "id=%llu rev=%d nt=%d nf=%d N=%d hit=%d ha=%d nh=%d h=%d,%d,%d\n",
                                (unsigned long long)tid, rev, nt, nf, N, hitidx, hit_after, nh,
                                nh > 0 ? hits[0] : -1, nh > 1 ? hits[1] : -1,
                                nh > 2 ? hits[2] : -1);
                        fclose(rf);
                    }
                }
                last_r3 = tid;
            }
            do_flood = 0;
        }
        if (is_agefill) {
            /* agefill: 先填 kfill 行把 set 填满，再把 T 插进去（插入年龄 M 在这里才起作用），
               可选对 T 做 rhits 次命中（满态语境下的提升），然后 kafter 次插入施加压力。
               参数文件 /tmp/mes/agefill.txt: "<kfill> <kafter> <rhits>"；id 走 target.txt */
            static uint64_t last_af = ~0ULL;
            uint64_t tid = 0, tv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&tv, (unsigned long long *)&tid); fclose(tf); }
            if (tid != last_af) {
                int kfill = 0, kafter = 0, rhits = 0;
                FILE *pf = fopen("/tmp/mes/agefill.txt", "r");
                if (pf) { fscanf(pf, "%d %d %d", &kfill, &kafter, &rhits); fclose(pf); }
                if ((tv >= vbase && tv < vbase + GB_SIZE) && n > 0) {
                    for (int i = 0; i < n; i++) flush_line((void *)sub[i].vaddr);
                    flush_line((void *)tv);
                    _mm_mfence();
                    for (int j = 0; j < kfill; j++) {          /* 填满 */
                        void *a = (void *)sub[j % n].vaddr;
                        flush_line(a); maccess(a);
                    }
                    maccess((void *)tv);                        /* 满态插入 T */
                    for (int j = 0; j < rhits; j++) maccess((void *)tv);
                    for (int j = 0; j < kafter; j++) {          /* 施加压力 */
                        void *a = (void *)sub[(kfill + j) % n].vaddr;
                        flush_line(a); maccess(a);
                    }
                    _mm_mfence();
                    FILE *rf = fopen("/tmp/mes/age_result", "w");
                    if (rf) {
                        fprintf(rf, "done id=%llu k=%d r=%d ts=0\n", (unsigned long long)tid, kfill, kafter);
                        fclose(rf);
                    }
                }
                last_af = tid;
            }
            do_flood = 0;
        }
        if (is_age) {            /* age: 一次原子完成「清场 → 插入 T → r 次命中提升 → k 次真正插入」
               target.txt: <T_va_hex> <id> <k> <r>
               插入用 flush+access 循环复用池行，因此 k 不受池大小限制。
               结果写 /tmp/mes/age_result（id 匹配表示本次已完成，可以探测了） */
            static uint64_t last_age = ~0ULL;
            uint64_t tid = 0, tv = 0, k = 0, r = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu %llu %llu",
                             (unsigned long long *)&tv, (unsigned long long *)&tid,
                             (unsigned long long *)&k, (unsigned long long *)&r);
                      fclose(tf); }
            if (tid != last_age) {
                if ((tv >= vbase && tv < vbase + GB_SIZE) ||
                    (r14_vbase && tv >= r14_vbase && tv < r14_vbase + r14_size)) {
                    /* 1. 清场：池行 + T 全部 flush，确保后面每次 access 都是真 miss
                       （r == SENTINEL 时只清场，不做任何访问 → miss 参考点） */
                    for (int i = 0; i < n; i++)
                        flush_line((void *)sub[i].vaddr);
                    flush_line((void *)tv);
                    _mm_mfence();

                    if (r != 0xFFFFFFFFULL) {
                        /* 2. 插入 T（真 miss，硬件按插入年龄 M 放入） */
                        maccess((void *)tv);

                        /* 3. 命中提升：对 T 再读 r 次（r=0 表示不提升） */
                        for (uint64_t j = 0; j < r; j++)
                            maccess((void *)tv);

                        /* 4. k 次真正插入：每次都是 flush+access，所以是插入而非命中 */
                        for (uint64_t j = 0; j < k && n > 0; j++) {
                            void *a = (void *)sub[j % (uint64_t)n].vaddr;
                            flush_line(a);
                            maccess(a);
                        }

                        /* 5. 同试验参考基准（漂移抑制）：
                              ref[0] = C：prime（本次试验的 hit 参考）
                              ref[1] = F：flush（本次试验的 miss 参考）
                           驱动侧紧接着按 T→C→F 顺序各探一次 */
                        cline_t ref[4];
                        int rn = read_lines_checked("/tmp/mes/ref.txt", ref, 2,
                                                    vbase, GB_SIZE, r14_vbase, r14_size);
                        if (rn >= 1) {
                            /* C 必须 flush 后再访问：否则 L1/L2 命中，LLC 里可能早就没有 */
                            flush_line((void *)ref[0].vaddr);
                            _mm_mfence();
                            maccess((void *)ref[0].vaddr);
                        }
                        if (rn >= 2) flush_line((void *)ref[1].vaddr);
                        _mm_mfence();
                    }

                    FILE *rf = fopen("/tmp/mes/age_result", "w");
                    if (rf) {
                        fprintf(rf, "done id=%llu k=%llu r=%llu ts=%llu\n",
                                (unsigned long long)tid, (unsigned long long)k,
                                (unsigned long long)r,
                                (unsigned long long)rdtscp64());
                        fclose(rf);
                    }
                }
                last_age = tid;
            }
            do_flood = 0;
        }
        if (is_touch) {
            /* touch: 对 touch_list.txt 里的每一行做 flush+access（真插入），
               用于"阳性对照"——CPU 侧访问同 set 行应当驱逐原有行 */
            static uint64_t last_touch = ~0ULL;
            uint64_t tid = 0;
            FILE *tf = fopen("/tmp/mes/touch_id.txt", "r");
            if (tf) { fscanf(tf, "%llu", (unsigned long long *)&tid); fclose(tf); }
            if (tid != last_touch) {
                cline_t tl[64];
                int tn = read_lines_checked("/tmp/mes/touch_list.txt", tl, 64,
                                            vbase, GB_SIZE, r14_vbase, r14_size);
                for (int i = 0; i < tn; i++) {
                    flush_line((void *)tl[i].vaddr);
                    maccess((void *)tl[i].vaddr);
                }
                _mm_mfence();
                FILE *rf = fopen("/tmp/mes/touch_done.txt", "w");
                if (rf) { fprintf(rf, "id=%llu n=%d\n",
                                  (unsigned long long)tid, tn); fclose(rf); }
                last_touch = tid;
            }
            do_flood = 0;
        }
        if (is_mes) {
            /* mes: flush T → prime T → flush subset → 单遍插入 → prime C / flush F → 停
               不做事后 CPU 计时（那会重新填充 T），供 MES/PRP 使用 */
            static uint64_t last_mes = ~0ULL;
            uint64_t tid = 0, tv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&tv,
                             (unsigned long long *)&tid); fclose(tf); }
            if (tid != last_mes) {
                if ((tv >= vbase && tv < vbase + GB_SIZE) ||
                    (r14_vbase && tv >= r14_vbase && tv < r14_vbase + r14_size)) {
                    if (wbinvd_requested() && g_wb_fd >= 0) {
                        ioctl(g_wb_fd, 0, 0);          /* 真正清空，再 prime T */
                        maccess((void *)tv);
                    } else {
                        flush_line((void *)tv);
                        maccess((void *)tv);
                        for (int i = 0; i < n; i++)
                            flush_line((void *)sub[i].vaddr);
                        _mm_mfence();
                    }
                    for (int i = 0; i < n; i++)
                        maccess((void *)sub[i].vaddr);
                    {
                        cline_t rr[4];
                        int rnn = read_lines_checked("/tmp/mes/ref.txt", rr, 2,
                                                     vbase, GB_SIZE, r14_vbase, r14_size);
                        if (rnn >= 1) {
                            flush_line((void *)rr[0].vaddr);
                            _mm_mfence();
                            maccess((void *)rr[0].vaddr);
                        }
                        if (rnn >= 2) flush_line((void *)rr[1].vaddr);
                    }
                    _mm_mfence();
                    FILE *rf = fopen("/tmp/mes/age_result", "w");
                    if (rf) {
                        fprintf(rf, "done id=%llu n=%d ts=0\n",
                                (unsigned long long)tid, n);
                        fclose(rf);
                    }
                }
                last_mes = tid;
            }
            do_flood = 0;
        }
        if (is_flood1) {
            /* flood1: flush+访问 T 一次（age 0），subset 每行访问一次（单遍插入），
               然后静默 → DMA 探测 T。用于插入年龄曲线 */
            static uint64_t last_f1 = ~0ULL;
            uint64_t tid = 0, tv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&tv, &tid); fclose(tf); }
            if (tid != last_f1) {
                if ((tv >= vbase && tv < vbase + GB_SIZE) ||
                    (r14_vbase && tv >= r14_vbase && tv < r14_vbase + r14_size)) {
                    flush_line((void *)tv);
                    maccess((void *)tv);          /* T 驻留, age 0 */
                    for (int i = 0; i < n; i++)   /* 先清掉上一轮残留，保证本轮是插入而非命中 */
                        flush_line((void *)sub[i].vaddr);
                    _mm_mfence();
                    for (int i = 0; i < n; i++)   /* N 行各访问一次（单遍插入） */
                        maccess((void *)sub[i].vaddr);
                    /* 同试验参考行：C 先 flush 再 prime（hit 参考），F 只 flush */
                    {
                        cline_t rr[4];
                        int rnn = read_lines_checked("/tmp/mes/ref.txt", rr, 2,
                                                     vbase, GB_SIZE, r14_vbase, r14_size);
                        if (rnn >= 1) {
                            flush_line((void *)rr[0].vaddr);
                            _mm_mfence();
                            maccess((void *)rr[0].vaddr);
                        }
                        if (rnn >= 2) flush_line((void *)rr[1].vaddr);
                    }
                    _mm_mfence();
                    uint64_t t0 = rdtscp64();
                    maccess((void *)tv);          /* 计时 T */
                    uint64_t t1 = rdtscp64();
                    FILE *rf = fopen("/tmp/mes/cpu_result", "w");
                    if (rf) { fprintf(rf, "cycles=%llu test_id=%llu\n",
                                      (unsigned long long)(t1 - t0),
                                      (unsigned long long)tid); fclose(rf); }
                }
                last_f1 = tid;
            }
            do_flood = 0;
        }
        if (is_flushprobe) {
            /* flushprobe: flush(T) 后直接计时访问 —— 干净 DRAM 参考延迟 */
            static uint64_t last_fp = ~0ULL;
            uint64_t tid = 0, tv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&tv, &tid); fclose(tf); }
            if (tid != last_fp) {
                if ((tv >= vbase && tv < vbase + GB_SIZE) || (r14_vbase && tv >= r14_vbase && tv < r14_vbase + r14_size)) {
                    flush_line((void *)tv);
                    _mm_mfence();
                    uint64_t t0 = rdtscp64();
                    maccess((void *)tv);
                    uint64_t t1 = rdtscp64();
                    FILE *rf = fopen("/tmp/mes/cpu_result", "w");
                    if (rf) { fprintf(rf, "cycles=%llu test_id=%llu\n",
                                      (unsigned long long)(t1 - t0),
                                      (unsigned long long)tid); fclose(rf); }
                }
                last_fp = tid;
            }
            do_flood = 0;
        }
        if (is_evict21) {
            /* evict21: flush+prime T → 淹没 subset → flush+访问 subset[0]（第21次插入）
               → 计时 T。用于测试 QLRU 受害者定位 */
            static uint64_t last_e21 = ~0ULL;
            uint64_t tid = 0, tv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&tv, &tid); fclose(tf); }
            if (tid != last_e21) {
                if ((tv >= vbase && tv < vbase + GB_SIZE) || (r14_vbase && tv >= r14_vbase && tv < r14_vbase + r14_size)) {
                    flush_line((void *)tv);
                    maccess((void *)tv);          /* T prime (age 0) */
                    if (n > 0) prime_n(sub, n, 100);   /* 淹没 20 行 */
                    if (n > 0) {
                        flush_line((void *)sub[0].vaddr);  /* 第 21 次插入 */
                        _mm_mfence();
                        maccess((void *)sub[0].vaddr);
                        _mm_mfence();
                    }
                    uint64_t t0 = rdtscp64();
                    maccess((void *)tv);          /* 计时 T */
                    uint64_t t1 = rdtscp64();
                    FILE *rf = fopen("/tmp/mes/cpu_result", "w");
                    if (rf) { fprintf(rf, "cycles=%llu test_id=%llu\n",
                                      (unsigned long long)(t1 - t0),
                                      (unsigned long long)tid); fclose(rf); }
                }
                last_e21 = tid;
            }
            do_flood = 0;
        }
        if (is_cpuhit) {
            /* cpuhit: same-set CPU timing.
               state=1 (hot): wbinvd -> load T -> load sub[0..n-2] -> ready -> go ->
                              timed load T (LLC hit expected)
               state=0 (cold): wbinvd -> load sub[0..n-1] -> ready -> go ->
                              timed load T (DRAM miss expected)
               The Python driver probes T with DMA between ready and go. */
            static uint64_t last_ch = ~0ULL;
            uint64_t tid = 0, tv = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&tv, &tid); fclose(tf); }
            if (tid != last_ch &&
                ((tv >= vbase && tv < vbase + GB_SIZE) ||
                 (r14_vbase && tv >= r14_vbase && tv < r14_vbase + r14_size))) {
                int state = 0;
                FILE *st = fopen("/tmp/mes/cpuhit_state.txt", "r");
                if (st) { fscanf(st, "%d", &state); fclose(st); }
                unlink("/tmp/mes/cpuhit_ready");
                unlink("/tmp/mes/cpuhit_go");
                unlink("/tmp/mes/cpuhit_done");
                if (g_wb_fd >= 0) ioctl(g_wb_fd, 0, 0);
                flush_line((void *)tv);
                for (int i = 0; i < n; i++) flush_line((void *)sub[i].vaddr);
                _mm_mfence();
                int hotn = n - 1;
                FILE *hn = fopen("/tmp/mes/cpuhit_hotn.txt", "r");
                if (hn) { if (fscanf(hn, "%d", &hotn) != 1) hotn = n - 1; fclose(hn); }
                if (hotn < 0) hotn = 0;
                if (hotn > n) hotn = n;
                if (state) {
                    maccess_wait((void *)tv);
                    for (int i = 0; i < hotn; i++)
                        maccess_wait((void *)sub[i].vaddr);
                } else {
                    for (int i = 0; i < n; i++)
                        maccess_wait((void *)sub[i].vaddr);
                }
                _mm_mfence();
                FILE *rf = fopen("/tmp/mes/cpuhit_ready", "w");
                if (rf) { fprintf(rf, "id=%llu state=%d\n",
                                  (unsigned long long)tid, state); fclose(rf); }
                for (int w = 0; w < 20000; w++) {
                    if (access("/tmp/mes/cpuhit_go", F_OK) == 0) break;
                    usleep(100);
                }
                _mm_mfence();
                uint64_t t0 = rdtscp64();
                maccess_wait((void *)tv);
                uint64_t t1 = rdtscp64();
                FILE *cf = fopen("/tmp/mes/cpu_result", "w");
                if (cf) { fprintf(cf, "cycles=%llu test_id=%llu state=%d\n",
                                  (unsigned long long)(t1 - t0),
                                  (unsigned long long)tid, state); fclose(cf); }
                FILE *df = fopen("/tmp/mes/cpuhit_done", "w");
                if (df) { fprintf(df, "id=%llu\n", (unsigned long long)tid); fclose(df); }
                last_ch = tid;
            }
            do_flood = 0;
        }
        if (is_scan40) {
            /* scan40: wbinvd -> load 20 hot same-set lines -> ready ->
               wait go -> time a load of each target (40) with rdtscp.
               The Python driver probes the same targets with DMA between
               ready and go, so a DMA scan leaves the state unchanged while
               a CPU scan fills the cold lines and evicts hot ones. */
            static uint64_t last_s40 = ~0ULL;
            uint64_t tid = 0;
            FILE *tf = fopen("/tmp/mes/scan40_id.txt", "r");
            if (tf) { fscanf(tf, "%llu", (unsigned long long *)&tid); fclose(tf); }
            if (tid != last_s40) {
                cline_t hot[64], tgt[128];
                int hn = read_lines_checked("/tmp/mes/scan40_hot.txt", hot, 64,
                                            vbase, GB_SIZE, r14_vbase, r14_size);
                int tn = read_lines_checked("/tmp/mes/scan40_targets.txt", tgt, 128,
                                            vbase, GB_SIZE, r14_vbase, r14_size);
                if (hn > 0 && tn > 0) {
                    unlink("/tmp/mes/scan40_ready");
                    unlink("/tmp/mes/scan40_go");
                    unlink("/tmp/mes/scan40_done");
                    unlink("/tmp/mes/scan40_result");
                    if (g_wb_fd >= 0) ioctl(g_wb_fd, 0, 0);
                    for (int i = 0; i < hn; i++) flush_line((void *)hot[i].vaddr);
                    _mm_mfence();
                    for (int i = 0; i < hn; i++) maccess_wait((void *)hot[i].vaddr);
                    _mm_mfence();
                    FILE *rf = fopen("/tmp/mes/scan40_ready", "w");
                    if (rf) { fprintf(rf, "id=%llu n=%d\n",
                                      (unsigned long long)tid, tn); fclose(rf); }
                    for (int w = 0; w < 30000; w++) {
                        if (access("/tmp/mes/scan40_go", F_OK) == 0) break;
                        usleep(100);
                    }
                    int skip_cpu = (access("/tmp/mes/scan40_skip_cpu", F_OK) == 0);
                    FILE *res = fopen("/tmp/mes/scan40_result", "w");
                    if (!skip_cpu) {
                        for (int i = 0; i < tn; i++) {
                            _mm_mfence();
                            uint64_t t0 = rdtscp64();
                            maccess_wait((void *)tgt[i].vaddr);
                            uint64_t t1 = rdtscp64();
                            if (res) fprintf(res, "%d,%llu\n", i,
                                             (unsigned long long)(t1 - t0));
                        }
                    }
                    if (res) fclose(res);
                    FILE *df = fopen("/tmp/mes/scan40_done", "w");
                    if (df) { fprintf(df, "id=%llu\n", (unsigned long long)tid); fclose(df); }
                }
                last_s40 = tid;
            }
            do_flood = 0;
        }
        if (is_scan) {
            /* scan 模式：读 subset.txt（淹没集），读 scan_list.txt（候选），
               淹没一次后逐候选 flush+reload×3 中位数 → scan_result.txt */
            static uint64_t last_scan_id = ~0ULL;
            uint64_t scan_id = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llu", &scan_id); fclose(tf); }
            if (scan_id != last_scan_id) {
                /* prime 全部候选（flush + 访问 + 强制等 fill 完成 → 确定性驻留） */
                FILE *lf = fopen("/tmp/mes/scan_list.txt", "r");
                if (lf) {
                    unsigned long long v, pa;
                    while (fscanf(lf, "%llx,%llx", &v, &pa) == 2)
                        if ((v >= vbase && v < vbase + GB_SIZE) || (r14_vbase && v >= r14_vbase && v < r14_vbase + r14_size)) {
                            flush_line((void *)v);
                            maccess_wait((void *)v);
                        }
                    fclose(lf);
                }
                /* 淹没 20 行 */
                if (n > 0) prime_n(sub, n, 100);
                /* 逐候选计时访问（不 flush！驻留=快，被驱逐=DRAM） */
                lf = fopen("/tmp/mes/scan_list.txt", "r");
                FILE *rf = fopen("/tmp/mes/scan_result.tmp", "w");
                if (lf && rf) {
                    unsigned long long v, pa;
                    while (fscanf(lf, "%llx,%llx", &v, &pa) == 2) {
                        if (!((v >= vbase && v < vbase + GB_SIZE) || (r14_vbase && v >= r14_vbase && v < r14_vbase + r14_size))) continue;
                        uint64_t t0 = rdtscp64();
                        maccess((void *)v);
                        uint64_t t1 = rdtscp64();
                        fprintf(rf, "%llx,%llx,%llu\n", v, pa,
                                (unsigned long long)(t1 - t0));
                    }
                }
                if (lf) fclose(lf);
                if (rf) { fclose(rf); rename("/tmp/mes/scan_result.tmp", "/tmp/mes/scan_result"); }
                last_scan_id = scan_id;
            }
            do_flood = 0;
        }
        if (strncmp(mode, "test", 4) == 0 || is_cputest) {
            uint64_t target_va = 0, test_id = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&target_va, &test_id); fclose(tf); }
            if (!((target_va >= vbase && target_va < vbase + GB_SIZE) || (r14_vbase && target_va >= r14_vbase && target_va < r14_vbase + r14_size))) target_va = 0;
            if (test_id != last_test_id) {
                if (is_cputest) {
                    if (target_va) { flush_line((void *)target_va); maccess((void *)target_va); }
                    if (n > 0) prime_n(sub, n, 100);
                    if (target_va) {
                        uint64_t t[7];
                        for (int i = 0; i < 7; i++) {
                            flush_line((void *)target_va);
                            _mm_mfence();
                            uint64_t t0 = rdtscp64();
                            maccess((void *)target_va);
                            uint64_t t1 = rdtscp64();
                            t[i] = t1 - t0;
                        }
                        for (int i = 0; i < 6; i++)
                            for (int j = i + 1; j < 7; j++)
                                if (t[j] < t[i]) { uint64_t x = t[i]; t[i] = t[j]; t[j] = x; }
                        FILE *rf = fopen("/tmp/mes/cpu_result", "w");
                        if (rf) { fprintf(rf, "cycles=%llu test_id=%llu\n",
                                          (unsigned long long)t[3],
                                          (unsigned long long)test_id); fclose(rf); }
                    }
                } else {
                    if (target_va) maccess((void *)target_va);
                    if (n > 0) prime_n(sub, n, 1000);
                }
                last_test_id = test_id;
            } else {
                do_flood = 0;
            }
        }
        if (n > 0 && do_flood && !is_cputest) prime_n(sub, n, 1000);
        FILE *stf = fopen("/tmp/mes/status", "w");
        if (stf) {
            fprintf(stf, "iter=%lu primed_n=%d ts=%ld mode=%s\n",
                    iter, n, (long)time(NULL), mode);
            fclose(stf);
        }
        iter++;
        usleep(interval_ms * 1000);
    }
    return 0;
}
