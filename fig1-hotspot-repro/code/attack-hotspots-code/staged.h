#ifndef STAGED_H
#define STAGED_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/mman.h>
#include <emmintrin.h>
#include "privatize.h"

static unsigned char *g_cold;
static int g_fd = -1;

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

static void staged_begin(const char *out) {
    privatize_code();
    g_cold = mmap(NULL, 1 << 16, PROT_READ | PROT_WRITE,
                  MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    memset(g_cold, 0x5a, 1 << 16);
    for (size_t i = 0; i < (1 << 16); i += 64) _mm_clflush(g_cold + i);
    g_fd = open(out, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (g_fd < 0) exit(1);
    for (int i = 0; i < 4; i++) {
        char b[64];
        int n = snprintf(b, sizeof b, "coldbuf,0x%lx\n", (unsigned long)(g_cold + i * 0x1000));
        write(g_fd, b, n);
    }
}

static void staged_addr(const char *role, void *va) {
    char b[96];
    int n = snprintf(b, sizeof b, "%s,0x%lx\n", role, (unsigned long)va);
    write(g_fd, b, n);
}

static void staged_ready(void) { if (g_fd >= 0) { close(g_fd); g_fd = -1; } }

static void staged_wait_flush(void) {
    sleep(4);
    flush_llc();
}

static void staged_wait_go(const char *path) {
    while (access(path, F_OK) != 0) usleep(1000);
}

/* Sparse touch: keep the page visible in LLC without making it L1-resident. */
static void staged_use(void **ptrs, int n, int seconds) {
    time_t t0 = time(NULL);
    unsigned long k = 0;
    volatile unsigned long acc = 0;
    while (time(NULL) - t0 < seconds) {
        if ((k++ & 1023) == 0) {
            for (int j = 0; j < n; j++)
                acc += ((volatile unsigned char *)ptrs[j])[0];
        }
    }
}

#endif
