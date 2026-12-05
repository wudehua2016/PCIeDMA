# Same-set CPU rdtscp vs PCIe DMA

Target `T=0x21a0180`, LLC set 6, CBox slice 8. 20 same-slice offsets, stride `0x20000` (set_index preserved).

| method | hot median | cold median | per-decision error | 95% CI |
|---|---:|---:|---:|---:|
| CPU rdtscp, same set (1 load) | 140.0 cyc | 344.0 cyc | **2.60%** | [2.09, 3.23] |
| PCIe DMA, same set, K=1 | 96.0 | 101.0 | **1.73%** | [1.32, 2.27] |
| PCIe DMA, same set, K=2 | 95.0 | 99.5 | **4.50%** | [3.81, 5.30] |
| PCIe DMA, same set, K=4 | 95.0 | 99.5 | **0.97%** | [0.67, 1.38] |
| PCIe DMA, same set, K=8 | 95.0 | 99.5 | **1.07%** | [0.76, 1.50] |

- CPU trials: 3000 (hot 1500, cold 1500). DMA trials: 3000.
- CPU self-pollution: cold trials whose **post-CPU** DMA read is in the hit band: **100/100 = 100%**.
- DMA non-intrusiveness: cold trials still classified cold by CPU after K=8 DMA reads: **1500/1500 = 100%** cold (so 0% flipped).

Reference non-same-set numbers from `CPU_VS_DMA_ACCURACY.md`: CPU same-core 0.005%, PCIe DMA 0.17%.

Note: the K=2 DMA error rises because of integer median quantization: hot RTTs span 94–113 and cold 98–101, so the median of two samples can land exactly on 98, which the `<98` threshold classes as a miss. K=4/8 remove the artifact.

Key point: CPU timing's 0.005% non-same-set accuracy does **not** transfer to a same-set, eviction-set-constrained target. Under same-set pressure the CPU single-load error rises to ~2.6%; DMA at K=4/8 is ~1.0%/1.1%. CPU cannot average K samples without re-filling the target; DMA can.
