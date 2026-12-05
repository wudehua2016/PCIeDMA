#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

/* fastbin dup, with a configurable dwell while the a->b->a cycle is resident */
int main(int argc, char **argv) {
    int dwell = argc > 1 ? atoi(argv[1]) : 0;

    void *hold[7];
    for (int i = 0; i < 7; i++) hold[i] = malloc(8);
    for (int i = 0; i < 7; i++) free(hold[i]);       /* fill 0x20 tcache */

    int *a = calloc(1, 8), *b = calloc(1, 8), *c = calloc(1, 8);

    for (;;) {
        free(a); free(b); free(a);                   /* fastbin: a -> b -> a */
        if (dwell > 0) usleep(dwell);                /* keep the state resident */
        int *x = calloc(1, 8), *y = calloc(1, 8), *z = calloc(1, 8);
        (void)z;
        free(y); free(x); free(c);
        a = calloc(1, 8); b = calloc(1, 8); c = calloc(1, 8);
    }
}
