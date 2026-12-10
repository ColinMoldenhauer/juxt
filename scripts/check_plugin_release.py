"""Check that the Claude Code plugin version, the marketplace pin and the tag agree.

    python scripts/check_plugin_release.py

The marketplace entry pins the plugin to a release tag, so three numbers have to
say the same thing: `version` in .claude-plugin/plugin.json, the `ref` the
marketplace entry pins, and - when this runs on a tag push - the tag itself.
A release that forgets one of them either ships the previous skill or points at a
tag that does not exist yet, and the install fails for everyone.

Exits non-zero with a message naming what disagrees.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    plugin = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text())

    version = plugin["version"]
    entries = [p for p in market["plugins"] if p["name"] == plugin["name"]]
    if not entries:
        print(f"marketplace.json lists no plugin named {plugin['name']!r}")
        return 1

    source = entries[0]["source"]
    if not isinstance(source, dict) or "ref" not in source:
        print("the marketplace entry is not pinned to a release tag (no source.ref)")
        return 1

    problems = []
    if source["ref"] != f"v{version}":
        problems.append(
            f"plugin.json version {version} wants the pin v{version}, "
            f"but marketplace.json pins {source['ref']}"
        )

    # On a tag push the tag is the release, so it has to be the pinned one.
    if os.environ.get("GITHUB_REF_TYPE") == "tag":
        tag = os.environ["GITHUB_REF_NAME"]
        if tag != source["ref"]:
            problems.append(f"the tag {tag} is not the pinned {source['ref']}")

    for problem in problems:
        print(problem)
    if problems:
        print("\nBump all of them in the release commit, then tag that commit.")
        return 1

    print(f"plugin {plugin['name']} {version}, pinned at {source['ref']}: consistent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
