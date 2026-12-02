/* mes_prime.c — MES 实验宿主侧程序
 * 1. 分配 2MB 大页（node0），用 BDW-EP 哈希模型挑出 set==85 的候选行（paddr>=4GB 过滤）
 * 2. 写 /tmp/mes/candidates.txt : "vaddr,paddr" 每行
 * 3. 循环：读 /tmp/mes/subset.txt（候选子集）→ clflush + 1000 次遍历访问（prime）
 *    → 写 /tmp/mes/status（轮数 + 已 prime 的 subset mtime）
 * 用法: sudo ./mes_prime [set_idx] [interval_ms]
 */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <errno.h>
#include <time.h>
#include <x86intrin.h>
#include <sched.h>

#define CACHE_LINE_SIZE 64
#define HP_SIZE (2UL * 1024 * 1024)
#define MAX_HP 600
#define MAX_LINES (MAX_HP * HP_SIZE / CACHE_LINE_SIZE)
#define MAX_CAND 8192

typedef struct { uint64_t vaddr, paddr; } cline_t;

static uint64_t v2p(int pmfd, void *v) {
    uint64_t ps = sysconf(_SC_PAGESIZE);
    uint64_t off = ((uint64_t)v / ps) * 8, e = 0;
    pread(pmfd, &e, 8, off);
    if (!(e & (1ULL << 63))) return 0;
    return (e & ((1ULL << 55) - 1)) * ps + ((uint64_t)v & (ps - 1));
}

/* BDW-EP 哈希模型（与原始 eviction_set_hugepage.c 一致） */
static void hash_ep(uint64_t pa, uint32_t *slice, uint32_t *set) {
    uint64_t line = pa >> 6;
    *slice = (uint32_t)((line ^ (line >> 10) ^ (line >> 15)) % 20);
    *set   = (uint32_t)(line & 0x3FF);
}

static inline void maccess(void *a) {
    asm volatile("mov (%0), %%eax" :: "r"(a) : "eax");
}
static inline void flush_line(void *a) {
    _mm_clflush(a);
}

static void prime_n(cline_t *c, int n, int passes) {
    for (int i = 0; i < n; i++) flush_line((void *)c[i].vaddr);
    _mm_mfence();
    for (int t = 0; t < passes; t++)
        for (int i = 0; i < n; i++) maccess((void *)c[i].vaddr);
    _mm_mfence();
}

static void prime_all(cline_t *c, int n) { prime_n(c, n, 1000); }

static inline uint64_t rdtscp64(void) {
    uint32_t lo, hi, aux;
    asm volatile("rdtscp" : "=a"(lo), "=d"(hi), "=c"(aux) :: "memory");
    return ((uint64_t)hi << 32) | lo;
}

static cline_t *g_sorted = NULL;
static int g_sorted_n = 0;

static int cmp_vaddr(const void *a, const void *b) {
    uint64_t va = ((const cline_t *)a)->vaddr, vb = ((const cline_t *)b)->vaddr;
    return va < vb ? -1 : (va > vb ? 1 : 0);
}

