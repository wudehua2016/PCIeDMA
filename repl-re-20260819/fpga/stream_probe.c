/* stream_probe.c — 连续扫描探测器（pciefpga 板卡侧）
 * 紧循环探测单个物理地址的 RTT，输出 (idx, rtt) 序列到文件。
 * 用法: ./stream_probe <addr_hex> <n_probes> <outfile>
 * 探测 = lseek64(/dev/zc_dma_mem_0, addr) + read(8B) + ioctl(GPIO1) 读 rtt
 * 注意: Zynq 32-bit userspace, off_t=32位, 必须用 lseek64（地址 >4GB）
 */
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
#define DEV_MEM "/dev/zc_dma_mem_0"

int main(int argc, char **argv)
{
    if (argc < 4) {
        fprintf(stderr, "usage: %s <addr_hex> <n_probes> <outfile>\n", argv[0]);
        return 1;
    }
    uint64_t addr = strtoull(argv[1], NULL, 16);
    long n = atol(argv[2]);
    const char *outf = argv[3];

    int fd = open(DEV_MEM, O_RDWR);
    if (fd < 0) { perror("open " DEV_MEM); return 1; }

    FILE *out = fopen(outf, "w");
    if (!out) { perror("fopen outfile"); return 1; }
    setvbuf(out, NULL, _IOFBF, 1 << 16);

    uint8_t buf[8];
    uint32_t rtt = 0;
    int errs = 0;
    for (long i = 0; i < n; i++) {
        if (lseek64(fd, (off64_t)addr, SEEK_SET) < 0) { errs++; continue; }
        ssize_t r = read(fd, buf, 8);
        if (r != 8) { errs++; if (errs >= 3) break; continue; }
        if (ioctl(fd, IOCTL_GPIO1, &rtt) < 0) { errs++; continue; }
        errs = 0;
        fprintf(out, "%ld,%u\n", i, rtt);
    }
    fclose(out);
    close(fd);
    return 0;
}
