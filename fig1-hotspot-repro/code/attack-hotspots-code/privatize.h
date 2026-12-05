#ifndef PRIVATIZE_H
#define PRIVATIZE_H

#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

/* Make the libc text pages used by the allocator private to this process.
 * Shared library text is physically shared by every process on the machine,
 * so its LLC state cannot be attributed to this process.  A write to the
 * read-only mapping triggers a copy-on-write private page without changing
 * the code bytes. */
static void privatize_page(unsigned long addr) {
    long ps = sysconf(_SC_PAGESIZE);
    unsigned long page = addr & ~((unsigned long)ps - 1);
    if (mprotect((void *)page, ps, PROT_READ | PROT_WRITE | PROT_EXEC) != 0)
        return;
    volatile unsigned char *p = (volatile unsigned char *)page;
    unsigned char v = p[0];
    p[0] = v;                 /* write the same byte: forces COW */
    mprotect((void *)page, ps, PROT_READ | PROT_EXEC);
}

static unsigned long libc_base_from_maps(void) {
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    char line[512];
    unsigned long base = 0;
    while (fgets(line, sizeof line, f)) {
        unsigned long a, b, off;
        char perms[8];
        if (strstr(line, "libc-2.31.so") && strstr(line, "r-xp") &&
            sscanf(line, "%lx-%lx %7s %lx", &a, &b, perms, &off) == 4) {
            base = a - off;
            break;
        }
    }
    fclose(f);
    return base;
}

static void privatize_code(void) {
    unsigned long base = libc_base_from_maps();
    if (!base) return;
    /* allocator region: malloc, _int_malloc, free, _int_free, consolidate, calloc */
    for (unsigned long off = 0x95000; off < 0x9c000; off += 0x1000)
        privatize_page(base + off);
    /* cold control functions */
    privatize_page(base + 0x106000);   /* getaddrinfo */
    privatize_page(base + 0x14a000);   /* cbc_crypt */
    privatize_page(base + 0x15f000);   /* do_dlopen */
}

#endif
