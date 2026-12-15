# Axes (graph) extraction for juxt: algorithm comparison

Goal: find the plot area of a figure image automatically, so juxt's `:add-graph`
(two clicks for the (0,0) and (1,1) corner) could be pre-filled.  A *graph* is the
rectangle between the two corners, as in `juxt/graphs.py`.

This folder is a development harness, not part of juxt.  It runs several
line-extraction algorithms on synthetic figures with exact ground truth (and on
real ones you annotate), and reports quality as tables and as overlay images.

## Run

```bash
S=dev/axes_extraction/axes_dev.py
python $S --list                                   # scenarios, which extractors are installed
python $S ~/data/juxt_axes_extraction/run1         # everything, 2 variants per scenario
python $S OUT --scenarios single grid subplots --repeats 5 --algos runs runs-ticks
python $S OUT --ink-thr 0.3                       # fixed contrast threshold, no faint-line retry
python $S OUT --neutral                            # find lines in unsaturated ink only
python $S --scenarios boxes subplots --repeats 1 --show   # browse in a window, no files (OUT optional)
python $S OUT --real ~/plots_annotated             # add your own annotated images
juxt "OUT/overlay/{scenario}_{variant}_{algo}.png" # flip through the results
```

`--show` opens one window with a panel per algorithm plus the truth; left/right (or a/d, n/p, space)
step through the images.  It needs a GUI matplotlib backend; with `OUT` given it also writes the files.

`OUT` gets `overlay/` (one PNG per image and algorithm, plus `_gt`), `results.csv`
(per image) and `summary.md` (the tables).  Overlay colours: green dashed = truth,
cyan = matched, red = false positive, orange dotted = missed graph, grey = hit on an
ignored frame (colorbar).  Overlays keep the image size, so flipping `algo` in juxt
compares the same pixels.

Needs numpy, matplotlib, Pillow.  `scipy` adds `morph`, `scikit-image` `hough`,
`opencv-python-headless` `lsd`, `pyyaml` the juxt annotation import
(`pip install -r requirements.txt`).  A missing package skips its extractor with a note.

## Algorithms

All extract **axis-aligned lines only (0 and 90 degrees)**, then share one assembly
step: a vertical line whose lower end meets the left end of a horizontal line is a
bottom-left corner; the far ends (or a closing top/right line) give the rectangle.
Positions are refined to sub-pixel from the ink profile across the line.

| name | line extraction | packages |
|---|---|---|
| `purepy` | `bytes.translate` threshold, one regex per row and column, strided slices | **none** (stdlib; numpy only turns the image into grey bytes at the boundary; no `--neutral`) |
| `runs` | longest runs of ink per row/column, thin runs in consecutive rows stacked | numpy |
| `morph` | binary opening with 1xL and Lx1 kernels, connected components | scipy |
| `hough` | probabilistic Hough restricted to theta = 0, 90, segments merged | scikit-image |
| `lsd` | OpenCV line segment detector, filtered to 0/90 degrees, edge pairs merged | opencv |

`NAME-ticks` additionally keeps a rectangle only if it carries tick marks: at least
`--min-ticks` thin dashes (stopping within a few px, so gridlines and table rows do
not count) beside the left or the bottom edge, on either side.  It removes legend
frames, text boxes and tables, the things that are rectangles but not graphs.
`purepy-ticks` does the same on `bytes` (strided slices and one regex), no numpy.

**Contrast levels.** A line counts as ink when it differs from the background by more than
a threshold.  Black spines are far above 0.3, but light grey ones are not (a `#cccbc2`
spine on `#fcfcfb` is 0.19).  By default the levels 0.3, 0.2, 0.12, 0.07 are tried from
strong to faint and the first level that yields a graph (after the tick filter for
`-ticks`) wins, so strong-line figures behave as before.  `--ink-thr X` fixes one level.

**Size limit.** Candidates smaller than `--min-frac` (default 1/6) of the image width or
height are dropped (`--min-frac 0` switches it off, `0.25` is the stricter setting).  On
the synthetic set 1/6 and 1/4 score the same, since every real graph is larger than 0.26
of the image side except the marginal histograms of `joint` (0.15, never found anyway);
the limit cuts false positives from 12 to 9 at no loss of recall.  An absolute floor
(`min_size`, 25 px) still applies.  Dense subplot grids (more than 4 per side) need a smaller value.

## Metrics

- Match: greedy by IoU >= 0.5.  Detections on an `ignore` frame (colorbars) count as neither hit nor false positive.
- `precision`, `recall`, `F1` over graphs; `FP` false positives.
- `hit1`/`hit2`: share of true graphs found with **all four edges** within 1 / 2 px.
- `med_err`/`p95_err`: edge position error in px over all matched edges.
- **Error floor.** matplotlib snaps spines to pixel centres, so the drawn line is up to
  ~1 px from the exact axes box that is used as truth (median error ~0.5 px even for
  a perfect detector).  A projecting cap also makes lines stick out half a line width
  past the corner; the assembly corrects for it.

