"""Load and validate `resume.yaml` — the step list resume renders at session start.

Schema (R-D2, fixed vocabulary + a `run:` escape hatch):

    version: 1
    steps:
      - kind: text        lines: [...]                       # literal; {date} substituted
      - kind: region      role: <register-role>              # resolved via the register
                          ref_key: <ref:KEY>                 # ...or a raw key (see below)
      - kind: log_next    role: <register-role>              # the last session's Next (below)
      - kind: git_log     count: 5
      - kind: git_status
      - kind: arcs                                           # the open-arc list (register schema 2)
      - kind: recent_sessions   count: 5                     # newest entries across arcs (schema 2)
      - kind: open_tasks  role: <register-role>              # how many open task lines the role holds
                          line: "{count} pending — see ref:{key}"
      - kind: ref_keys    line: "{count} ref keys"           # ref blocks in tracked markdown
      - kind: run         command: "<shell>"                 # escape hatch

Shared options: title, head, filters (regexes; a line matching ANY is dropped),
fallback (printed when the step yields nothing), title_on_empty (default true),
omit_if_empty (skip the step entirely, title included), trailing_blank.

A step earns a FIXED kind when the overlay owns the invariant it depends on:
`log_next` parses session-log.md's structure (overlay-owned, already changed once);
`git_log` pins plain `git` because `rtk git log` silently drops merge commits.
`log_next` under register schema 1 reads the newest session-log entry's `### Next` from the file of
its `role:` (default `log-entry`). Under schema 2 it reads the newest session ENTRY's heading: with no
arc named, then that entry's own `### Next`; for an arc, then the Next REGION of the `scope: arc` role
its `role:` names — an arc's entry holds no Next (AB-D19; ruled 2026-12-09). There a `role:` that is
not an arc-scoped role of the register is refused, arc named or not — a schema-1 `role: log-entry`
fails loudly instead of dropping the Next; with no `role:`, an arc's summary says its Next is not
shown. Checked at render, not here: the config is loaded before the register.
`open_tasks` and `ref_keys` (session-arcs step 2.3; ARC-D17 item 3) were two bash `run:` steps
until the register knew where a repo's tasks are filed and the package could count ref blocks.
An `open_tasks` step names a ROLE: an append role (a `ref_block`) counts the open task lines of
its block, a checkoff role (a `checklist`) those of its whole file — the repo picks by the role it
names. Each prints its `line:`, a sentence in which `{count}` — and for `open_tasks`, `{key}`, the
role's own block key — are replaced literally (`resume.counts`); a sentence naming any other
placeholder, or none for the count, is refused here, at load.
`run:` is for what only the repo knows. It is executable code at the same trust level
as a Makefile — checked in, reviewed like source. That is the deliberate trade.

`role:` is preferred over `ref_key:`. A role resolves through the register, so renaming
or moving the block updates read and write together. A raw `ref_key:` shells out to the
ref-indexing overlay's `ref-lookup.sh` and loses that rename-safety.
"""

import re
from dataclasses import dataclass, field, fields
from sessiontracking import fileio
from pathlib import Path
from typing import Any, Dict, List, Optional

from .counts import LineTemplateError, check_line

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise ImportError(
        "PyYAML is required for session-tracking. Install it with: pip install pyyaml"
    ) from exc

#: Bump only on a breaking change to the step schema. Same three-version-facts rule as
#: the register: this is the per-file contract, not the package version.
SUPPORTED_RESUME_SCHEMA = 1

STEP_KINDS = frozenset({"text", "region", "log_next", "git_log", "git_status", "run", "arcs", "recent_sessions",
                        "open_tasks", "ref_keys"})

#: The placeholders each counting kind fills in its `line:` (step 2.3). `{key}` is the block key of
#: the role an `open_tasks` step names; `ref_keys` counts across every key and has none to name.
LINE_PLACEHOLDERS = {"open_tasks": ("count", "key"), "ref_keys": ("count",)}


class ResumeConfigError(Exception):
    """Raised for errors loading or validating resume.yaml."""


@dataclass(frozen=True)
class Step:
    kind: str
    title: Optional[str] = None
    title_on_empty: bool = True
    head: Optional[int] = None
    filters: tuple = ()
    fallback: Optional[str] = None
    omit_if_empty: bool = False
    trailing_blank: bool = False
    # kind-specific
    lines: tuple = ()
    role: Optional[str] = None
    ref_key: Optional[str] = None
    count: Optional[int] = None
    command: Optional[str] = None
    line: Optional[str] = None


