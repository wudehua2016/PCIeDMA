/* Heap spraying workload.
 *
 *   ./w_spray <count> <obj_size> <heap|mmap> <addrfile> <gofile>
 *
 * Allocates <count> objects of <obj_size> bytes, fills them with a pattern,
 * exports a few representative object addresses, waits for the go file, then
 * keeps sweeping the sprayed objects so the footprint stays resident.
 *
 * The mmap mode is the same workload with MAP_ANONYMOUS instead of malloc, so
 * "heap spray" and "mmap pool" can be compared with identical probes.
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <sys/mman.h>
#include <emmintrin.h>
#include "privatize.h"

#define COLD_LINES 4
#define NP 8

static unsigned char *cold;

static void flush_llc(void) {
    size_t sz = 96UL << 20;
    unsigned char *p = mmap(NULL, sz, PROT_READ | PROT_WRITE,
                            MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p != MAP_FAILED) {
        volatile unsigned long *q = (volatile unsigned long *)p;
        for (size_t i = 0; i < sz / 8; i++) q[i] = 0x3333333333333333UL;
        _mm_mfence();
    }
}

int main(int argc, char **argv) {
    long want_n = argc > 1 ? atol(argv[1]) : 1000;
    long sz = argc > 2 ? atol(argv[2]) : 0x100;
    const char *mode = argc > 3 ? argv[3] : "heap";
    const char *out = argc > 4 ? argv[4] : "/tmp/spray_addrs.txt";
    const char *go = argc > 5 ? argv[5] : NULL;
    int hold = getenv("HOLD") != NULL;

    if (sz < 64) sz = 64;

    privatize_code();

    cold = mmap(NULL, 1 << 16, PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    memset(cold, 0x5a, 1 << 16);
    for (size_t i = 0; i < (1 << 16); i += 64) _mm_clflush(cold + i);
    _mm_mfence();

    unsigned char **obj = calloc(want_n, sizeof(*obj));
    if (!obj) return 1;

    long n = 0;
    if (strcmp(mode, "mmap") == 0) {
        for (long i = 0; i < want_n; i++) {
            void *p = mmap(NULL, sz, PROT_READ | PROT_WRITE,
                           MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
            if (p == MAP_FAILED) break;
            memset(p, 0x41, sz);
            obj[n++] = p;
        }
    } else {
        for (long i = 0; i < want_n; i++) {
            void *p = malloc(sz);
            if (!p) break;
            memset(p, 0x41, sz);
            obj[n++] = p;
        }
    }
    if (n == 0) return 1;

    /* export a spread of representative objects + the usual controls */
    FILE *f = fopen(out, "w");
    for (int i = 0; i < COLD_LINES; i++)
        fprintf(f, "coldbuf,0x%lx\n", (unsigned long)(cold + i * 0x1000));
    for (int k = 0; k < NP; k++) {
        long idx = (NP == 1) ? 0 : (long)((double)k * (n - 1) / (NP - 1));
        fprintf(f, "chunk%d,0x%lx\n", k, (unsigned long)obj[idx]);
    }
    fprintf(f, "bin,0x%lx\n", (unsigned long)main);
    fclose(f);

    if (go) { while (access(go, F_OK) != 0) usleep(1000); }
    else { sleep(4); flush_llc(); }

    if (hold) {
        for (;;) pause();
    }

    volatile unsigned char acc = 0;
    unsigned long v = 0;
    for (;;) {
        for (long i = 0; i < n; i++) {
            obj[i][0] = (unsigned char)(v + i);
            obj[i][sz - 1] = (unsigned char)(v - i);
            acc += obj[i][0];
        }
        v++;
    }
}