## Scenarios (`scenarios.py`)

single, single-open (L-shaped spines), inward (ticks inside, all four sides), grid
(dense major+minor gridlines), subplots (2x2), faint (despined stacked panels, light grey spines and gridlines), touching (3 stacked axes sharing borders),
joint (scatter + marginal histograms), imshow-cbar (image filling the axes + colorbar),
clutter (axhline/axvline, steps, bars, big legend box, text box), boxes (graph next to
framed text/table, not graphs), dark (light lines on dark background), loglog (minor
ticks), inset (graph inside a graph), twin (twinx), lowres (50 dpi), hidpi (200 dpi,
thick lines), jpeg-noise (JPEG q=35 + noise).  `--repeats N` varies data and size.

## Your own images

Just look at what the algorithms find in an image (no annotation needed; detections
are drawn blue, nothing is scored):

```bash
python $S --image my_plot.png other.jpg folder_of_plots/ --show
```

`--image` takes files and folders (PNG, JPG, TIFF, BMP; transparent PNGs are flattened
onto white) and skips the synthetic scenarios.  `--real` takes the same but adds the
images to the synthetic ones.  With annotations (below) the images are scored as well.

Put images in a folder and annotate each one in one of two ways (pixel coordinates,
the centre of the first pixel is 0; juxt's scene coordinates are +0.5, handled for you):

1. `NAME.json` next to `NAME.png`: `{"graphs": [[l, t, r, b], ...], "ignore": [[l, t, r, b]]}`.
2. **With juxt itself**: open the folder in juxt, `:graph-share off`, mark each plot
   with `:add-graph` (two clicks, magnifier on), then `:graph-save FOLDER/annotations.graphs.yaml`.
   A set is matched to the image whose file name contains every value of its `coord`.
   (Needs juxt with `graphs.py`, branch `feat/graph-readout`.)

Images without annotation are run through all algorithms but not scored.

## Findings (synthetic, 3 variants per scenario (81 graphs), `--min-frac` 1/6, 2026-12-15)

| | precision | recall | F1 | hit2 | ms/img |
|---|---|---|---|---|---|
| `purepy` (stdlib) | 0.87 | 0.80 | 0.83 | 0.78 | 5 |
| **`purepy-ticks`** (stdlib) | 0.94 | 0.80 | **0.87** | 0.78 | 5 |
| `runs` | 0.88 | 0.78 | 0.82 | 0.78 | 21 |
| `runs-ticks` | 0.95 | 0.78 | 0.86 | 0.78 | 21 |
| `morph-ticks` | 0.95 | 0.78 | 0.86 | 0.78 | 28 |
| `hough-ticks` | 0.95 | 0.67 | 0.78 | 0.67 | 13 |
| `lsd-ticks` | 0.89 | 0.67 | 0.76 | 0.57 | 25 |

- The stdlib extractor is as accurate as the numpy one and 4x faster (no float ink map, the work is a few regexes on bytes).
- The simple run-based extraction matches morphology and beats Hough and LSD in
  recall and edge accuracy; LSD finds the most spurious segments (glyph edges,
  gridlines).  No packages needed for the winning family.
- The tick filter removes most false positives (FP 12 -> 3) without costing recall;
  it is what separates a graph from a framed text box or table.
- Hard cases, all methods: `touching` (stacked axes share a border, their left spines
  merge into one line, the whole stack comes out as one graph); `joint` (histogram
  bars touch the axis lines and merge with them).
- `--neutral` fixes filled content that touches the axes (`imshow-cbar` F1 0 -> 1,
  hit2 +4 points) but adds false positives from black text (FP 12 -> 26 before the
  tick filter).
- A tick exactly at the graph corner (for example a y tick at the axis bottom) makes a
  line run past the corner.  `assemble` lets a line overshoot by up to ~12 px when no
  other line crosses in between (so a gridline just above the real spine is not taken
  for it).  Found on a custom image; the synthetic set had no such case.
- Light grey spines (the `faint` scenario, modelled on a real despined two-panel time
  series figure) were missed by every extractor but LSD with the fixed 0.3 threshold;
  the contrast levels above fix that.
- Not yet covered: rotated or scanned figures, non-matplotlib styles (ggplot,
  Excel), axes without ticks, open-spine subplots with shared limits.  That is what
  real examples are for.

## Ideas to try next

- Split stacks at interior full-width lines when tick marks sit on both sides (`touching`).
- Treat filled bars separately (colour-aware line selection instead of the global `--neutral`).
- Use tick positions: spacing regularity as a score, and a tick-aligned snap of the corners.
- A tick-less fallback score (line length, closure, alignment with other graphs in the folder).
- Share one detection across a juxt pattern (all images of a template have the same layout).