static int read_subset(const char *path, cline_t *all, int n_all, cline_t *out) {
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
    uint32_t target_set = (argc > 1) ? (uint32_t)atoi(argv[1]) : 85;
    int interval_ms = (argc > 2) ? atoi(argv[2]) : 20;

    /* 绑核（与原实验一致），减少调度噪声 */
    cpu_set_t mask;
    CPU_ZERO(&mask);
    CPU_SET(3, &mask);
    sched_setaffinity(0, sizeof(mask), &mask);

    mkdir("/tmp/mes", 0755);
    int pmfd = open("/proc/self/pagemap", O_RDONLY);
    if (pmfd < 0) { perror("pagemap"); return 1; }
    cline_t *pool = malloc(MAX_LINES * sizeof(cline_t));
    FILE *pagesf = fopen("/tmp/mes/pages.txt.tmp", "w");
    uint64_t va_min = ~0ULL, va_max = 0;
    int got = 0;
    for (int i = 0; i < MAX_HP; i++) {
        void *p = mmap(NULL, HP_SIZE, PROT_READ | PROT_WRITE,
                       MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB, -1, 0);
        if (p == MAP_FAILED) break;
        memset(p, 0, HP_SIZE);
        uint64_t va0 = (uint64_t)p;
        if (va0 < va_min) va_min = va0;
        if (va0 + HP_SIZE > va_max) va_max = va0 + HP_SIZE;
        /* 大页内部物理连续：整页只查一次 pagemap */
        uint64_t base_pa = v2p(pmfd, p);
        if (!base_pa) continue;
        if (pagesf)
            fprintf(pagesf, "%llx,%llx\n", (unsigned long long)p,
                    (unsigned long long)base_pa);
        for (uint64_t off = 0; off < HP_SIZE; off += CACHE_LINE_SIZE) {
            uint64_t pa = base_pa + off;
            uint32_t slice, set;
            hash_ep(pa, &slice, &set);
            if (set == target_set && pa >= 0x100000000ULL) {  /* <4GB 禁读! */
                pool[got].vaddr = (uint64_t)p + off;
                pool[got].paddr = pa;
                got++;
            }
        }
    }
    if (pagesf) { fclose(pagesf); rename("/tmp/mes/pages.txt.tmp", "/tmp/mes/pages.txt"); }
    g_sorted = malloc(got * sizeof(cline_t));
    memcpy(g_sorted, pool, got * sizeof(cline_t));
    qsort(g_sorted, got, sizeof(cline_t), cmp_vaddr);
    g_sorted_n = got;
    fprintf(stderr, "hugepage lines (set=%u, paddr>=4GB): %d\n", target_set, got);

    FILE *cf = fopen("/tmp/mes/candidates.txt.tmp", "w");
    for (int i = 0; i < got; i++)
        fprintf(cf, "%llx,%llx\n", (unsigned long long)pool[i].vaddr,
                (unsigned long long)pool[i].paddr);
    fclose(cf);
    rename("/tmp/mes/candidates.txt.tmp", "/tmp/mes/candidates.txt");  /* 原子替换，避免截断空窗 */

    /* priming 循环 */
    unsigned long iter = 0;
    while (1) {
        cline_t *sub = malloc(MAX_CAND * sizeof(cline_t));
        int n = read_subset("/tmp/mes/subset.txt", pool, got, sub);
        struct stat st = {0};
        time_t mt = 0;
        if (stat("/tmp/mes/subset.txt", &st) == 0) mt = st.st_mtime;
        /* mode: flood（默认）= 每轮 flush+1000次全访问；test = 每个新 test_id 只做一次
         * [访问 T + 淹没 subset]，之后静默（保证探测时 LLC 安静，驱逐信号不被抹掉） */
        char mode[16] = "flood";
        FILE *mf = fopen("/tmp/mes/mode", "r");
        if (mf) { fgets(mode, sizeof(mode), mf); fclose(mf); }
        static uint64_t last_test_id = ~0ULL;
        int do_flood = 1;
        int is_cputest = (strncmp(mode, "cputest", 7) == 0);
        if (strncmp(mode, "test", 4) == 0 || is_cputest) {
            uint64_t target_va = 0, test_id = 0;
            FILE *tf = fopen("/tmp/mes/target.txt", "r");
            if (tf) { fscanf(tf, "%llx %llu", (unsigned long long *)&target_va, &test_id); fclose(tf); }
            /* 防陈旧文件 segfault：vaddr 必须落在本进程大页映射内 */
            if (target_va < va_min || target_va >= va_max) target_va = 0;
            if (test_id != last_test_id) {
                if (is_cputest) {
                    /* CPU 计时测试：flush+访问 T，快速淹没 subset，测 T 访问延迟中位数 */
                    if (target_va) { flush_line((void *)target_va); maccess((void *)target_va); }
                    if (n > 0) prime_n(sub, n, 100);  /* 100 遍淹没，快 */
                    if (target_va) {
                        uint64_t t[7];
                        for (int i = 0; i < 7; i++) {
                            /* 经典 flush+reload：先 flush 再测重载延迟，
                             * 反映 T 在 L3 还是内存（淹没是否成功驱逐） */
                            flush_line((void *)target_va);
                            _mm_mfence();
                            uint64_t t0 = rdtscp64();
                            maccess((void *)target_va);
                            uint64_t t1 = rdtscp64();
                            t[i] = t1 - t0;
                        }
                        /* 简单排序取中位数 */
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
                    if (n > 0) prime_all(sub, n);
                }
                last_test_id = test_id;
            } else {
                do_flood = 0;  /* 同一测试：静默等待探测 */
            }
        }
        if (n > 0 && do_flood && !is_cputest) prime_all(sub, n);
        free(sub);
        FILE *sf = fopen("/tmp/mes/status", "w");
        if (sf) {
            fprintf(sf, "iter=%lu primed_n=%d subset_mtime=%ld ts=%ld mode=%s\n",
                    iter, n, (long)mt, (long)time(NULL), mode);
            fclose(sf);
        }
        iter++;
        usleep(interval_ms * 1000);
    }
    return 0;
}
