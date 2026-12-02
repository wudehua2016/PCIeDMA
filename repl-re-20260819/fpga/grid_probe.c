/* grid_probe.c — 地址网格测试（完整 include, 64 位解析, 逐步隔离失败原因） */
#define _LARGEFILE64_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <fcntl.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <string.h>
#include <errno.h>

#define IOCTL_GPIO1 0x8004cc03

int main(int argc, char **argv)
{
    int fd = open("/dev/zc_dma_mem_0", O_RDWR);
    if (fd < 0) { perror("open"); return 1; }
    for (int i = 1; i < argc; i++) {
        uint64_t addr = strtoull(argv[i], NULL, 16);
        errno = 0;
        off64_t r = lseek64(fd, (off64_t)addr, SEEK_SET);
        printf("0x%llx: lseek=%lld; ", (unsigned long long)addr, (long long)r);
        uint8_t buf[8];
        errno = 0;
        ssize_t n = read(fd, buf, 8);
        if (n < 0) {
            printf("read FAIL errno=%d %s\n", errno, strerror(errno));
            if (errno == 62 || errno == 107) { printf("  [引擎挂死, 终止]\n"); break; }
        } else {
            uint32_t rtt = 0;
            ioctl(fd, IOCTL_GPIO1, &rtt);
            printf("read OK (%zdB) rtt=%u\n", n, rtt);
        }
        usleep(200000);
    }
    close(fd);
    return 0;
}
