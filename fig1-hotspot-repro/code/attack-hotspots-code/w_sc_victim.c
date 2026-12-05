/* victim with a sub-microsecond handshake through a shared hugepage */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdint.h>
#include <sched.h>
#include <sys/mman.h>
#include "T.h"

#define IMG "/mnt/hugetlbfs/evset.img"
#define SIZE (128UL << 20)
#define CTRL_OFF (SIZE - 0x1000)

int main(int argc, char **argv) {
    long int *target = (long int *)get_address_table(1350);
    int fd = open(IMG, O_RDWR);
    if (fd < 0) { perror("open"); return 1; }
    unsigned char *base = mmap(NULL, SIZE, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (base == MAP_FAILED) { perror("mmap"); return 1; }
    volatile uint64_t *ctrl = (volatile uint64_t *)(base + CTRL_OFF);
    ctrl[0] = 0; ctrl[1] = 0; ctrl[2] = 0;

    for (;;) {
        while (ctrl[0] == 0) { }            /* wait for a command */
        uint64_t do_touch = ctrl[1];
        if (do_touch) {
            volatile long int v = *target;   /* the victim's access */
            (void)v;
        }
        ctrl[2]++;                           /* done counter */
        ctrl[0] = 0;                         /* ack */
    }
}
