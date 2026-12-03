// wbinvd_ctl.c — /dev/wbinvd：一次 ioctl 触发 wbinvd_on_all_cpus()
// 用途：在构造缓存状态前真正清空整个 cache hierarchy（clflush 只能清点名的行）
#include <linux/module.h>
#include <linux/miscdevice.h>
#include <linux/fs.h>
#include <asm/smp.h>

static long wb_ioctl(struct file *f, unsigned int cmd, unsigned long arg)
{
    wbinvd_on_all_cpus();
    return 0;
}

static const struct file_operations wb_fops = {
    .owner          = THIS_MODULE,
    .unlocked_ioctl = wb_ioctl,
};

static struct miscdevice wb_dev = {
    .minor = MISC_DYNAMIC_MINOR,
    .name  = "wbinvd",
    .fops  = &wb_fops,
    .mode  = 0666,
};

static int __init wb_init(void)
{
    int r = misc_register(&wb_dev);
    if (r) pr_err("wbinvd_ctl: misc_register failed %d\n", r);
    else   pr_info("wbinvd_ctl: /dev/wbinvd ready\n");
    return r;
}

static void __exit wb_exit(void) { misc_deregister(&wb_dev); }

module_init(wb_init);
module_exit(wb_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("wbinvd_on_all_cpus via ioctl");
