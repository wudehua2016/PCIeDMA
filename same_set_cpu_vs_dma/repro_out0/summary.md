# Same-set CPU rdtscp vs PCIe DMA (reproduced)

Target `T=0x21a0180`, LLC set 6, CBox slice 8.

| method | hot median | cold median | per-decision error | 95% CI |
|---|---:|---:|---:|---:|
| CPU rdtscp, same set (1 load) | 100.0 cyc | 312.0 cyc | **1.43%** | [1.07, 1.93] |
| PCIe DMA, same set, K=1 | 96.0 | 101.0 | **1.77%** | [1.35, 2.30] |
| PCIe DMA, same set, K=2 | 95.0 | 99.5 | **4.37%** | [3.69, 5.16] |
| PCIe DMA, same set, K=4 | 95.0 | 99.5 | **0.37%** | [0.20, 0.66] |
| PCIe DMA, same set, K=8 | 95.0 | 99.5 | **0.23%** | [0.11, 0.48] |

- CPU trials: 3000. DMA trials: 3000.
- CPU self-pollution: 100/100 cold trials read as hot after the CPU load.
- DMA non-intrusiveness: 1500/1500 cold trials still cold by CPU after K=8 DMA reads.

Reference non-same-set numbers from `CPU_VS_DMA_ACCURACY.md`: CPU same-core 0.005%, PCIe DMA 0.17%.

K=2's higher DMA error is integer-median quantization: hot RTTs span 94–113, cold 98–101; the median of two can land exactly on 98, which the `<98` threshold classes as a miss. K=4/8 remove it.
