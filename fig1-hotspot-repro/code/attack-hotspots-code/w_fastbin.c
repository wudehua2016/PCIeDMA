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

    /* fill the 0x20 tcache so that frees land in the fastbin */
    void *hold[7];
    for (int i = 0; i < 7; i++) hold[i] = malloc(8);
    for (int i = 0; i < 7; i++) free(hold[i]);

    int *a = calloc(1, 8);
    int *b = calloc(1, 8);
    int *c = calloc(1, 8);

    FILE *f = fopen(out, "w");
    for (int i = 0; i < COLD_LINES; i++)
        fprintf(f, "coldbuf,0x%lx\n", (unsigned long)(cold + i * 0x1000));
    fprintf(f, "chunk0,0x%lx\n", (unsigned long)a);
    fprintf(f, "chunk1,0x%lx\n", (unsigned long)b);
    fprintf(f, "chunk2,0x%lx\n", (unsigned long)c);
    fprintf(f, "bin,0x%lx\n", (unsigned long)main);
    fclose(f);

    if (argc > 2) { while (access(argv[2], F_OK) != 0) usleep(1000); }
    else { sleep(4); flush_llc(); }

    volatile unsigned long acc = 0;
    for (;;) {
        free(a);
        free(b);
        free(a);            /* double free -> fastbin: a -> b -> a */
        int *x = calloc(1, 8);
        int *y = calloc(1, 8);
        int *z = calloc(1, 8);
        acc += (unsigned long)(x == a);
        acc += (unsigned long)(z == a);
        free(y);
        free(x);
        free(c);            /* put all three back, memory stays bounded */
        a = calloc(1, 8);
        b = calloc(1, 8);
        c = calloc(1, 8);
    }
}
