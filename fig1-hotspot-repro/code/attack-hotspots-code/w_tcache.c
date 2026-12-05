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

    /* the attacker-chosen out-of-heap location that malloc will return */
    unsigned char *target = mmap(NULL, 1 << 12, PROT_READ | PROT_WRITE,
                                 MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    memset(target, 0, 1 << 12);
    for (size_t i = 0; i < (1 << 12); i += 64) _mm_clflush(target + i);
    _mm_mfence();

    intptr_t *a = malloc(128);
    intptr_t *b = malloc(128);

    FILE *f = fopen(out, "w");
    for (int i = 0; i < COLD_LINES; i++)
        fprintf(f, "coldbuf,0x%lx\n", (unsigned long)(cold + i * 0x1000));
    fprintf(f, "chunk0,0x%lx\n", (unsigned long)a);
    fprintf(f, "chunk1,0x%lx\n", (unsigned long)b);
    fprintf(f, "target,0x%lx\n", (unsigned long)(target + 0x800));
    fprintf(f, "bin,0x%lx\n", (unsigned long)main);
    fclose(f);

    if (argc > 2) { while (access(argv[2], F_OK) != 0) usleep(1000); }
    else { sleep(4); flush_llc(); }

    volatile unsigned long acc = 0;
    unsigned long cnt = 0;
    for (;;) {
        free(a);
        free(b);
        /* tcache poisoning: make the fd point outside the heap */
        b[0] = (intptr_t)target;
        intptr_t *c1 = malloc(128);   /* returns b */
        intptr_t *c2 = malloc(128);   /* returns target (out-of-heap) */
        acc += (unsigned long)c2[0];
        /* sparse touch: the line leaves L1/L2 and stays visible in LLC */
        if ((cnt++ & 1023) == 0) target[0x800] = cnt;
        free(c1);
        free(a);
        a = malloc(128);              /* pop the same two chunks back */
        b = malloc(128);
    }
}
