/* r14_probe_gb.c: 1GB 大页版 CBox 探针（物理连续 → offset 算术可靠）
 * 用法: sudo ./r14_probe_gb <1GB页内字节偏移>
 * 输出: argmax=CBox_NN total=NNN（同 r14_probe 格式）
 * 与 r14_probe 的区别: 映射 1GB hugepage 而非 /dev/nb_r14（vmalloc 散乱页）
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/ioctl.h>
#include <sys/syscall.h>
#include <linux/perf_event.h>
#include <errno.h>
#include <x86intrin.h>

#define NCBOX 14
#define NITER 200000

static long perf_event_open_sys(struct perf_event_attr *attr, pid_t pid,
                                int cpu, int group_fd, unsigned long flags)
{
    return syscall(__NR_perf_event_open, attr, pid, cpu, group_fd, flags);
}

int main(int argc, char **argv)
{
    if (argc < 2) {
        fprintf(stderr, "Usage: %s <1GB页内字节偏移>\n", argv[0]);
        return 1;
    }
    unsigned long offset = strtoul(argv[1], NULL, 0);
    if (offset >= (1UL << 30)) {
        fprintf(stderr, "offset 超出 1GB\n");
        return 1;
    }

    /* 1. mmap 1GB hugepage */
    void *r14 = mmap(NULL, (size_t)1 << 30, PROT_READ,
                     MAP_PRIVATE | MAP_ANONYMOUS | MAP_HUGETLB | (30 << 26), -1, 0);
    if (r14 == MAP_FAILED) {
        perror("mmap 1GB hugepage");
        return 1;
    }
    volatile uint8_t *target = (volatile uint8_t *)r14 + offset;

    /* 2. Open all 14 CBox PMU FDs（同 r14_probe） */
    int fds[NCBOX];
    for (int i = 0; i < NCBOX; i++) {
        char path[128];
        snprintf(path, sizeof(path),
                 "/sys/bus/event_source/devices/uncore_cbox_%d/type", i);
        FILE *f = fopen(path, "r");
        if (!f) {
            fprintf(stderr, "cannot open %s\n", path);
            return 1;
        }
        uint32_t type;
        fscanf(f, "%u", &type);
        fclose(f);

        struct perf_event_attr attr;
        memset(&attr, 0, sizeof(attr));
        attr.type = type;
        attr.size = sizeof(attr);
        attr.config = 0x1134;        /* event=0x34, umask=0x11 */
        attr.config1 = 0x3e0000;     /* filter_state=0x1f */
        attr.disabled = 1;

        long fd = perf_event_open_sys(&attr, -1, 0, -1, 0);
        if (fd < 0) {
            fprintf(stderr, "perf_event_open CBox %d: %s\n", i, strerror(errno));
            return 1;
        }
        fds[i] = (int)fd;
    }

    /* 3. Reset + enable */
    for (int i = 0; i < NCBOX; i++) {
        ioctl(fds[i], PERF_EVENT_IOC_RESET, 0);
        ioctl(fds[i], PERF_EVENT_IOC_ENABLE, 0);
    }

    /* 4. flushload loop */
    uint64_t sum = 0;
    for (uint64_t i = 0; i < NITER; i++) {
        _mm_clflush((const void *)target);
        _mm_mfence();
        sum += *target;
        _mm_lfence();
    }
    volatile uint64_t guard = sum;
    (void)guard;

    /* 5. Disable + read */
    for (int i = 0; i < NCBOX; i++)
        ioctl(fds[i], PERF_EVENT_IOC_DISABLE, 0);

    uint64_t counts[NCBOX];
    uint64_t total = 0;
    int argmax = -1;
    uint64_t maxv = 0;
    for (int i = 0; i < NCBOX; i++) {
        ssize_t n = read(fds[i], &counts[i], sizeof(uint64_t));
        if (n != sizeof(uint64_t))
            counts[i] = 0;
        total += counts[i];
        if (counts[i] > maxv) {
            maxv = counts[i];
            argmax = i;
        }
    }
    printf("argmax=CBox_%d total=%llu\n", argmax, (unsigned long long)total);
    for (int i = 0; i < NCBOX; i++)
        printf("  CBox_%d: %llu\n", i, (unsigned long long)counts[i]);

    for (int i = 0; i < NCBOX; i++)
        close(fds[i]);
    return 0;
}