@dataclass(frozen=True)
class ResumeConfig:
    steps: List[Step] = field(default_factory=list)
    #: Optional repo-relative path to the register. Lets a repo whose register is not its tracking root's
    #: `handoff/registry.yaml` (`.tracking/` or `.claude/` in-repo, AB-D26) say so in its own CONFIG, instead of
    #: the overlay-owned shim carrying repo-specific paths. `--registry` still wins.
    registry: Optional[str] = None


def _require_supported_schema(data: Dict[str, Any], path: Path) -> None:
    version = data.get("version", SUPPORTED_RESUME_SCHEMA)
    if version == SUPPORTED_RESUME_SCHEMA:
        return
    from sessiontracking import __version__ as pkg_version

    raise ResumeConfigError(
        f"{path}: resume config declares schema version {version!r}, but the installed "
        f"session-tracking {pkg_version} understands schema {SUPPORTED_RESUME_SCHEMA}."
    )


def _require_mapping(raw: Any, path: Path, index: int) -> None:
    if not isinstance(raw, dict):
        raise ResumeConfigError(f"{path}: step {index} must be a mapping, got {type(raw)}")


def _require_known_kind(kind: Any, path: Path, index: int) -> None:
    if type(kind) is str and kind in STEP_KINDS:
        return
    raise ResumeConfigError(
        f"{path}: step {index} has unknown kind {kind!r}. "
        f"Known kinds: {', '.join(sorted(STEP_KINDS))}. "
        f"Use `kind: run` for anything the overlay does not model."
    )


def _require_kind_keys(kind: str, raw: Dict[str, Any], path: Path, index: int) -> None:
    """Each fixed kind names its own required keys — no generic key table to consult."""
    if kind == "region" and not (raw.get("role") or raw.get("ref_key")):
        raise ResumeConfigError(
            f"{path}: step {index} (region) needs `role:` (preferred — resolved through "
            f"the register) or `ref_key:` (raw key; loses rename-safety)."
        )
    if kind == "run" and not raw.get("command"):
        raise ResumeConfigError(f"{path}: step {index} (run) needs `command:`")
    if kind == "open_tasks" and not raw.get("role"):
        raise ResumeConfigError(
            f"{path}: step {index} (open_tasks) needs `role:` — the register role whose open task lines "
            f"are counted: an append role counts its block, a checkoff role its whole file."
        )
    if kind in LINE_PLACEHOLDERS:
        _require_a_line_the_step_can_fill(kind, raw.get("line"), path, index)


def _require_a_line_the_step_can_fill(kind: str, line: Any, path: Path, index: int) -> None:
    """A counting step's sentence, checked at load: a `line:` that could not be filled would
    otherwise print its braces, or no number, at every session start."""
    if line is None:
        raise ResumeConfigError(
            f"{path}: step {index} ({kind}) needs `line:` — the sentence to print, with {{count}} where "
            f"the number goes."
        )
    if not isinstance(line, str):
        raise ResumeConfigError(
            f"{path}: step {index} ({kind}): `line:` must be text, got {type(line).__name__} — quote it."
        )
    try:
        check_line(line, LINE_PLACEHOLDERS[kind])
    except LineTemplateError as exc:
        raise ResumeConfigError(f"{path}: step {index} ({kind}): {exc}") from exc


#: What each step key holds, by type. A key left blank takes its default, except where blank would be misread.
TEXT_KEYS, FLAG_KEYS = ("title", "fallback", "role", "ref_key", "command"), ("omit_if_empty", "trailing_blank")


