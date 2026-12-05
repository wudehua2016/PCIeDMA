# 40 same-set addresses: CPU rdtscp vs PCIe DMA

Target set: LLC set 6, CBox slice 8, 20-way. Addresses A0–A14 are hot, A15–A39 are cold by construction.

| measurement | CPU error | DMA error |
|---|---:|---:|
| fresh state, per address | **1.67%** (2/120) | **0.00%** (0/120) |
| sequential 40-address scan | **26.75%** (107/400) | **1.00%** (4/400) |

- After the CPU scan, 61% of the 15 hot lines are still hot (DMA recheck).
- After the DMA scan, 99% of the 15 hot lines are still hot.

The fresh-state rows rebuild the state for every single address. The sequential rows set up the 15 hot lines once, then scan all 40: CPU loads of cold addresses allocate and evict hot lines, while DMA reads are non-allocating.
