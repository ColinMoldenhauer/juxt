from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .complete import PLACEHOLDER_NAME_RE, expand_home

log = logging.getLogger(__name__)


@dataclass
class RemoteConfig:
    host: str
    user: str | None = None
    port: int = 22
    key_path: str | None = None  # path to private key; None = use agent / default keys


def template_placeholders(template: str) -> set[str]:
    """The axis names a template uses, with any `**` marker stripped."""
    return {raw[2:] if raw.startswith("**") else raw
            for raw in PLACEHOLDER_NAME_RE.findall(template)}


@dataclass
class Config:
    template: str
    axes: dict[str, list[str]]  # ordered; all values are strings
    keys: dict[str, str]        # letter -> axis_name
    mode: int = 0               # NavMode value (0=tap, 1=seek, 2=pin)
    remote: RemoteConfig | None = None
    # One template per value of `template_axis`, when several were given: plot
    # types that vary over different parameters then share one hypercube, and
    # `template` is the first of them (what the title and `:pattern` show).
    # An axis a template has no placeholder for is inert while that template is
    # the current one - every position along it resolves to the same file - so
    # the cube has no holes where an axis simply does not apply.
    templates: dict[str, str] = field(default_factory=dict)
    template_axis: str | None = None

    def __post_init__(self) -> None:
        if not self.templates:
            return
        if not self.template_axis:
            raise ValueError(
                "'templates' needs a 'template_axis' naming the axis that selects them")
        if self.template_axis not in self.axes:
            raise ValueError(f"template axis {self.template_axis!r} is not one of the axes")
        unknown = [v for v in self.axes[self.template_axis] if v not in self.templates]
        if unknown:
            raise ValueError(
                f"no template for {self.template_axis} "
                f"value{'s' if len(unknown) > 1 else ''} {', '.join(map(repr, unknown))}"
            )

    @property
    def labelled(self) -> dict[str, str]:
        """label -> template; one entry, labelled '', when there is a single template."""
        return dict(self.templates) if self.templates else {"": self.template}

    def template_for(self, coord: Mapping[str, str]) -> str:
        """The template that produces the image at *coord*."""
        if not self.templates:
            return self.template
        return self.templates[coord[self.template_axis]]

    def path_for(self, coord: Mapping[str, str]) -> str:
        """The image path at *coord*, a full `{axis: value}` mapping.

        `str.format` ignores the keys the template has no placeholder for, so
        an axis outside the current template leaves the path untouched: every
        one of its positions shows that template's one image.
        """
        return self.template_for(coord).format(**dict(coord))

    def axes_of(self, label: str) -> set[str]:
        """The axes the template labelled *label* actually uses."""
        return template_placeholders(self.labelled[label])

    def image_counts(self) -> dict[str, int]:
        """Images in the cube per template (label '' for a single one).

        That is the number of positions along the axes the template uses, so an
        axis it ignores counts once and a gap in the files is still counted.
        """
        out = {}
        for label, template in self.labelled.items():
            if self.templates and label not in self.axes[self.template_axis]:
                continue                                    # no position selects it
            used = template_placeholders(template)
            n = 1
            for name, values in self.axes.items():
                if name != self.template_axis and name in used:
                    n *= len(values)
            out[label] = n
        return out

    @property
    def image_count(self) -> int:
        """Images in the whole cube."""
        return sum(self.image_counts().values())

    def inert_axes(self, coord: Mapping[str, str]) -> set[str]:
        """The axes the template at *coord* ignores, so navigating them does nothing."""
        if not self.templates:
            return set()
        used = template_placeholders(self.template_for(coord))
        return {name for name in self.axes if name not in used and name != self.template_axis}


def _auto_discover(directory: str, separator: str) -> tuple[str, dict[str, list[str]]]:
    files = sorted(f for f in Path(directory).iterdir() if f.is_file())
    if not files:
        raise ValueError(f"No files found in {directory!r}")

    stems = [f.stem for f in files]
    ext = files[0].suffix

    parts_list = [s.split(separator) for s in stems]
    n_cols = len(parts_list[0])
    if any(len(p) != n_cols for p in parts_list):
        raise ValueError("Filenames have inconsistent number of parts after splitting")

    axes: dict[str, list[str]] = {}
    col_axis: dict[int, str] = {}
    for i in range(n_cols):
        values = list(dict.fromkeys(p[i] for p in parts_list))
        if len(values) > 1:
            name = f"axis_{i}"
            axes[name] = values
            col_axis[i] = name

    template_parts = [
        f"{{{col_axis[i]}}}" if i in col_axis else parts_list[0][i]
        for i in range(n_cols)
    ]
    template = str(Path(directory) / (separator.join(template_parts) + ext))
    return template, axes


def _auto_keys(axes: dict[str, list[str]]) -> dict[str, str]:
    """Assign each axis the first letter of its name that isn't already taken."""
    keys: dict[str, str] = {}
    used: set[str] = set()
    for name in axes:
        for ch in name.lower():
            if ch.isalpha() and ch not in used:
                keys[ch] = name
                used.add(ch)
                break
    return keys


