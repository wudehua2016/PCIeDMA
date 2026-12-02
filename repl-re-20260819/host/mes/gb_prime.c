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
static int read_subset(const char *path, cline_t *out) {
    FILE *f = fopen(path, "r");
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

int main(int argc, char **argv) {
    int interval_ms = (argc > 1) ? atoi(argv[1]) : 2;
    cpu_set_t cs;
    CPU_ZERO(&cs);
    CPU_SET(3, &cs);
    sched_setaffinity(0, sizeof(cs), &cs);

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
        int is_scan = (strncmp(mode, "scan", 4) == 0);
        int is_evict21 = (strncmp(mode, "evict21", 7) == 0);
        int is_flushprobe = (strncmp(mode, "flushprobe", 10) == 0);
        int is_flood1 = (strncmp(mode, "flood1", 6) == 0);
        int is_seq = (strncmp(mode, "seq", 3) == 0);
        int is_flushonly = (strncmp(mode, "flushonly", 9) == 0);
        int is_floodonly = (strncmp(mode, "floodonly", 9) == 0);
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
                    for (int i = 0; i < n; i++)   /* N 行各访问一次 */
                        maccess((void *)sub[i].vaddr);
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
        if (is_scan) {
            /* scan 模式：读 subset.txt（淹没集），读 scan_list.txt（候选），
               淹没一次后逐候选 flush+reload×3 中位数 → scan_result.txt */
            static uint64_t last_scan_id = ~0ULL;
            uint64_t scan_id = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llu", &scan_id); fclose(tf); }
            if (scan_id != last_scan_id) {
                /* prime 全部候选（各访问一次，置驻留） */
                FILE *lf = fopen("/tmp/mes/scan_list.txt", "r");
                if (lf) {
                    unsigned long long v, pa;
                    while (fscanf(lf, "%llx,%llx", &v, &pa) == 2)
                        if ((v >= vbase && v < vbase + GB_SIZE) || (r14_vbase && v >= r14_vbase && v < r14_vbase + r14_size)) maccess((void *)v);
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
