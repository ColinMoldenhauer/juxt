"""Match detections to ground truth and compute the quality numbers."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


def iou(a, b) -> float:
    """Intersection over union of two (l, t, r, b) rectangles."""
    iw = min(a[2], b[2]) - max(a[0], b[0])
    ih = min(a[3], b[3]) - max(a[1], b[1])
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


@dataclass
class Result:
    n_gt: int
    n_det: int
    tp: list[tuple[int, int]] = field(default_factory=list)   # (gt index, detection index)
    fp: list[int] = field(default_factory=list)                # detections that are no graph
    fn: list[int] = field(default_factory=list)                # graphs not found
    ignored: list[int] = field(default_factory=list)           # detections on an `ignore` frame
    edge_err: list[tuple[float, float, float, float]] = field(default_factory=list)  # |l|, |t|, |r|, |b| per tp
    ms: float = 0.0

    @property
    def errs(self) -> np.ndarray:
        return np.array(self.edge_err).ravel() if self.edge_err else np.array([])

    def hits(self, tol: float) -> int:
        """Graphs found with all four edges within *tol* pixels."""
        return sum(max(e) <= tol for e in self.edge_err)


def match(gt, ignore, det, iou_thr: float = 0.5, ignore_thr: float = 0.3) -> Result:
    """Greedy one-to-one matching by IoU; leftovers are FP (or ignored), FN."""
    res = Result(len(gt), len(det))
    pairs = sorted(((iou(g, d), i, j) for i, g in enumerate(gt) for j, d in enumerate(det)), reverse=True)
    used_g, used_d = set(), set()
    for v, i, j in pairs:
        if v < iou_thr:
            break
        if i in used_g or j in used_d:
            continue
        used_g.add(i), used_d.add(j)
        res.tp.append((i, j))
        res.edge_err.append(tuple(abs(a - b) for a, b in zip(det[j], gt[i])))
    res.fn = [i for i in range(len(gt)) if i not in used_g]
    for j in range(len(det)):
        if j in used_d:
            continue
        (res.ignored if any(iou(det[j], g) >= ignore_thr for g in ignore) else res.fp).append(j)
    return res


def summarise(results: list[Result], tols=(1.0, 2.0)) -> dict:
    """Aggregate the per-image results of one algorithm."""
    tp = sum(len(r.tp) for r in results)
    fp = sum(len(r.fp) for r in results)
    fn = sum(len(r.fn) for r in results)
    n_gt = sum(r.n_gt for r in results)
    errs = np.concatenate([r.errs for r in results]) if results else np.array([])
    prec = tp / (tp + fp) if tp + fp else float("nan")      # nothing detected: undefined
    rec = tp / n_gt if n_gt else float("nan")
    out = {
        "images": len(results), "graphs": n_gt, "tp": tp, "fp": fp, "fn": fn,
        "precision": prec, "recall": rec,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else float("nan"),
        "med_err": float(np.median(errs)) if errs.size else float("nan"),
        "p95_err": float(np.percentile(errs, 95)) if errs.size else float("nan"),
        "ms": float(np.mean([r.ms for r in results])) if results else float("nan"),
    }
    for t in tols:
        out[f"hit{t:g}"] = sum(r.hits(t) for r in results) / n_gt if n_gt else float("nan")
    return out