def load_config(path: str) -> Config:
    log.debug("Loading config from %s", path)
    with open(path) as f:
        data = yaml.safe_load(f)

    templates: dict[str, str] = {}
    template_axis: str | None = None
    if "discover" in data:
        disc = data["discover"]
        template, axes = _auto_discover(
            expand_home(str(disc["directory"])),
            disc.get("separator", "_"),
        )
    elif "templates" in data:
        if "template" in data:
            raise ValueError("Config has both 'template' and 'templates'; keep one")
        if "axes" not in data:
            raise ValueError("Config must contain 'templates' + 'axes'")
        templates = _parse_templates(data["templates"])
        template_axis = str(data.get("template_axis", DEFAULT_TEMPLATE_AXIS))
        given = {k: [str(v) for v in vs] for k, vs in data["axes"].items()}
        # The axis selecting the template comes first, as discovery puts it.
        axes = ({template_axis: list(templates), **given} if template_axis not in given
                else given)
        template = next(iter(templates.values()))
    else:
        if "template" not in data or "axes" not in data:
            raise ValueError("Config must contain 'template' + 'axes', 'templates' + 'axes', "
                             "or a 'discover' block")
        template = expand_home(str(data["template"]))
        axes = {k: [str(v) for v in vs] for k, vs in data["axes"].items()}

    if not axes:
        raise ValueError("No axes found in config")

    keys_cfg = data.get("keys", {})
    keys = {str(k): str(v) for k, v in keys_cfg.items()} if keys_cfg else _auto_keys(axes)

    mode = _parse_mode(data.get("mode", 0))

    remote = None
    if "remote" in data:
        if "discover" in data:
            raise ValueError("'remote' and 'discover' cannot be used together")
        remote = _parse_remote(data["remote"])

    return Config(template=template, axes=axes, keys=keys, mode=mode, remote=remote,
                  templates=templates, template_axis=template_axis)


def _parse_remote(value) -> RemoteConfig:
    if isinstance(value, str):
        # accepts: host  |  user@host  |  host:port  |  user@host:port
        user = None
        host = value
        port = 22
        if "@" in host:
            user, host = host.split("@", 1)
        if ":" in host:
            host, port_str = host.rsplit(":", 1)
            port = int(port_str)
        return RemoteConfig(host=host, user=user, port=port)
    if isinstance(value, dict):
        return RemoteConfig(
            host=value["host"],
            user=value.get("user"),
            port=int(value.get("port", 22)),
            key_path=value.get("key_path") or value.get("key"),
        )
    raise ValueError(f"Invalid remote config: {value!r}; expected 'user@host' or a dict")


DEFAULT_TEMPLATE_AXIS = "template"


def _parse_templates(value) -> dict[str, str]:
    """`templates:` as a label -> template mapping, or a list to label for the user."""
    if isinstance(value, Mapping):
        out = {str(k): expand_home(str(v)) for k, v in value.items()}
    elif isinstance(value, (list, tuple)):
        from .detect import label_templates
        paths = [expand_home(str(v)) for v in value]
        out = dict(zip(label_templates(paths), paths))
    else:
        raise ValueError(f"'templates' must be a mapping or a list, got {type(value).__name__}")
    if len(out) < 2:
        raise ValueError("'templates' needs at least two templates; use 'template' for one")
    return out


_MODE_NAMES = {0: "tap", 1: "seek", 2: "pin"}


def dump_config(config: Config, path: str) -> None:
    """Serialize *config* to a YAML file at *path* (template mode format)."""
    path = expand_home(str(path))
    log.debug("Saving config to %s", path)
    class _Dumper(yaml.Dumper):
        pass

    def _inline_list(dumper, data):
        return dumper.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=True)

    _Dumper.add_representer(list, _inline_list)

    if config.templates:
        # The axis that selects the templates is their labels; `load_config`
        # puts it back, so only the other axes are written out.
        out: dict = {
            "templates": dict(config.templates),
            "template_axis": config.template_axis,
            "axes": {k: list(v) for k, v in config.axes.items()
                     if k != config.template_axis},
        }
    else:
        out = {
            "template": config.template,
            "axes": {k: list(v) for k, v in config.axes.items()},
        }
    out["keys"] = dict(config.keys)
    if config.mode != 0:
        out["mode"] = _MODE_NAMES.get(config.mode, config.mode)
    if config.remote is not None:
        r = config.remote
        if r.key_path is None:
            s = ""
            if r.user:
                s += f"{r.user}@"
            s += r.host
            if r.port != 22:
                s += f":{r.port}"
            out["remote"] = s
        else:
            rd: dict = {"host": r.host}
            if r.user:
                rd["user"] = r.user
            if r.port != 22:
                rd["port"] = r.port
            rd["key_path"] = r.key_path
            out["remote"] = rd

    with open(path, "w", encoding="utf-8") as f:
        yaml.dump(out, f, Dumper=_Dumper, default_flow_style=False,
                  allow_unicode=True, sort_keys=False)


def _parse_mode(value) -> int:
    if isinstance(value, int):
        if 0 <= value <= 2:
            return value
        raise ValueError(f"mode must be 0–2, got {value}")
    s = str(value).lower().replace("-", "_").replace(" ", "_")
    table = {"0": 0, "tap": 0, "1": 1, "seek": 1, "2": 2, "pin": 2}
    if s not in table:
        raise ValueError(f"Unknown mode {value!r}; choose tap/seek/pin or 0/1/2")
    return table[s]
