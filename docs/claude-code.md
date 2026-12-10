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

Both are typed inside Claude Code, which installs the skill for every session on that machine.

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

## Updates

The marketplace entry pins the plugin to a release tag, so the skill a session sees always describes a released juxt,
not whatever is on `main`. Two steps, both inside Claude Code:

```
/plugin marketplace update juxt     # refresh the catalog (git pull of this repo)
/plugin update juxt@juxt            # install what the catalog now pins; restart to apply
```

Nothing updates on its own, and the install stays on its content until you run those.

## Releasing (maintainers)

The plugin rides along with juxt's own releases: its version *is* the juxt version, so a user on juxt 1.10 gets the
skill that documents juxt 1.10. Three things have to agree - `version` in `.claude-plugin/plugin.json`, the `ref` the
marketplace entry pins, and the release tag - and `scripts/check_plugin_release.py` enforces that in CI, on every pull
request and on the tag push itself.

A release of version `X.Y.Z` is therefore:

1. In one commit on `main`: set `version` to `X.Y.Z` in `.claude-plugin/plugin.json` and the entry's `source.ref` to
   `vX.Y.Z` in `.claude-plugin/marketplace.json`.
2. Tag *that* commit `vX.Y.Z` and push the tag. The existing workflows publish to PyPI and build the binaries; the pin
   now resolves, because the tag contains it.

The pin pointing at its own tag is what makes the ordering work: the catalog on `main` names a tag whose content
carries the same numbers. Skill edits between releases sit on `main` without reaching anyone, which is the point - the
skill cannot start describing flags the released juxt does not have.

`claude plugin validate .` checks both manifests locally and is worth running before step 2.

## Using it without installing the plugin

The skill is a single Markdown file, so it can also be dropped in by hand. Copy or symlink it into your personal skills
directory:

```bash
git clone https://github.com/ColinMoldenhauer/juxt ~/src/juxt
ln -s ~/src/juxt/skills/juxt ~/.claude/skills/juxt
```

A symlink keeps it current with `git pull`, which means it follows `main` rather than the released pin. For a single project, `.claude/skills/juxt` inside that repository works the
same way, but note that a project-scoped skill only applies while working in that repository.
