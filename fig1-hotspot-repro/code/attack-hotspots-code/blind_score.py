#!/usr/bin/env python3
"""Score blind predictions against the sealed key.

predictions file: JSON  {"<anon id>": {"coarse": "...", "fine": "..."}}
"""
import argparse, csv, json
from collections import Counter, defaultdict

COARSE_OF = {
    'tcache': 'heap_target', 'unlink': 'heap_target', 'spirit': 'heap_target',
    'largebin': 'heap_target', 'h_tcache': 'heap_target',
    'fastbin': 'calloc_path', 'h_fastbin': 'calloc_path',
    'stack01': 'stack', 'stack02': 'stack', 'overflow1': 'stack',
    'idle': 'idle', 'busy': 'idle',
    'benign': 'malloc', 'benign_fb': 'calloc_path', 'busy_mmap': 'heap_target',
}
FINE_OF = {
    'tcache': 'tcache', 'h_tcache': 'tcache',
    'fastbin': 'fastbin', 'h_fastbin': 'fastbin',
    'unlink': 'unlink', 'spirit': 'spirit', 'largebin': 'largebin',
    'stack01': 'stack', 'stack02': 'stack', 'overflow1': 'stack',
    'idle': 'idle', 'busy': 'idle',
    'benign': 'benign', 'benign_fb': 'benign_fb',
    'busy_mmap': 'mmap_pool',
}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('predictions')
    ap.add_argument('--key', default='/tmp/opencode/blind/KEY.csv')
    args = ap.parse_args()

    key = {r['id']: r for r in csv.DictReader(open(args.key))}
    pred = json.load(open(args.predictions))

    rows = []
    for rid, k in key.items():
        p = pred.get(rid, {})
        rows.append((rid, k['case'], COARSE_OF.get(k['case'], '?'), p.get('coarse', 'missing'),
                     FINE_OF.get(k['case'], '?'), p.get('fine', 'missing')))

    nc = sum(1 for r in rows if r[2] == r[3])
    nf = sum(1 for r in rows if r[4] == r[5])
    print(f'coarse accuracy: {nc}/{len(rows)} = {100*nc/len(rows):.1f}%')
    print(f'fine   accuracy: {nf}/{len(rows)} = {100*nf/len(rows):.1f}%')
    print()

    print('per-run:')
    print(f'{"id":18s} {"truth_case":11s} {"truth_coarse":12s} {"pred_coarse":12s} {"ok":3s} {"truth_fine":11s} {"pred_fine":11s}')
    for r in sorted(rows):
        print(f'{r[0]:18s} {r[1]:11s} {r[2]:12s} {r[3]:12s} '
              f'{"Y" if r[2]==r[3] else "n":3s} {r[4]:11s} {r[5]:11s}')

    print()
    labs = ['heap_target', 'calloc_path', 'stack', 'idle', 'malloc', 'unknown', 'missing']
    labs = [l for l in labs if any(r[2] == l or r[3] == l for r in rows)]
    M = Counter((r[2], r[3]) for r in rows)
    print('coarse confusion (true x pred):')
    print('true\\pred'.ljust(13) + ''.join(l.ljust(13) for l in labs))
    for t in labs:
        if not any(r[2] == t for r in rows):
            continue
        print(t.ljust(13) + ''.join(str(M.get((t, p), 0)).ljust(13) for p in labs))

    print()
    print('per-class recall (coarse):')
    tot, hit = Counter(), Counter()
    for r in rows:
        tot[r[2]] += 1; hit[r[2]] += (r[2] == r[3])
    for t in sorted(tot):
        print(f'  {t:12s} {hit[t]}/{tot[t]}')

    print()
    unseen = [r for r in rows if r[1] in ('h_tcache', 'h_fastbin')]
    if unseen:
        u = sum(1 for r in unseen if r[2] == r[3])
        print(f'unseen-binary recall: {u}/{len(unseen)}')
    pair = [r for r in rows if r[1] in ('h_fastbin', 'benign_fb')]
    if pair:
        ok = sum(1 for r in pair if r[2] == r[3])
        print(f'lookalike pair (h_fastbin vs benign_fb): {ok}/{len(pair)}')

if __name__ == '__main__':
    main()
