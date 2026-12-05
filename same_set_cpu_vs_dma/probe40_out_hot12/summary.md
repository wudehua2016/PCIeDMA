# 40 same-set addresses: CPU rdtscp vs PCIe DMA

Target set: LLC set 6, CBox slice 8, 20-way. Addresses A0–A11 are hot, A12–A39 are cold by construction.

| measurement | CPU error | DMA error |
|---|---:|---:|
| fresh state, per address | **0.25%** (2/800) | **0.00%** (0/800) |
| sequential 40-address scan | **19.75%** (79/400) | **1.75%** (7/400) |

- After the CPU scan, 56% of the 12 hot lines are still hot (DMA recheck).
- After the DMA scan, 93% of the 12 hot lines are still hot.

The fresh-state rows rebuild the state for every single address. The sequential rows set up the 12 hot lines once, then scan all 40: CPU loads of cold addresses allocate and evict hot lines, while DMA reads are non-allocating.
