/* Preload shim for stack-overflow binaries: privatise libc allocator code
 * pages, create cold reference pages, and export their virtual addresses. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <emmintrin.h>
#include "privatize.h"

__attribute__((constructor))
static void shim_init(void) {
    privatize_code();

    unsigned char *cold = mmap(NULL, 1 << 16, PROT_READ | PROT_WRITE,
                               MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (cold == MAP_FAILED) return;
    memset(cold, 0x5a, 1 << 16);
    for (size_t i = 0; i < (1 << 16); i += 64) _mm_clflush(cold + i);

    char *p = malloc(128);
    if (p) memset(p, 0x41, 128);

    const char *path = getenv("SHIM_ADDRS");
    if (!path) return;
    int fd = open(path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return;
    char b[96];
    for (int i = 0; i < 4; i++) {
        int n = snprintf(b, sizeof b, "coldbuf,0x%lx\n",
                         (unsigned long)(cold + i * 0x1000));
        write(fd, b, n);
    }
    if (p) {
        int n = snprintf(b, sizeof b, "chunk0,0x%lx\n", (unsigned long)p);
        write(fd, b, n);
    }
    close(fd);
}
