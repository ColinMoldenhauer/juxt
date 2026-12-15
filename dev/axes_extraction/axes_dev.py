#!/usr/bin/env python
"""Compare axes-detection algorithms on synthetic and annotated real figures.

    python axes_dev.py OUT                      # all scenarios, all algorithms available
    python axes_dev.py OUT --scenarios single grid subplots --repeats 3
    python axes_dev.py OUT --real ~/plots_annotated   # adds your own images (see scenarios.real)
    python axes_dev.py --list

Writes into OUT:
    overlay/{scenario}_{variant}_{algo}.png   ground truth and detections drawn on the image
    results.csv                               one row per image and algorithm
    summary.md                                the tables below (also printed)

The overlays are juxt-ready (same size per image; every file has three `_` fields,
values use `-`):
    juxt "OUT/overlay/{scenario}_{variant}_{algo}.png"
Colours: green dashed = ground truth, cyan = matched detection, red = false positive,
orange dotted = graph that was missed, grey = detection on an ignored frame (colorbar).
"""
from __future__ import annotations

import argparse
import csv
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
import detectors  # noqa: E402
import scenarios  # noqa: E402
from evaluate import match, summarise  # noqa: E402


def draw_overlay(case, algo, dets, res, path: Path):
    """The input image at native size with GT and detections on top."""
    H, W = case.rgb.shape[:2]
    fig = plt.figure(figsize=(W / 100, H / 100), dpi=100)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.imshow(case.rgb, interpolation="nearest")
    ax.axis("off")

    def box(r, **kw):
        ax.add_patch(plt.Rectangle((r[0], r[1]), r[2] - r[0], r[3] - r[1], fill=False, **kw))

    for g in case.ignore:
        box(g, ec="0.6", lw=1, ls=":")
    for i, g in enumerate(case.gt):
        box(g, ec="#f90" if res is not None and i in res.fn else "#2a2", lw=1.2, ls=":" if res is not None and i in res.fn else "--")
    if dets is not None:
        tp_d = {j for _, j in res.tp}
        for j, d in enumerate(dets):
            col = "c" if j in tp_d else "0.5" if j in res.ignored else "r"
            box(d.edges(), ec=col, lw=1.4)
            ax.plot([d.l, d.r], [d.b, d.t], "o", ms=3, color=col)
    if res is None:
        label = f"{algo}: {len(case.gt)} graphs"
    else:
        label = (f"{algo}: tp {len(res.tp)}/{res.n_gt}  fp {len(res.fp)}  "
                 f"err {np.median(res.errs):.2f}px  {res.ms:.0f}ms" if res.tp else
                 f"{algo}: tp 0/{res.n_gt}  fp {len(res.fp)}  {res.ms:.0f}ms")
    ax.text(4, 4, label, va="top", ha="left", fontsize=8, family="monospace",
            bbox=dict(fc="w", ec="0.5", alpha=0.85, pad=2))
    fig.savefig(path)
    plt.close(fig)


def fmt(v, spec=".2f"):
    return "-" if v != v else format(v, spec)


