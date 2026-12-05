#!/usr/bin/env python3
"""Train on the OLD clean data (timeseries3/6) and predict the FRESH blind runs.

The point: the rules/tree never see blind1.  blind1 also contains two binaries
that were never used when the features were designed (w_tcache, w_fastbin).
"""
import csv, json, sys
from pathlib import Path

import numpy as np

sys.path.insert(0, '/tmp/opencode')
from blind_pack import features, GROUPS   # same feature extraction as the packer

DATA = Path('/home/riscv/paper/20250916-dma/upload/data')
OUT = Path('/tmp/opencode/blind')

COARSE = {
    'tcache': 'heap_target', 'unlink': 'heap_target', 'spirit': 'heap_target',
    'largebin': 'heap_target', 'fastbin': 'calloc_path',
    'stack01': 'stack', 'stack02': 'stack', 'overflow1': 'stack',
    'idle': 'idle', 'busy': 'idle', 'benign': 'malloc',
    'benign_fb': 'calloc_path', 'busy_mmap': 'heap_target',
}

def old_runs(prefixes=('timeseries3', 'timeseries6')):
    X, y, names = [], [], []
    for pre in prefixes:
        for p in sorted(DATA.glob(f'{pre}_[a-z0-9_]*_[0-9]*.csv')):
            stem = p.stem[len(pre) + 1:]
            case, _, _rep = stem.rpartition('_')
            if case not in COARSE:
                continue
            f = features(p)
            X.append([f['alloc'], f['text'], f['heap'], f['target'], f['cold']])
            y.append(COARSE[case])
            names.append(f'{pre}:{stem}')
    return np.array(X), np.array(y), names

# ---------------- minimal CART ----------------
class Node:
    __slots__ = ('feat', 'thr', 'left', 'right', 'value')

    def __init__(self):
        self.feat = None
        self.thr = None
        self.left = None
        self.right = None
        self.value = None

def gini(y):
    if len(y) == 0:
        return 0.0
    _, c = np.unique(y, return_counts=True)
    p = c / len(y)
    return 1.0 - float((p ** 2).sum())

def build(X, y, depth, max_depth, min_leaf):
    n = Node()
    vals, cnt = np.unique(y, return_counts=True)
    n.value = str(vals[cnt.argmax()])
    if depth >= max_depth or len(y) < 2 * min_leaf or len(vals) == 1:
        return n
    best = (None, None, 1e9)
    for j in range(X.shape[1]):
        cand = np.unique(X[:, j])
        if len(cand) < 2:
            continue
        thrs = (cand[:-1] + cand[1:]) / 2
        for t in thrs:
            m = X[:, j] <= t
            if m.sum() < min_leaf or (~m).sum() < min_leaf:
                continue
            g = (m.sum() * gini(y[m]) + (~m).sum() * gini(y[~m])) / len(y)
            if g < best[2] - 1e-12:
                best = (j, t, g)
    j, t, _ = best
    if j is None:
        return n
    m = X[:, j] <= t
    n.feat, n.thr = j, float(t)
    n.left = build(X[m], y[m], depth + 1, max_depth, min_leaf)
    n.right = build(X[~m], y[~m], depth + 1, max_depth, min_leaf)
    return n

def predict_one(n, x):
    while n.feat is not None:
        n = n.left if x[n.feat] <= n.thr else n.right
    return n.value

def rules(f, use_target=True):
    a, t, h, tg, _ = f
    if use_target and tg > 0.08:
        return 'heap_target'
    if a <= 0.362:
        return 'idle' if t <= 0.01 else 'stack'
    return 'calloc_path' if t <= 0.236 else 'malloc'

def main():
    Xtr, ytr, names = old_runs()
    print(f'training runs: {len(ytr)} from {len(set(n.split(":")[0] for n in names))} prefixes')
    for lab in sorted(set(ytr)):
        print(f'  {lab:12s} {int((ytr == lab).sum())}')

    blind = list(csv.DictReader(open(OUT / 'anon_table.csv')))
    cols = ['alloc', 'text', 'heap', 'target', 'cold']
    Xb = np.array([[float(r[c]) for c in cols] for r in blind])
    ids = [r['id'] for r in blind]

    for tag, depth, use_tgt in (('tree', 4, True), ('tree_notarget', 4, False),
                                ('rule', None, True), ('rule_notarget', None, False)):
        if tag.startswith('tree'):
            j_drop = 3 if not use_tgt else None
            Xtr2 = np.delete(Xtr, j_drop, axis=1) if j_drop is not None else Xtr
            Xb2 = np.delete(Xb, j_drop, axis=1) if j_drop is not None else Xb
            tr = build(Xtr2, ytr, 0, depth, 4)
            preds = [predict_one(tr, x) for x in Xb2]
        else:
            preds = [rules(tuple(x), use_tgt) for x in Xb]
        doc = {i: {'coarse': p} for i, p in zip(ids, preds)}
        (OUT / f'pred_{tag}.json').write_text(json.dumps(doc, indent=1))
        from collections import Counter
        print(f'\n{tag}: {Counter(preds)}')

    # single-run views for manual blind judging
    print('\nblind feature table (id, alloc, text, heap, target, cold):')
    for r in blind:
        print(f"  {r['id']:18s} {float(r['alloc']):.3f} {float(r['text']):.3f} "
              f"{float(r['heap']):.3f} {float(r['target']):.3f} {float(r['cold']):.4f}")

if __name__ == '__main__':
    main()
