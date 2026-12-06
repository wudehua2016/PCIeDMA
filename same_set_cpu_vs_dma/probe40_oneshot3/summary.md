# 40 same-set addresses: CPU rdtscp vs PCIe DMA

Target set: LLC set 6, CBox slice 8, 20-way. Addresses A0–A7 are hot, A8–A39 are cold by construction.

| measurement | CPU error | DMA error |
|---|---:|---:|
| fresh state, per address | **3.33%** (4/120) | **0.00%** (0/120) |
| sequential 40-address scan | **17.50%** (14/80) | **1.25%** (1/80) |

- After the CPU scan, 56% of the 8 hot lines are still hot (DMA recheck).
- After the DMA scan, 88% of the 8 hot lines are still hot.

The fresh-state rows rebuild the state for every single address. The sequential rows set up the 8 hot lines once, then scan all 40: CPU loads of cold addresses allocate and evict hot lines, while DMA reads are non-allocating.
