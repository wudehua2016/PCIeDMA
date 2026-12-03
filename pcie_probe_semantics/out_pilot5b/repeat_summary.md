# Repeated-read probe summary

- trials: 5
- valid H trials: 5
- invalid H trials: 0
- verdict: **no_allocation_evidence**

| class | all trials | valid trials |
|---|---:|---:|
| all_miss | 5 | 5 |
| first_miss_later_hit | 0 | 0 |
| all_hit | 0 | 0 |
| mixed | 0 | 0 |
| invalid_h | 0 | 0 |
| no_c_data | 0 | 0 |

- consistent cold: 100.0%
- allocation evidence: 0.0%
- all-hit (invalid cold baseline): 0.0%

## Per-trial

| trial | class | H last | C first | C later hits | C RTTs |
|---:|---|---:|---:|---:|---|
| 1 | all_miss | 94 | 100 | 0 | [100, 100, 101, 101, 101, 103, 100, 103, 101, 100] |
| 2 | all_miss | 96 | 100 | 0 | [100, 102, 100, 102, 101, 103, 101, 103, 101, 103] |
| 3 | all_miss | 94 | 101 | 0 | [101, 103, 102, 101, 100, 101, 100, 112, 101, 102] |
| 4 | all_miss | 94 | 101 | 0 | [101, 103, 101, 102, 100, 101, 100, 101, 101, 100] |
| 5 | all_miss | 95 | 101 | 0 | [101, 101, 101, 102, 101, 102, 100, 100, 100, 103] |
