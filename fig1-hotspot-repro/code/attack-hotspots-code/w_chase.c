/* Pointer-chase workload: prints "<monotonic_s> <cycles_per_hop>" continuously. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/mman.h>

static inline uint64_t rdtsc(void){unsigned lo,hi;__asm__ volatile("rdtsc":"=a"(lo),"=d"(hi));return ((uint64_t)hi<<32)|lo;}

int main(int argc, char **argv) {
    long mb = argc > 1 ? atol(argv[1]) : 64;
    long hops = argc > 2 ? atol(argv[2]) : 800;
    size_t n = (size_t)mb * 1024 * 1024 / 64;
    unsigned char *buf = mmap(NULL, n * 64, PROT_READ|PROT_WRITE,
                              MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
    if (buf == MAP_FAILED) { perror("mmap"); return 1; }
    memset(buf, 0, n * 64);
    uint32_t *perm = malloc(n * sizeof(uint32_t));
    for (size_t i = 0; i < n; i++) perm[i] = i;
    srand(12345);
    for (size_t i = n - 1; i > 0; i--) { size_t j = rand() % (i + 1); uint32_t t = perm[i]; perm[i] = perm[j]; perm[j] = t; }
    for (size_t i = 0; i < n; i++)
        *(uint32_t *)(buf + (size_t)perm[i] * 64) = (uint32_t)(perm[(i + 1) % n] * 64);
    __asm__ volatile("mfence" ::: "memory");

    volatile uint32_t *p = (volatile uint32_t *)(buf + (size_t)perm[0] * 64);
    struct timespec ts;
    for (;;) {
        uint64_t t0 = rdtsc();
        for (long i = 0; i < hops; i++) p = (volatile uint32_t *)(buf + *p);
        uint64_t t1 = rdtsc();
        clock_gettime(CLOCK_MONOTONIC, &ts);
        printf("%.3f %.2f\n", ts.tv_sec + ts.tv_nsec / 1e9, (double)(t1 - t0) / hops);
        fflush(stdout);
        usleep(5000);
    }
}
