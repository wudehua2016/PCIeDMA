# DMA address gate - round 003 evidence table

- generated: 2026-12-04T02:07:18-05:00
- holder pid: 428439
- holder starttime: 16557508
- boot id: `e3aec935-5bac-431a-a3ce-f9a1f6b8826d`
- iomem source: `/proc/iomem (direct read)`
- image: `/mnt/hugetlbfs/evset.img` (size 134217728 bytes, base 0x7fe04d200000)
- target: `/home/riscv/nanoBench/reload_refresh/libT.so` cT[1350] (re-resolved this run)
- eviction offsets: `/tmp/opencode/evset_r005.txt`
- decision: **ACCEPT** (21/21 accepted)
- DMA reads performed by this tool: **0**

## Target

| role | va | present | pfn | pa | set | iomem System RAM hit | decision |
|---|---|---|---|---|---|---|---|
| target | `0x7fe0556b8518` | 1 | `0x1772c9` | `0x1772c9518` | 596 | `0x100000000-0x187fffffff : System RAM` | **ACCEPT** |

## 20 eviction lines (offset inside evset0.img)

| # | offset | va | present | pfn | pa | set | iomem System RAM hit | PMU slice | decision |
|---|---|---|---|---|---|---|---|---|---|
| 0 | `0x75a9500` | `0x7fe0547a9500` | 1 | `0xecf7a9` | `0xecf7a9500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 1 | `0x71e9500` | `0x7fe0543e9500` | 1 | `0xecfbe9` | `0xecfbe9500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 2 | `0xa09500` | `0x7fe04dc09500` | 1 | `0x43c409` | `0x43c409500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 3 | `0x7b09500` | `0x7fe054d09500` | 1 | `0xecf109` | `0xecf109500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 4 | `0x1d29500` | `0x7fe04ef29500` | 1 | `0x443729` | `0x443729500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 5 | `0x3bc9500` | `0x7fe050dc9500` | 1 | `0x43e3c9` | `0x43e3c9500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 6 | `0x869500` | `0x7fe04da69500` | 1 | `0x43c669` | `0x43c669500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 7 | `0x7e49500` | `0x7fe055049500` | 1 | `0xecec49` | `0xecec49500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 8 | `0xe9500` | `0x7fe04d2e9500` | 1 | `0x43cee9` | `0x43cee9500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 9 | `0x1949500` | `0x7fe04eb49500` | 1 | `0x444349` | `0x444349500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 10 | `0x6949500` | `0x7fe053b49500` | 1 | `0xed0349` | `0xed0349500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 11 | `0x2f89500` | `0x7fe050189500` | 1 | `0x402189` | `0x402189500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 12 | `0x649500` | `0x7fe04d849500` | 1 | `0x43c849` | `0x43c849500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 13 | `0x35a9500` | `0x7fe0507a9500` | 1 | `0x40b7a9` | `0x40b7a9500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 14 | `0x18e9500` | `0x7fe04eae9500` | 1 | `0x4442e9` | `0x4442e9500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 15 | `0x21a9500` | `0x7fe04f3a9500` | 1 | `0x43bfa9` | `0x43bfa9500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 16 | `0x2789500` | `0x7fe04f989500` | 1 | `0x443189` | `0x443189500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 17 | `0x4a49500` | `0x7fe051c49500` | 1 | `0xed2049` | `0xed2049500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 18 | `0x1669500` | `0x7fe04e869500` | 1 | `0x441869` | `0x441869500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |
| 19 | `0x5489500` | `0x7fe052689500` | 1 | `0xed1689` | `0xed1689500` | 596 | `0x100000000-0x187fffffff : System RAM` | (see pmu csv) | **ACCEPT** |

## System RAM ranges used by the gate

```
0x1000-0x9ffff : System RAM
0x100000-0x6ce06017 : System RAM
0x6ce06018-0x6ce15257 : System RAM
0x6ce15258-0x7942bfff : System RAM
0x7a194000-0x7a414fff : System RAM
0x7b586000-0x7b586fff : System RAM
0x7b60d000-0x7bffffff : System RAM
0x100000000-0x187fffffff : System RAM
```
