# Same-set CPU rdtscp vs PCIe DMA (reproduced)

Target `T=0x21a0180`, LLC set 6, CBox slice 8.

| method | hot median | cold median | per-decision error | 95% CI |
|---|---:|---:|---:|---:|
| CPU rdtscp, same set (1 load) | 92.0 cyc | 308.0 cyc | **1.33%** | [0.98, 1.81] |
| PCIe DMA, same set, K=1 | 96.0 | 101.0 | **2.23%** | [1.76, 2.83] |
| PCIe DMA, same set, K=2 | 95.0 | 99.5 | **3.93%** | [3.29, 4.69] |
| PCIe DMA, same set, K=4 | 95.0 | 99.5 | **1.03%** | [0.73, 1.46] |
| PCIe DMA, same set, K=8 | 95.0 | 99.5 | **0.80%** | [0.54, 1.19] |

- CPU trials: 3000. DMA trials: 3000.
- CPU self-pollution: 100/100 cold trials read as hot after the CPU load.
- DMA non-intrusiveness: 1500/1500 cold trials still cold by CPU after K=8 DMA reads.

Reference non-same-set numbers from `CPU_VS_DMA_ACCURACY.md`: CPU same-core 0.005%, PCIe DMA 0.17%.

K=2's higher DMA error is integer-median quantization: hot RTTs span 94–113, cold 98–101; the median of two can land exactly on 98, which the `<98` threshold classes as a miss. K=4/8 remove it.
