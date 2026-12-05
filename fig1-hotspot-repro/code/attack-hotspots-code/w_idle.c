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


static void setup(const char *out) {
    cold = mmap(NULL, 1 << 16, PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    memset(cold, 0x5a, 1 << 16);
    for (size_t i = 0; i < (1 << 16); i += 64) _mm_clflush(cold + i);
    _mm_mfence();
    FILE *f = fopen(out, "w");
    if (!f) exit(1);
    for (int i = 0; i < COLD_LINES; i++)
        fprintf(f, "coldbuf,0x%lx\n", (unsigned long)(cold + i * 0x1000));
    fclose(f);
}

static void dump(const char *out, void *a, void *b, void *c, void *stk) {
    FILE *f = fopen(out, "a");
    if (!f) exit(1);
    if (a) fprintf(f, "chunk0,0x%lx\n", (unsigned long)a);
    if (b) fprintf(f, "chunk1,0x%lx\n", (unsigned long)b);
    if (c) fprintf(f, "chunk2,0x%lx\n", (unsigned long)c);
    fclose(f);
}

int main(int argc, char **argv) {
    privatize_code();
    const char *out = argc > 1 ? argv[1] : "/tmp/workload_addrs.txt";
    size_t stack_var = 0;
    setup(out);
    char *p = malloc(128);
    memset(p, 0x41, 128);
    dump(out, p, NULL, NULL, &stack_var);
    if (argc > 2) { while (access(argv[2], F_OK) != 0) usleep(1000); }
    else { sleep(4); flush_llc(); }
    for (;;) {
        pause();
    }
}
