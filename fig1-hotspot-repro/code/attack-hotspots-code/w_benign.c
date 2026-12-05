#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <sys/mman.h>
#include <emmintrin.h>
#include "privatize.h"

#define COLD_LINES 4

static unsigned char *cold;
static void flush_llc(void) {
    size_t sz = 96UL << 20;   /* larger than the 35 MB LLC */
    unsigned char *p = mmap(NULL, sz, PROT_READ | PROT_WRITE,
                            MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p != MAP_FAILED) {
        /* volatile 64-bit stores: force normal cached writes, not NT stores */
        volatile unsigned long *q = (volatile unsigned long *)p;
        for (size_t i = 0; i < sz / 8; i++) q[i] = 0x3333333333333333UL;
        _mm_mfence();
    }
}


int main(int argc, char **argv) {
    privatize_code();
    const char *out = argc > 1 ? argv[1] : "/tmp/workload_addrs.txt";
    cold = mmap(NULL, 1 << 16, PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    memset(cold, 0x5a, 1 << 16);
    for (size_t i = 0; i < (1 << 16); i += 64) _mm_clflush(cold + i);
    _mm_mfence();

    char *p = malloc(128);
    memset(p, 0x41, 128);

    FILE *f = fopen(out, "w");
    for (int i = 0; i < COLD_LINES; i++)
        fprintf(f, "coldbuf,0x%lx\n", (unsigned long)(cold + i * 0x1000));
    fprintf(f, "chunk0,0x%lx\n", (unsigned long)p);
    fclose(f);

    if (argc > 2) { while (access(argv[2], F_OK) != 0) usleep(1000); }
    else { sleep(4); flush_llc(); }   /* drop startup pages from LLC */

    volatile unsigned long acc = 0;
    for (;;) {
        free(p);
        p = malloc(128);          /* same chunk: LIFO tcache */
        memset(p, 0x42, 128);
        acc += (unsigned char)p[0];
    }
}
