# Claude Code plugin

This repository ships a [Claude Code](https://claude.com/claude-code) plugin: one
[skill](https://docs.claude.com/en/docs/claude-code/skills) that teaches the agent how juxt reads a directory of plots,
so that the code it writes for a parameter sweep produces files juxt can actually navigate, and so that it hands you
the matching `juxt` call afterwards.

## Install

The repository is its own plugin marketplace, so two commands are enough:

```
/plugin marketplace add ColinMoldenhauer/juxt
/plugin install juxt@juxt
```

Both are typed inside Claude Code. `/plugin marketplace update juxt` pulls later versions of the skill.

## What it changes

The skill activates on its own when a session is about to write or review plot-saving code for a sweep, or when you ask
how to compare a folder of result plots. It then

- names the parameters that should become axes and proposes a filename template that encodes them
  (`{sensor}_{model}_{date}.png`, or directory levels),
- insists on the things that make flipping useful: a raster format, one file per combination, no `_` inside a value,
  and above all congruent figures (same size and dpi, same axis limits, same `vmin`/`vmax` and colormap across the
  sweep),
- proposes the `juxt` call for the layout it just designed, including
  [several templates](configuration.md#several-templates-for-plot-types-with-different-axes) in one call when the run
  produces plot types with different axes, and `--list-axes` to check it without a display.

It does not launch the GUI: an agent has no display, so the command is printed for you to run.

## Using it without installing the plugin

The skill is a single Markdown file, so it can also be dropped in by hand. Copy or symlink it into your personal skills
directory:

```bash
git clone https://github.com/ColinMoldenhauer/juxt ~/src/juxt
ln -s ~/src/juxt/skills/juxt ~/.claude/skills/juxt
```

A symlink keeps it current with `git pull`. For a single project, `.claude/skills/juxt` inside that repository works the
same way, but note that a project-scoped skill only applies while working in that repository.
