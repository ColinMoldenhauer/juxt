---
name: juxt
description: Use when designing experiments with varying parameters (sensors, models, dates, settings) or when writing/reviewing code that saves comparison plots. Checks that output plot filenames and layout are compatible with `juxt` (a keyboard-driven image hypercube viewer) and suggests the right `juxt` call to compare the results.
---

# juxt

`juxt` is a desktop tool (PySide6) for flipping through congruent images across several parameter axes with single
keypresses, to spot visual differences fast. Docs: <https://juxt.readthedocs.io>, source:
<https://github.com/ColinMoldenhauer/juxt>. `juxt --help` lists every flag of the installed version; the sections below
only cover what matters when designing a sweep.

The whole idea: one image per combination of parameter values, same plot type, same axes/limits/colorbar, so that
flipping between them highlights only the effect of the parameter.

## When to use this skill

- The user plans a parameter sweep (models, sensors, dates, thresholds, resolutions, ...) whose outputs are plots.
- You write or review plot-saving code for such experiments.
- The user asks how to compare many result plots.

## Making plots juxt-compatible

juxt derives axes from file paths, so the filename/directory layout IS the interface:

1. **One image file per parameter combination**, in a raster format: `.png` (preferred), `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.bmp`, `.gif`, `.webp`. No SVG/PDF.
2. **Encode every varied parameter in the path**, either in the filename (`{sensor}_{model}_{date}.png`) or as directory levels (`{run}/{sensor}/{date}.png`). Directory auto-detection splits on `_` and `/`; any position with more than one distinct value becomes an axis.
3. **Consistent structure**: every file has the same number of `_`-separated tokens, in the same order. Do not put `_` inside a parameter value (`wang_schmugge`, `park_2019`) when files are auto-detected, because it splits into extra anonymous axes. Use `-` inside values (`wang-schmugge`), or an explicit template (below) which only splits on the placeholders.
4. **Congruent images**: identical figure size and dpi, identical axis limits, identical colorbar range and colormap across the sweep (fix `vmin`/`vmax` globally, do not autoscale per image), identical layout (`bbox_inches` is fine if consistent, but avoid `tight` cropping that changes size per image because of varying title/label lengths). Without this, flipping shows layout jitter instead of the effect.
5. **Stable, sortable values**: ISO dates (`2024-03-15` or `20240315`) sort correctly. Zero-pad numbers (`res_005`, not `res_5`) when order matters.
6. **No stray files** (thumbnails, other plot types) mixed into the same folder, or they become spurious axis values. One folder (or one `{plot}` axis) per plot type.
7. **Write plots to disk as they are produced**: juxt watches local directories and updates automatically (`--no-watch` to disable), so it can be opened while a sweep is still running.

## Suggesting the call

Pick the form that matches the layout. Quote templates so the shell does not expand braces or `*`.

```bash
juxt /path/to/plots/                          # auto-detect axes from filenames; prompts to name axes
juxt -a /path/to/plots/                       # skip the naming prompt (axes get anonymous names)
juxt "plots/{sensor}_{model}_{date}.png"      # explicit template, named axes (preferred, robust)
juxt "plots/*.png"                            # wildcard, recurses into subdirs
juxt "{root}/*.png" --root run1 run2          # pool the same plots from several run folders; run is an axis
juxt "{root}/{**plot}.png" --root run1 run2   # one named axis for an arbitrarily nested subtree
juxt host:/abs/path/{sensor}_{date}.png       # remote over SSH (needs juxt[ssh]; images are cached locally)
juxt "a/{band}_{date}.png" "b/{band}.png"     # several templates, axes merged (see below)
```

## Several templates in one call

Plot types that vary over *different* parameters cannot share one template (a fixed number of `_`-tokens meeting
filenames with other ones smears values across the axes). Pass one template per plot type instead: each is matched on
its own and the axes found are merged into one space, with an extra axis (`template`, or `--template-axis NAME`)
selecting between them. Use this whenever a run produces several plot types that share some axes but not all.

```bash
juxt "out/snapshot/{date}/{pol}/{band}_{overpass}.png" \
     "out/median/{band}_{overpass}.png" \
     "out/corr/{metric}/{band}_{overpass}.png"
```

- Template labels come from the path segments that tell them apart (`snapshot`, `median`, `corr`); a template with
  nothing literal of its own is labelled by position (`template_1`).
- An axis the current template has no placeholder for is **inert**, not missing: every position along it resolves to
  that template's one image (dimmed in sidebar/status bar). A combination the template does have the axis for but no
  file for is still a MISSING gap.
- A template with no placeholder at all is a single fixed image (legend, colorbar, overview) and adds no axis.
- Pins apply to each template that has the placeholder (`--band L` narrows all three, `--metric pearson` only `corr`);
  pinning a placeholder no template has is an error.
- All PATHs must be templates on the same host: a directory, a YAML config or a `*` wildcard cannot be one of several.
- `--list-axes` prints the resolved templates and their merged axes, which is how to check a multi-template call. In
  YAML the same thing is a `templates:` mapping, and `--save` writes it back.

## Useful flags

- `--NAME VALUE [...]`: pin a placeholder to a subset of the values on disk (`--sensor SMAP SMOS`), in the order given. A pinned value may contain `/`, so unrelated trees can be made into one axis. Use `--pin NAME VALUE [...]` instead when the placeholder is named like a juxt option (`{name}`, `{grid}`, `{save}`), otherwise the option keeps its own meaning.
- `--list-axes`: run discovery only and print the resolved template plus every axis with its values, then exit. Needs no display and never asks for axis names, so this is the call to suggest for checking a template before opening the GUI. Single-value axes are listed too (`--squeeze` does not apply).
- `--subset-interactive`: after discovery, tick the values to load in a picker before any image is read. Combines with pins, and `--squeeze`/`--save` see the picked values.
- `--cached`: reopen a remote `PATH` from the local SSH cache without connecting (`--cache-dir` prints where that is). Only what was downloaded is there, so a narrowed session caches only its own files.
- `--squeeze`: drop axes with a single value.
- `--save PATH`: write the resolved config to a YAML, so the call can be repeated.

Leave the cosmetic flags out of a suggested call unless the user asks for that specific thing: `--axis-h NAME` / `--axis-v NAME` (bind the left/right and up/down arrows to given axes), `--name NAME` (window title), `--grid AXIS` (show an axis side by side instead of flipping). The defaults are fine.

Keys inside juxt: arrows navigate axes, a letter steps +1 on the axis it is bound to (Shift = -1), `Space` toggles between two positions, `1`-`9` jumps to the Nth value, `:` opens command mode. A YAML config with a `keys:` block can pin letters to axes.

## What to do

1. When a sweep is being designed: say which parameters become axes, propose the filename template that encodes them, and propose the matching `juxt` call. If the sweep produces several plot types with differing parameters, propose one template per plot type in a single call rather than one call per type.
2. When reviewing plotting code: check the points above (raster format, parameters in path, no `_` inside values, fixed color limits and figure size) and point out violations with concrete fixes.
3. When the output folder already exists: `ls` a few files and derive the template instead of guessing.
4. Do not launch the GUI yourself (it needs a display); give the user the command.
