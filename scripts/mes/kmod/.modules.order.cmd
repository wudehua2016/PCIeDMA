cmd_/home/riscv/PCIeDMA/scripts/mes/kmod/modules.order := {   echo /home/riscv/PCIeDMA/scripts/mes/kmod/wbinvd_ctl.ko; :; } | awk '!x[$$0]++' - > /home/riscv/PCIeDMA/scripts/mes/kmod/modules.order
