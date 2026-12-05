#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <unistd.h>
#include <sys/mman.h>

int main(int argc, char **argv) {
    const char *out = argc > 1 ? argv[1] : "/tmp/busy_mmap.txt";
    unsigned char *p = mmap(NULL, 1 << 16, PROT_READ | PROT_WRITE,
                            MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED) return 1;
    memset(p, 0x41, 1 << 16);

    FILE *f = fopen(out, "a");
    if (f) {
        fprintf(f, "target,0x%lx\n", (unsigned long)(p + 0x1000));
        fclose(f);
    }

    volatile unsigned long acc = 0;
    unsigned long k = 0;
    for (;;) {
        if ((k++ & 1023) == 0) {
            acc += p[0];
            acc += p[0x1000];
        }
    }
    return 0;
}