def _require_readable_values(kind: str, raw: Dict[str, Any], path: Path, index: int) -> None:
    """A key no step has, and the values a step would misread or crash on, refused at load (T-284)."""
    where = f"{path}: step {index} ({kind})"
    known = {"kind", *(each.name for each in fields(Step))}
    unknown = sorted(str(key) for key in raw if key not in known)
    if unknown:
        raise ResumeConfigError(f"{where}: unknown key(s) {', '.join(unknown)} — a step takes {', '.join(sorted(known))}; "
                                f"check the spelling")
    for keys, holds, form in ((("lines", "filters"), _is_a_list_of_text, 'a list of quoted text, such as ["..."]'),
                              (("count", "head"), _is_a_count_or_blank, "a whole number, 1 or more"),
                              (TEXT_KEYS, _is_text_or_blank, "text — quote it"),
                              (FLAG_KEYS, _is_a_flag_or_blank, "true or false, with no quotes"),
                              (("title_on_empty",), _is_a_flag, "true or false, with no quotes")):
        for key in keys:
            if key in raw and not holds(raw[key]):
                raise ResumeConfigError(f"{where}: `{key}:` must be {form}, got {raw[key]!r} — or leave the key out")
    for pattern in raw.get("filters", ()):
        _require_a_regular_expression(pattern, where)
    if kind == "text":
        for line in raw.get("lines", ()):
            _require_a_line_that_fills(line, where)


def _is_a_list_of_text(value: Any) -> bool:
    return isinstance(value, list) and all(type(item) is str for item in value)


def _is_a_count_or_blank(value: Any) -> bool:
    return value is None or (type(value) is int and value >= 1)


def _is_text_or_blank(value: Any) -> bool:
    return value is None or type(value) is str


def _is_a_flag_or_blank(value: Any) -> bool:
    return value is None or _is_a_flag(value)


def _is_a_flag(value: Any) -> bool:
    return type(value) is bool


def _require_a_regular_expression(pattern: str, where: str) -> None:
    try:
        re.compile(pattern)
    except (re.error, OverflowError) as exc:
        raise ResumeConfigError(f"{where}: filter {pattern!r} is no regular expression: {exc}") from exc


def _require_a_line_that_fills(line: str, where: str) -> None:
    """A `text` line is filled by ``str.format`` with the date: any other brace was a traceback at session start."""
    try:
        line.format(date="")
    except (KeyError, IndexError, ValueError, AttributeError, TypeError) as exc:
        raise ResumeConfigError(f"{where}: line {line!r} holds a brace that is not {{date}} — write a brace of your own "
                                f"twice: {{{{ or }}}}") from exc


def _build_step(raw: Dict[str, Any], path: Path, index: int) -> Step:
    _require_mapping(raw, path, index)
    kind = raw.get("kind")
    _require_known_kind(kind, path, index)
    _require_kind_keys(kind, raw, path, index)
    _require_readable_values(kind, raw, path, index)

    return Step(
        kind=kind,
        title=raw.get("title"),
        title_on_empty=raw.get("title_on_empty", True),
        head=raw.get("head"),
        filters=tuple(raw.get("filters", ())),
        fallback=raw.get("fallback"),
        omit_if_empty=raw.get("omit_if_empty", False),
        trailing_blank=raw.get("trailing_blank", False),
        lines=tuple(raw.get("lines", ())),
        role=raw.get("role"),
        ref_key=raw.get("ref_key"),
        count=raw.get("count"),
        command=raw.get("command"),
        line=raw.get("line"),
    )


def load_resume_config(path: str | Path) -> ResumeConfig:
    """Load, validate, and build the step list from a resume.yaml.

    Raises:
        ResumeConfigError: missing file, invalid YAML, unsupported schema, unknown
            step kind, or a step missing its required key.
    """
    path = Path(path)
    data = _load_yaml_mapping(path)
    _require_supported_schema(data, path)
    if not _is_text_or_blank(data.get("registry")):
        raise ResumeConfigError(f"{path}: `registry:` must be a path, got {data['registry']!r} — or leave the key out")
    return ResumeConfig(steps=_build_steps(data, path), registry=data.get("registry"))


def _load_yaml_mapping(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise ResumeConfigError(f"File not found: {path}")
    try:
        data = yaml.safe_load(fileio.read_text(path))
    except yaml.YAMLError as exc:
        raise ResumeConfigError(f"Invalid YAML format in {path}") from exc
    if not isinstance(data, dict):
        raise ResumeConfigError(f"{path}: document must be a mapping, got {type(data)}")
    return data


def _build_steps(data: Dict[str, Any], path: Path) -> List[Step]:
    steps = data.get("steps")
    if not isinstance(steps, list):
        raise ResumeConfigError(f"{path}: missing 'steps' key, or it is not a list")
    return [_build_step(raw, path, i) for i, raw in enumerate(steps)]
