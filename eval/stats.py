"""Statistics used by the evaluation scripts. NumPy only.

- wilson(k, n): 95% interval for a proportion
- bootstrap_ci(values) / paired_bootstrap(a, b, groups): intervals that resample PRODUCTS (clusters), so repeated
  questions/orders for one product are not treated as independent samples
- sign_test(a, b): exact two-sided paired sign test
- precision_recall(tp, fp, fn)
- bradley_terry(pairs): pairwise preferences -> strengths (MM algorithm, Hunter 2004)
- fleiss_kappa(table), krippendorff_alpha_nominal(ratings)
- spearman(x, y)
- sus_score(answers): System Usability Scale (10 items, 1-5)
"""
import math
from collections import defaultdict
from typing import Iterable, Optional, Sequence

import numpy as np


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def _clusters(values: Sequence[float], groups: Optional[Sequence]) -> list[list[float]]:
    if groups is None:
        return [[v] for v in values]
    by = defaultdict(list)
    for v, g in zip(values, groups):
        by[g].append(v)
    return list(by.values())


def bootstrap_ci(values: Sequence[float], groups: Optional[Sequence] = None, n_boot: int = 5000,
                 seed: int = 0, stat=np.mean) -> dict:
    vals = np.asarray(values, dtype=float)
    if len(vals) == 0:
        return {"estimate": float("nan"), "low": float("nan"), "high": float("nan"), "n": 0}
    clusters = _clusters(vals, groups)
    rng = np.random.default_rng(seed)
    boots = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(clusters), len(clusters))
        boots.append(stat(np.concatenate([clusters[i] for i in pick])))
    lo, hi = np.percentile(boots, [2.5, 97.5])
    return {"estimate": float(stat(vals)), "low": float(lo), "high": float(hi), "n": len(vals),
            "clusters": len(clusters)}


def paired_bootstrap(a: Sequence[float], b: Sequence[float], groups: Optional[Sequence] = None,
                     n_boot: int = 5000, seed: int = 0) -> dict:
    """Difference mean(b - a) with a cluster bootstrap interval."""
    d = np.asarray(b, dtype=float) - np.asarray(a, dtype=float)
    out = bootstrap_ci(d, groups, n_boot, seed)
    return out


def sign_test(a: Sequence[float], b: Sequence[float]) -> dict:
    d = np.asarray(b, dtype=float) - np.asarray(a, dtype=float)
    pos, neg = int((d > 0).sum()), int((d < 0).sum())
    n = pos + neg
    if n == 0:
        return {"better": 0, "worse": 0, "ties": len(d), "p": 1.0}
    k = min(pos, neg)
    p = min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
    return {"better": pos, "worse": neg, "ties": int(len(d) - n), "p": p}


def precision_recall(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    f = 2 * p * r / (p + r) if p == p and r == r and p + r else float("nan")
    return {"precision": p, "recall": r, "f1": f, "tp": tp, "fp": fp, "fn": fn}


def bradley_terry(pairs: Iterable[tuple[str, str]], iters: int = 1000, tol: float = 1e-10) -> dict[str, float]:
    """pairs: (winner, loser). Returns strengths normalized to sum 1 (MM algorithm)."""
    wins = defaultdict(float)
    n = defaultdict(float)
    items = set()
    for w, l in pairs:
        wins[w] += 1
        n[frozenset((w, l))] += 1
        items |= {w, l}
    items = sorted(items)
    p = {i: 1.0 / len(items) for i in items}
    for _ in range(iters):
        new = {}
        for i in items:
            denom = sum(n[frozenset((i, j))] / (p[i] + p[j]) for j in items if j != i and n[frozenset((i, j))])
            new[i] = (wins[i] + 1e-9) / denom if denom else p[i]
        s = sum(new.values())
        new = {k: v / s for k, v in new.items()}
        if max(abs(new[k] - p[k]) for k in items) < tol:
            p = new
            break
        p = new
    return p


def fleiss_kappa(table: Sequence[Sequence[int]]) -> float:
    """table[i][j]: number of raters who put item i in category j (same number of raters per item)."""
    m = np.asarray(table, dtype=float)
    n_items, _ = m.shape
    r = m.sum(axis=1)
    if n_items == 0 or not np.all(r == r[0]) or r[0] < 2:
        return float("nan")
    r = r[0]
    p_j = m.sum(axis=0) / (n_items * r)
    P_i = ((m * m).sum(axis=1) - r) / (r * (r - 1))
    P_bar, P_e = P_i.mean(), (p_j ** 2).sum()
    return float((P_bar - P_e) / (1 - P_e)) if P_e < 1 else float("nan")


def krippendorff_alpha_nominal(ratings: dict[str, list]) -> float:
    """ratings: item -> list of labels (None = missing). Raters may differ per item."""
    pairs = defaultdict(float)
    for labels in ratings.values():
        vals = [v for v in labels if v is not None]
        m = len(vals)
        if m < 2:
            continue
        for i, a in enumerate(vals):
            for j, b in enumerate(vals):
                if i != j:
                    pairs[(a, b)] += 1 / (m - 1)
    total = sum(pairs.values())
    if total == 0:
        return float("nan")
    marg = defaultdict(float)
    for (a, _), w in pairs.items():
        marg[a] += w
    do = sum(w for (a, b), w in pairs.items() if a != b) / total
    de = sum(marg[a] * marg[b] for a in marg for b in marg if a != b) / (total * (total - 1))
    return float(1 - do / de) if de else float("nan")


def _rank(x: Sequence[float]) -> np.ndarray:
    x = np.asarray(x, dtype=float)
    order = x.argsort()
    ranks = np.empty(len(x))
    ranks[order] = np.arange(1, len(x) + 1)
    for v in np.unique(x):            # average ranks for ties
        idx = x == v
        ranks[idx] = ranks[idx].mean()
    return ranks


def spearman(x: Sequence[float], y: Sequence[float]) -> float:
    if len(x) < 3:
        return float("nan")
    rx, ry = _rank(x), _rank(y)
    return float(np.corrcoef(rx, ry)[0, 1])


def sus_score(answers: Sequence[int]) -> float:
    """10 answers on a 1-5 scale, standard SUS order (odd items positive, even items negative)."""
    if len(answers) != 10:
        raise ValueError("SUS needs 10 answers")
    s = sum((a - 1) if i % 2 == 0 else (5 - a) for i, a in enumerate(answers))
    return s * 2.5