def table(rows: list[dict], cols: list[tuple[str, str, str]]) -> str:
    """Markdown table; *cols* are (key, header, format)."""
    head = "| " + " | ".join(h for _, h, _ in cols) + " |\n|" + "|".join("---" for _ in cols) + "|\n"
    body = "".join("| " + " | ".join(fmt(r[k], f) if isinstance(r[k], float) else str(r[k]) for k, _, f in cols) + " |\n"
                   for r in rows)
    return head + body


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", type=Path)
    ap.add_argument("--scenarios", nargs="+", metavar="NAME")
    ap.add_argument("--algos", nargs="+", metavar="NAME")
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--real", type=Path, metavar="DIR", help="folder of annotated real images")
    ap.add_argument("--no-synthetic", action="store_true")
    ap.add_argument("--no-refine", action="store_true", help="integer line positions, no sub-pixel refinement")
    ap.add_argument("--min-ticks", type=int, default=3)
    ap.add_argument("--min-frac", type=float, default=1 / 6, help="smallest graph side as share of the image side (0 = off)")
    ap.add_argument("--neutral", action="store_true", help="find lines in unsaturated ink only")
    ap.add_argument("--no-overlays", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)

    avail = detectors.available()
    if a.list or a.out is None:
        print("scenarios:", " ".join(scenarios.SCENARIOS))
        for name, ok in avail.items():
            dep = detectors.EXTRACTORS[name][1]
            print(f"extractor {name:6s} {'ok' if ok else 'MISSING ' + dep}")
        return 0 if a.list else 2
    algos = a.algos or detectors.algorithms()
    for name, ok in avail.items():
        if not ok and not a.algos:
            print(f"note: extractor {name} skipped, needs {detectors.EXTRACTORS[name][1]}")
    missing = [n for n in algos if not avail[n.removesuffix("-ticks")]]
    if missing:
        print(f"skipping (package missing): {' '.join(missing)}")
        algos = [n for n in algos if n not in missing]

    cases = [] if a.no_synthetic else scenarios.synthetic(a.scenarios, a.repeats, a.seed)
    if a.real:
        cases += scenarios.real(a.real)
    params = detectors.Params(refine=not a.no_refine, min_ticks=a.min_ticks, neutral=a.neutral, min_frac=a.min_frac)

    (a.out / "overlay").mkdir(parents=True, exist_ok=True)
    rows, per_algo, per_scen = [], {n: [] for n in algos}, {}
    for case in cases:
        if not a.no_overlays:
            draw_overlay(case, "gt", None, None, a.out / "overlay" / f"{case.name}_gt.png")
        if not case.gt:
            print(f"{case.name}: no ground truth, only drawn")
        for algo in algos:
            t0 = time.perf_counter()
            try:
                dets = detectors.detect(algo, case.rgb, params)
            except Exception as e:                              # a failing algorithm is a result
                print(f"{case.name} / {algo}: {type(e).__name__}: {e}")
                dets = []
            ms = (time.perf_counter() - t0) * 1000
            res = match(case.gt, case.ignore, [d.edges() for d in dets])
            res.ms = ms
            if case.gt:
                per_algo[algo].append(res)
                per_scen.setdefault((case.scenario, algo), []).append(res)
            rows.append({"scenario": case.scenario, "variant": case.variant, "algo": algo, "gt": res.n_gt,
                         "det": res.n_det, "tp": len(res.tp), "fp": len(res.fp), "fn": len(res.fn),
                         "med_err": float(np.median(res.errs)) if res.tp else float("nan"),
                         "max_err": float(res.errs.max()) if res.tp else float("nan"), "ms": ms})
            if not a.no_overlays:
                draw_overlay(case, algo, dets, res, a.out / "overlay" / f"{case.name}_{algo}.png")
        print(f"{case.name}: done", flush=True)

    with open(a.out / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    # overall per algorithm
    overall = [{"algo": n, **summarise(per_algo[n])} for n in algos if per_algo[n]]
    md = "## Per algorithm, all images\n\n"
    md += ("`hit1/hit2`: share of graphs found with all four edges within 1/2 px of the truth; "
           "`med_err`/`p95_err`: edge position error in px over all matched edges; "
           "precision counts false positives, recall misses.\n\n")
    md += table(overall, [("algo", "algorithm", ""), ("graphs", "graphs", ""), ("precision", "precision", ".2f"),
                          ("recall", "recall", ".2f"), ("f1", "F1", ".2f"), ("hit1", "hit1", ".2f"),
                          ("hit2", "hit2", ".2f"), ("med_err", "med_err", ".2f"), ("p95_err", "p95_err", ".2f"),
                          ("fp", "FP", ""), ("ms", "ms/img", ".0f")])
    # scenario x algorithm: F1 and hit2
    scen = list(dict.fromkeys(c.scenario for c in cases if c.gt))
    for key, title in (("f1", "F1 (detected graphs: precision and recall together)"),
                       ("hit2", "hit2 (found within 2 px on all four edges)")):
        md += f"\n## {title} by scenario\n\n| scenario | " + " | ".join(algos) + " |\n|---|" + "---|" * len(algos) + "\n"
        for s in scen:
            md += f"| {s} | " + " | ".join(
                fmt(summarise(per_scen[(s, n)])[key]) if (s, n) in per_scen else "-" for n in algos) + " |\n"
    (a.out / "summary.md").write_text(md)
    print("\n" + md)
    print(f"overlays: juxt \"{a.out}/overlay/{{scenario}}_{{variant}}_{{algo}}.png\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
