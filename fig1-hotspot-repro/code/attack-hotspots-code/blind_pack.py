#!/usr/bin/env python3
"""Pack blind-test runs into anonymised feature files + a sealed key.

Reads   : upload/data/blind1_<case>_<rep>.csv
Writes  : blind/anon_<id>.json   (features only, no case name)
          blind/anon_table.csv   (the same features, one row per run, sorted by id)
          blind/KEY.csv          (id -> case ; DO NOT show this before scoring)

Feature extraction is identical to analyze_clean6.py:
  per-round cold-line median baseline, delta >= 5 cycles, window 2.25-4.5 s.
"""
import argparse, csv, json, random, secrets, statistics
from pathlib import Path

DELTA = 5
T0, T1 = 2.25, 4.50

GROUPS = {
    'alloc':  ('malloc', 'free', 'int_malloc', 'int_free'),
    'text':   ('bin_text',),          # executable page of the target binary
    'binall': ('bin',),               # includes bin_text* and workload-exported bin0
    'heap':   ('chunk',),
    'target': ('target',),            # out-of-heap destination
    'cold':   ('coldbuf', 'cold_'),
}

def hr(samples, prefixes, lo=T0, hi=T1):
    v = [s for s in samples if lo <= s[0] < hi and any(s[1].startswith(p) for p in prefixes)]
    return (sum(1 for x in v if x[2]) / len(v)) if v else 0.0

def nrows(samples, prefixes):
    return sum(1 for s in samples if any(s[1].startswith(p) for p in prefixes))

def load(path):
    rows = list(csv.DictReader(open(path)))
    br, rt = {}, {}
    for r in rows:
        k = int(r['round'])
        rt[k] = float(r['time'])
        br.setdefault(k, []).append((r['label'], r['class'], int(r['rtt'])))
    S = []
    for k, s in br.items():
        base = statistics.median([x[2] for x in s if x[1].startswith('cold')])
        for label, cls, rtt in s:
            S.append((rt[k], label, (base - rtt) >= DELTA))
    return S

def features(path):
    S = load(path)
    f = {g: hr(S, pre) for g, pre in GROUPS.items()}
    f['n_target_probes'] = nrows(S, GROUPS['target'])
    f['n_rows'] = len(S)
    return f

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--raw', default='/home/riscv/paper/20250916-dma/upload/data')
    ap.add_argument('--prefix', default='blind1')
    ap.add_argument('--out', default='/tmp/opencode/blind')
    ap.add_argument('--seed', default=None)
    args = ap.parse_args()

    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    for p in out.glob('*'):
        p.unlink()

    files = sorted(Path(args.raw).glob(f'{args.prefix}_[a-z0-9_]*_[0-9]*.csv'))
    if not files:
        raise SystemExit('no raw files')

    items = []
    for p in files:
        stem = p.stem[len(args.prefix) + 1:]
        case, _, rep = stem.rpartition('_')
        items.append((case, rep, features(p)))

    rng = random.Random(args.seed or secrets.token_hex(8))
    rng.shuffle(items)

    key_rows, table = [], []
    for i, (case, rep, f) in enumerate(items):
        anon = f'run-{i:02d}-{secrets.token_hex(3)}'
        doc = {'id': anon, 'features': {k: round(v, 4) for k, v in f.items()}}
        (out / f'anon_{anon}.json').write_text(json.dumps(doc, indent=1))
        table.append(doc)
        key_rows.append({'id': anon, 'case': case, 'rep': rep})

    cols = ['alloc', 'text', 'binall', 'heap', 'target', 'cold', 'n_target_probes', 'n_rows']
    with open(out / 'anon_table.csv', 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow(['id'] + cols)
        for d in table:
            w.writerow([d['id']] + [d['features'][c] for c in cols])
    with open(out / 'KEY.csv', 'w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=['id', 'case', 'rep'])
        w.writeheader(); w.writerows(key_rows)

    print(f'packed {len(items)} runs -> {out}')
    print(f'cases seen: {len(set(k["case"] for k in key_rows))}')

if __name__ == '__main__':
    main()
