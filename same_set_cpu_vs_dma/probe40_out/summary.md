# 40 same-set addresses: CPU rdtscp vs PCIe DMA

Target set: LLC set 6, CBox slice 8, 20-way. Addresses A0–A16 are hot, A17–A39 are cold by construction.

| measurement | CPU error | DMA error |
|---|---:|---:|
| fresh state, per address | **17.62%** (141/800) | **0.12%** (1/800) |
| sequential 40-address scan | **30.75%** (123/400) | **2.00%** (8/400) |

- After the CPU scan, 59% of the 17 hot lines are still hot (DMA recheck).
- After the DMA scan, 86% of the 17 hot lines are still hot.

The fresh-state rows rebuild the state for every single address. The sequential rows set up the 17 hot lines once, then scan all 40: CPU loads of cold addresses allocate and evict hot lines, while DMA reads are non-allocating.
