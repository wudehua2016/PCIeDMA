#include <stdlib.h>
#include <sys/mman.h>

int main(void) {
    size_t sz = 96UL << 20;
    unsigned char *p = mmap(NULL, sz, PROT_READ | PROT_WRITE,
                            MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (p == MAP_FAILED) return 1;
    volatile unsigned long *q = (volatile unsigned long *)p;
    for (size_t i = 0; i < sz / 8; i++) q[i] = 0x3333333333333333UL;
    return 0;
}
