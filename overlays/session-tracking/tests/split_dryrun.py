"""The split dry run — render a schema-1 repository's tracking files into a SCRATCH schema-2 repository
and count what each arc's `st-resume` summary shows (session-arcs build plan, the Phase 2 Exit; a
rehearsal of step 5.2's split, ARC-D6). Not collected by pytest (no `test_` prefix). Run through the
wrapper:

    overlays/scripts/split-dryrun.sh --split TABLE.yaml [--source DIR] [--baseline DIR] [--keep DIR]

Nothing in the source moves: its files are READ, through its own register (`roots.resolve_roots`,
`registry_io.load_register`, `locator.locate`), and everything the run writes is written in a scratch
repository, by the REAL launchers only (`st-arc start`, `st-handoff` stage and promote). The counts
come from `st-resume`'s OUTPUT — never from the files the split wrote, which would only prove the
splitter agrees with itself.

**It fails closed (exit 2).** A reading-guide row with no entry in the split table is refused, and so
is an entry that matches no row, a row two entries match, a status bullet no rule takes, a rule that
takes no bullet, and a session number with no digest or named by two arcs. October's 23 guide rows
became 25 with nothing to say so; this is what says so now. A refusal by the engine (a guard, a
marker, a key check) is reported verbatim — it is a finding about step 5.2, not an obstacle.

**Exit codes:** 0 every expected count met and both read paths of every arc agree; 1 a count
differs, or the two read paths of an arc show different rows; 2 refused.

**The split table** (`docs/plans/session-arcs-split.yaml`, version 1) — `arcs` (name → `key`,
`entries_from_sessions`, optional `next_from_log`), `reading_guide` (`match` / `home` / optional
`group`), `status` (`label` / `to`), `expected_rows` (view → group → count; the view `no-arc` is
`st-resume` with no arc named). A row's title is its first cell, bold marks aside; an entry matches a
row whose title STARTS WITH its `match`. A status bullet is a top-level `- **Label…**` line, with the
indented lines under it; a rule matches a bullet whose label starts with its `label`.
**An arc that names no session** gets its rows and its Next from ONE opening handoff, as at steps 5.2
and 5.3 (no past session becomes an entry, AB-D43 (3)); with neither, it gets no handoff.

**The scratch repository's register and resume.yaml are STAND-INS** — they decide nothing for step
5.2: the role names (`watch-list`, `arc-reading-guide`, `arc-watch-list`, `arc-next`), the shared file
`context.md`, and the step order are this tool's. The shared roles keep the source register's block
keys. **An arc's Next is a REGION, `arc-next`**, not its newest entry's `### Next`: the engine refuses
a `next` slot in an arc's handoff ("arc … keeps its Next in its context file", AB-D19 (3)), so the
table's `next_from_log` is honoured by writing the session log's Next into that region with the arc's
newest handoff. The `log_next` step names that role, so the arc's Next is shown inside `── Last session
──`, under its newest entry's heading (the Exit's finding 1, ruled 2026-12-09); there is no separate
Next step. Each seeded entry's `summary:` is its session's hand-written digest; the watch list is
kept whole and shared (the table says why). Every step of the scratch resume.yaml has a unique title,
so an output can be cut into sections and measured step by step.

**Timestamps.** The recent-sessions view orders entries by `written`, cut to the SECOND at promote
(`handoff.schema2._to_the_second`). Handoffs run in ascending session number across all arcs, each
promote waits until the clock is ``CLOCK_STEP`` past the previous promote's second, and the entries are read back
and must be strictly ascending — or the run is refused.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, TextIO, Tuple

_TESTS = Path(__file__).resolve().parent
_SRC = _TESTS.parent / "src"
#: The repository this tool lives in: a scratch repository inside it is refused.
_THIS_REPOSITORY = _TESTS.parent.parent.parent
if __name__ == "__main__" and str(_SRC) not in sys.path:  # the wrapper runs this file with python3
    sys.path.insert(0, str(_SRC))

import yaml  # noqa: E402

import sessiontracking  # noqa: E402
from sessiontracking import fileio  # noqa: E402
from sessiontracking.entry import EntryError, number_of, parse_entry  # noqa: E402
from sessiontracking.register import (  # noqa: E402
    LocatorError, RegistryError, arc_sessions_folder, load_register, locate,
)
from sessiontracking.register.locator import marker_prefix  # noqa: E402
from sessiontracking.resume.config import ResumeConfigError, load_resume_config  # noqa: E402
from sessiontracking.resume.steps import _extract_next_section  # noqa: E402  (resume's own parse of the log)
from sessiontracking.roots import ENV_VAR, RootError, check_v1_register_fits, register_root, resolve_roots  # noqa: E402

EXIT_MET, EXIT_DIFFERS, EXIT_REFUSED = 0, 1, 2

#: The view `st-resume` shows with no arc named, in `expected_rows`.
NO_ARC = "no-arc"
#: Where each run is read: the arc's own branch, or `main`, where the arc is read from its ref.
ON_ITS_BRANCH, ON_MAIN = "on its branch", "on main"
#: The section of a summary before its first titled step (the arc header `st-resume` prints).
PREAMBLE = "(before the first title)"
#: The group of an output row that no split-table entry (or more than one) attributes.
UNATTRIBUTED = "(unattributed)"
SHARED = "shared"
#: Where a status bullet may go (`status[].to`).
DIGEST, SHARED_STATUS, SHARED_WATCH_LIST, DROPPED = "digest", "shared-status", "shared-watch-list", "dropped"
DESTINATIONS = (DIGEST, SHARED_STATUS, SHARED_WATCH_LIST, DROPPED)
#: A markdown table's rule line: `|---|:---:|`.
RULE_LINE = re.compile(r"\|(?:\s*:?-+:?\s*\|)+\s*")
#: A digest's label, by EXACT equality: `Session 14` must not take 140–149.
DIGEST_LABEL = "Session {number}"
#: Seconds a host's clock may step BACK between the wait and the write: 1.8 s, about every half minute, measured on
#: this WSL host (2026-12-29), where two entries of one second refused the run now and then.
CLOCK_STEP = 2.0
#: The number of an arc's opening handoff: no session's, and before every session's.
OPENING = 0

# ---- the refusals' own words ------------------------------------------------------------------------
ROW_UNMAPPED = "reading-guide row {title!r} has no entry in the split table — a row needs a ruled home"
ROW_MATCHED_TWICE = "reading-guide row {title!r} is matched by {count} entries: {matches}"
ENTRY_UNUSED = "split-table entry {match!r} matches no reading-guide row"
ENTRY_MATCHES_TWICE = "split-table entry {match!r} matches {count} reading-guide rows: {titles}"
GUIDE_STRAY_LINE = "reading-guide line {line!r} is not a table line — the guide holds one table and nothing else"
GUIDE_NO_TABLE = "the reading guide has no table: a header line then a rule line"
BULLET_UNKNOWN = "status bullet {label!r} matches no rule in the split table"
BULLET_MATCHED_TWICE = "status bullet {label!r} is matched by {count} rules: {labels}"
RULE_UNUSED = "status rule {label!r} matches no status bullet"
STATUS_STRAY_LINE = "status line {line!r} is neither a top-level `- **Label**` bullet nor indented under one"
SESSION_UNKNOWN = "arc {arc!r} names session {number}, but the status region has no digest labelled {label!r}"
SESSION_TWICE = "session {number} is named by two arcs: {first!r} and {second!r}"
KEEP_INSIDE = "--keep {keep} is inside the {what} {where} — the scratch repository must be outside the source and this repository"


class Refusal(Exception):
    """The run is refused (exit 2); the message says what to change."""


# ---- the split table --------------------------------------------------------------------------------

@dataclass(frozen=True)
class GuideEntry:
    """One `reading_guide` entry: rows whose title starts with ``match`` live in ``home``."""

    match: str
    home: str
    group: str


@dataclass(frozen=True)
class StatusRule:
    """One `status` rule: bullets whose bold label starts with ``label`` go ``to`` a destination."""

    label: str
    to: str


@dataclass(frozen=True)
class ArcPlan:
    name: str
    key: str
    sessions: Tuple[int, ...]
    next_from_log: bool


@dataclass(frozen=True)
class SplitTable:
    arcs: Tuple[ArcPlan, ...]
    guide: Tuple[GuideEntry, ...]
    status: Tuple[StatusRule, ...]
    expected: Dict[str, Dict[str, int]]


# ---- what the pure functions return -----------------------------------------------------------------

@dataclass(frozen=True)
class GuideTable:
    """A reading guide's table: its header line, its rule line, and its data rows in order."""

    header: str
    rule: str
    rows: Tuple[str, ...]


@dataclass(frozen=True)
class Bullet:
    """One top-level status bullet: its bold label (between the first pair of ``**``, marks removed),
    and its lines as they stand in the file — the bullet line, then the indented lines under it."""

    label: str
    lines: Tuple[str, ...]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def after_label(self) -> str:
        """The bullet's words after its bold label, each indented line joined on a line of its own."""
        first = self.lines[0].split("**", 2)[2].strip()
        return "\n".join([first, *(line.strip() for line in self.lines[1:])]).strip()


@dataclass(frozen=True)
class Section:
    """One step of a summary: its title line and the lines under it, or the PREAMBLE."""

    title: str
    lines: Tuple[str, ...]

    @property
    def byte_count(self) -> int:
        """The section's bytes in the output: each line in UTF-8, plus its newline."""
        return sum(len(line.encode("utf-8")) + 1 for line in self.lines)


# ---- pure functions: the guide, the status, the output --------------------------------------------
# Bodies by the local coder; contracts, docstrings and tests are this file's author's. Each splits text
# on "\n" ONLY — never str.splitlines, which also splits on a form feed or U+2028 inside a row.

def is_rule_line(line: str) -> bool:
    """Whether ``line``, surrounding whitespace stripped, is a markdown table's rule line
    (``|---|:--:|``): ``RULE_LINE`` matches the WHOLE stripped line."""
    stripped = line.strip()
    return bool(RULE_LINE.fullmatch(stripped))


def row_title(row: str) -> str:
    """A table row's title: the text of its FIRST cell — between the row's leading ``|`` and the next
    ``|`` (the rest of the line when there is no next one) — with every ``**`` removed and surrounding
    whitespace stripped. ``| **Beta work** | b.md |`` → ``Beta work``."""
    first_pipe = row.find("|")
    if first_pipe == -1:
        return ""
    second_pipe = row.find("|", first_pipe + 1)
    if second_pipe == -1:
        cell = row[first_pipe+1:]
    else:
        cell = row[first_pipe+1:second_pipe]
    title = cell.strip().replace("**", "")
    return title


def parse_guide(interior: str) -> GuideTable:
    """The reading guide's table, from its block's interior (lines split on "\\n").

    Blank lines (whitespace only) are skipped. Every other line must be a TABLE line — one starting
    with ``|`` — or ``Refusal(GUIDE_STRAY_LINE.format(line=line))``. The first table line is the
    header and the second must be a rule line (``is_rule_line``); with fewer than two table lines, or
    a second that is not a rule, ``Refusal(GUIDE_NO_TABLE)``. Every later table line is a data row,
    kept verbatim, in order — except a later RULE line, refused as a stray line: the guide holds one
    table."""
    table_lines = _guide_table_lines(interior)
    if len(table_lines) < 2 or not is_rule_line(table_lines[1]):
        raise Refusal(GUIDE_NO_TABLE)
    header, rule_line, *rest = table_lines
    for line in rest:
        if is_rule_line(line):
            raise Refusal(GUIDE_STRAY_LINE.format(line=line))
    return GuideTable(header=header, rule=rule_line, rows=tuple(rest))


def _guide_table_lines(interior: str) -> List[str]:
    """The guide's non-blank lines, every one a table line — or a refusal naming the first that is not."""
    lines = [line for line in interior.split("\n") if line.strip()]
    for line in lines:
        if not line.startswith("|"):
            raise Refusal(GUIDE_STRAY_LINE.format(line=line))
    return lines


def route_rows(rows: Sequence[str], entries: Sequence[GuideEntry]) -> Tuple[Tuple[str, GuideEntry], ...]:
    """Each row paired with the ONE entry whose ``match`` its title (``row_title``) STARTS WITH, in
    row order. Every row must match exactly one entry, and every entry exactly one row:

    - first, row by row: a row no entry matches → ``Refusal(ROW_UNMAPPED.format(title=title))``; a
      row several entries match → ``Refusal(ROW_MATCHED_TWICE.format(title=title, count=n,
      matches=…))``, ``matches`` the entries' ``match`` values as ``repr`` joined by ``", "``, in entry
      order;
    - then, entry by entry: an entry no row matches → ``Refusal(ENTRY_UNUSED.format(match=match))``;
      one that several rows match → ``Refusal(ENTRY_MATCHES_TWICE.format(match=match, count=n,
      titles=…))``, the titles as ``repr`` joined by ``", "``, in row order."""
    routed = tuple((row, _the_one_entry(row_title(row), entries)) for row in rows)
    for entry in entries:
        titles = [row_title(row) for row, routed_to in routed if routed_to is entry]
        if not titles:
            raise Refusal(ENTRY_UNUSED.format(match=entry.match))
        if len(titles) > 1:
            raise Refusal(ENTRY_MATCHES_TWICE.format(match=entry.match, count=len(titles),
                                                     titles=", ".join(map(repr, titles))))
    return routed


def _the_one_entry(title: str, entries: Sequence[GuideEntry]) -> GuideEntry:
    matching = [entry for entry in entries if title.startswith(entry.match)]
    if not matching:
        raise Refusal(ROW_UNMAPPED.format(title=title))
    if len(matching) > 1:
        raise Refusal(ROW_MATCHED_TWICE.format(title=title, count=len(matching),
                                               matches=", ".join(repr(entry.match) for entry in matching)))
    return matching[0]


def status_bullets(interior: str) -> Tuple[Bullet, ...]:
    """The status region's top-level bullets, in order (lines split on "\\n").

    A TOP-LEVEL bullet is a line starting with ``- `` (no indentation) whose text after ``- `` starts
    with ``**`` and holds a closing ``**``; its label is the text between them. A non-blank line
    starting with a space or a tab belongs to the bullet above it and is appended to that bullet's
    lines verbatim. Blank lines are skipped. Anything else — a top-level line that is not such a
    bullet (no bold label, an unclosed one, a ``* `` bullet, plain text), or an indented line before
    the first bullet — is ``Refusal(STATUS_STRAY_LINE.format(line=line))``."""
    groups: List[List[str]] = []
    for line in interior.split("\n"):
        if not line.strip():
            continue
        if line[0] in " \t" and groups:
            groups[-1].append(line)
        elif _bold_label(line) is not None:
            groups.append([line])
        else:
            raise Refusal(STATUS_STRAY_LINE.format(line=line))
    return tuple(Bullet(_bold_label(lines[0]), tuple(lines)) for lines in groups)


def _bold_label(line: str) -> Optional[str]:
    """The bold label of a top-level ``- **Label**…`` line; ``None`` when the line is not one."""
    if not line.startswith("- **"):
        return None
    closing = line.find("**", len("- **"))
    return None if closing == -1 else line[len("- **"):closing]


def route_status(bullets: Sequence[Bullet], rules: Sequence[StatusRule]) -> Tuple[Tuple[Bullet, StatusRule], ...]:
    """Each bullet paired with the ONE rule whose ``label`` its label STARTS WITH, in bullet order.

    - first, bullet by bullet: none matches → ``Refusal(BULLET_UNKNOWN.format(label=bullet.label))``;
      several → ``Refusal(BULLET_MATCHED_TWICE.format(label=…, count=n, labels=…))``, the rules'
      labels as ``repr`` joined by ``", "``, in rule order;
    - then, rule by rule: a rule no bullet matches → ``Refusal(RULE_UNUSED.format(label=rule.label))``.
      A rule may take many bullets (``Session`` takes every digest)."""
    matched = []
    for bullet in bullets:
        matching_rules = [rule for rule in rules if bullet.label.startswith(rule.label)]
        if not matching_rules:
            raise Refusal(BULLET_UNKNOWN.format(label=bullet.label))
        if len(matching_rules) > 1:
            labels = ", ".join(repr(rule.label) for rule in matching_rules)
            raise Refusal(BULLET_MATCHED_TWICE.format(label=bullet.label, count=len(matching_rules), labels=labels))
        matched.append((bullet, matching_rules[0]))

    # Check if any rules are unused
    used_labels = {rule.label for bullet, rule in matched}
    for rule in rules:
        if rule.label not in used_labels:
            raise Refusal(RULE_UNUSED.format(label=rule.label))

    return tuple(matched)


def cut_sections(output: str, titles: Sequence[str]) -> Tuple[Section, ...]:
    """A summary cut into sections on its steps' title lines, in output order.

    ``output`` is split on "\\n"; when it ends with "\\n", the empty piece after that last newline is
    not a line. A line EQUAL to one of ``titles`` that has not yet begun a section begins a new
    section with that title — the title line is the section's first line; a title met a second time,
    or a title spelled inside a longer line, is an ordinary line. Lines before the first title form a
    section titled ``PREAMBLE`` (only when there are any). A title the output does not hold has no
    section. So, for an output that ends with a newline, the sections' ``byte_count`` adds up to
    ``len(output.encode("utf-8"))``."""
    lines = output.split("\n")
    if output.endswith("\n"):
        lines.pop()
    cut: List[Tuple[str, List[str]]] = [(PREAMBLE, [])]
    for line in lines:
        if line in titles and all(title != line for title, _ in cut):
            cut.append((line, []))
        cut[-1][1].append(line)
    return tuple(Section(title, tuple(body)) for title, body in cut if body)


def table_rows(lines: Sequence[str]) -> Tuple[str, ...]:
    """The data rows of the markdown tables in ``lines``, verbatim and in order: the lines starting
    with ``|`` that are neither a rule line (``is_rule_line``) nor a HEADER — a ``|`` line whose next
    line is a rule line. Told apart by structure, never by their words. Other lines are ignored."""
    def is_header(at: int) -> bool:
        return at + 1 < len(lines) and is_rule_line(lines[at + 1])

    return tuple(line for at, line in enumerate(lines)
                 if line.startswith("|") and not is_rule_line(line) and not is_header(at))


def attribute_rows(rows: Sequence[str], entries: Sequence[GuideEntry]) -> Tuple[Tuple[str, str], ...]:
    """``(group, title)`` for each row of an output, in order: ``title`` is ``row_title(row)``; the
    group is that of the ONE entry whose ``match`` the title starts with — and ``UNATTRIBUTED`` when no
    entry or several do (an output row the table cannot place must fail the count, never be skipped)."""
    result = []
    for row in rows:
        title = row_title(row)
        if not title:
            result.append((UNATTRIBUTED, title))
            continue

        matching_entries = [entry for entry in entries if title.startswith(entry.match)]
        if len(matching_entries) == 1:
            result.append((matching_entries[0].group, title))
        else:
            result.append((UNATTRIBUTED, title))

    return tuple(result)


# ---- reading the split table ------------------------------------------------------------------------

TABLE_KEYS = ("version", "arcs", "reading_guide", "status", "expected_rows")
ARC_KEYS = ("key", "entries_from_sessions", "next_from_log")
GUIDE_KEYS = ("match", "home", "group")
STATUS_KEYS = ("label", "to")


def load_split_table(path: Path) -> SplitTable:
    """The split table at ``path``, checked against its schema (version 1) — see the module doc."""
    where = f"split table {path}"
    data = _yaml_mapping(path, where)
    _refuse_unknown_keys(data, TABLE_KEYS, where)
    _require(type(data.get("version")) is int and data["version"] == 1, f"{where}: version must be 1, got {data.get('version')!r}")
    arcs = _arcs_of(data.get("arcs"), where)
    names = tuple(arc.name for arc in arcs)
    return SplitTable(arcs=arcs, guide=_guide_of(data.get("reading_guide"), names, where),
                      status=_rules_of(data.get("status"), where),
                      expected=_expected_of(data.get("expected_rows"), names, where))


def _yaml_mapping(path: Path, where: str) -> dict:
    try:
        data = yaml.safe_load(fileio.read_text(path))
    except FileNotFoundError:
        raise Refusal(f"{where}: no such file") from None
    except yaml.YAMLError as exc:
        raise Refusal(f"{where}: not YAML — {exc}") from exc
    _require(isinstance(data, dict), f"{where}: must be a mapping, got {type(data).__name__}")
    return data


def _arcs_of(raw, where: str) -> Tuple[ArcPlan, ...]:
    _require(isinstance(raw, dict) and raw, f"{where}: `arcs` must be a mapping of at least one arc")
    arcs = []
    for name, spec in raw.items():
        at = f"{where}: arc {name!r}"
        _require(type(name) is str and isinstance(spec, dict), f"{at}: must be a name mapped to its key and sessions")
        _refuse_unknown_keys(spec, ARC_KEYS, at)
        sessions = spec.get("entries_from_sessions", [])
        _require(type(spec.get("key")) is str, f"{at}: `key` must be text, got {spec.get('key')!r}")
        _require(isinstance(sessions, list) and all(type(n) is int for n in sessions),
                 f"{at}: `entries_from_sessions` must be a list of session numbers, got {sessions!r}")
        _require(type(spec.get("next_from_log", False)) is bool, f"{at}: `next_from_log` must be true or false")
        arcs.append(ArcPlan(name, spec["key"], tuple(sessions), spec.get("next_from_log", False)))
    return tuple(arcs)


def _guide_of(raw, names: Sequence[str], where: str) -> Tuple[GuideEntry, ...]:
    _require(isinstance(raw, list), f"{where}: `reading_guide` must be a list")
    entries = []
    for item in raw:
        at = f"{where}: reading_guide entry {item!r}"
        _require(isinstance(item, dict), f"{at}: must be a mapping")
        _refuse_unknown_keys(item, GUIDE_KEYS, at)
        match, home = item.get("match"), item.get("home")
        _require(type(match) is str and match.strip() != "", f"{at}: `match` must be non-empty text")
        _require(home == SHARED or home in names, f"{at}: `home` must be `shared` or an arc of `arcs` ({', '.join(names)})")
        group = item.get("group", SHARED if home == SHARED else "arc")
        _require(type(group) is str and group.strip() != "", f"{at}: `group` must be non-empty text")
        entries.append(GuideEntry(match, home, group))
    return tuple(entries)


def _rules_of(raw, where: str) -> Tuple[StatusRule, ...]:
    _require(isinstance(raw, list), f"{where}: `status` must be a list")
    rules = []
    for item in raw:
        at = f"{where}: status rule {item!r}"
        _require(isinstance(item, dict), f"{at}: must be a mapping")
        _refuse_unknown_keys(item, STATUS_KEYS, at)
        _require(type(item.get("label")) is str and item["label"].strip() != "", f"{at}: `label` must be non-empty text")
        _require(item.get("to") in DESTINATIONS, f"{at}: `to` must be one of {', '.join(DESTINATIONS)}")
        rules.append(StatusRule(item["label"], item["to"]))
    return tuple(rules)


def _expected_of(raw, names: Sequence[str], where: str) -> Dict[str, Dict[str, int]]:
    """Every arc's view and ``no-arc`` must state their counts: a view with nothing to compare against
    would be a check that can only pass."""
    views = (*names, NO_ARC)
    _require(isinstance(raw, dict), f"{where}: `expected_rows` must be a mapping of view → group → count")
    unknown = [view for view in raw if view not in views]
    missing = [view for view in views if view not in raw]
    _require(not unknown, f"{where}: expected_rows names views that are not arcs or {NO_ARC}: {', '.join(map(str, unknown))}")
    _require(not missing, f"{where}: expected_rows states no counts for {', '.join(missing)}")
    for view, groups in raw.items():
        _require(isinstance(groups, dict) and all(type(group) is str and type(count) is int and count >= 0
                                                  for group, count in groups.items()),
                 f"{where}: expected_rows {view!r} must map each group to a count, got {groups!r}")
    return {view: dict(groups) for view, groups in raw.items()}


def _refuse_unknown_keys(mapping: Mapping, known: Sequence[str], where: str) -> None:
    unknown = sorted(str(key) for key in mapping if key not in known)
    _require(not unknown, f"{where}: unknown key(s) {', '.join(unknown)} — it takes {', '.join(known)}")


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise Refusal(message)


# ---- reading the source: through its own register -------------------------------------------------

#: The regions read from the source, by register ROLE (never by a block key the register can tell).
SOURCE_ROLES = ("reading-guide", "current-status", "active-decisions", "user-prefs", "quick-pointers", "tasks-append")
LOG_ROLE = "log-entry"


@dataclass(frozen=True)
class Source:
    """What the dry run reads from the source: each role's block key, write mode and interior, the
    whole task file, and the newest session-log entry's Next (its bullets)."""

    root: Path
    tracking: Path
    keys: Dict[str, str]
    modes: Dict[str, str]
    interiors: Dict[str, str]
    tasks: str
    log_next: Tuple[str, ...]


def read_source(source: Path) -> Source:
    """The source's regions, found as the package finds them: roots, then the register (schema 1),
    then ``locate``. Reads; writes nothing."""
    roots = resolve_roots(source, environ=_without_a_root(os.environ))
    register = _source_register(roots)
    files = register_root(roots, register)
    texts = {role: _read(files / register[role]["file"], role) for role in SOURCE_ROLES}
    log = files / register[LOG_ROLE]["file"] if LOG_ROLE in register else roots.session_log
    return Source(
        root=source, tracking=roots.tracking,
        keys={role: register[role]["locator"]["key"] for role in SOURCE_ROLES},
        modes={role: register[role]["write_mode"] for role in SOURCE_ROLES},
        interiors={role: _interior(register[role], texts[role], role) for role in SOURCE_ROLES},
        tasks=texts["tasks-append"], log_next=_log_next(log),
    )


def _source_register(roots):
    try:
        register = load_register(roots.registry, schemas=(1,))
        check_v1_register_fits(roots, register)
    except (RegistryError, RootError) as exc:
        raise Refusal(f"the source's register cannot be read as schema 1 — {exc}") from exc
    for role in SOURCE_ROLES:
        _require(role in register, f"the source's register has no role {role!r}")
        _require(register[role]["locator"].get("type") == "ref_block",
                 f"the source's role {role!r} is not a block (`ref_block`): the dry run reads it as one")
    return register


def _read(path: Path, role: str) -> str:
    _require(path.is_file(), f"the source's role {role!r} points at a missing file: {path}")
    return fileio.read_text(path)


def _interior(spec: dict, text: str, role: str) -> str:
    try:
        return locate(spec, text).interior
    except LocatorError as exc:
        raise Refusal(f"the source's role {role!r}: {exc}") from exc


def _log_next(log: Path) -> Tuple[str, ...]:
    """The newest session-log entry's Next — its lines under ``### Next``, blank ends trimmed — as
    ``st-resume``'s ``log_next`` step finds it; ``()`` with no log, entry or Next."""
    if not log.is_file():
        return ()
    lines = _extract_next_section(fileio.read_text(log)).split("\n")[1:]  # the entry's heading aside
    if not lines or not lines[0].startswith("### Next"):
        return ()
    body = lines[1:]
    while body and not body[0].strip():
        body.pop(0)
    while body and not body[-1].strip():
        body.pop()
    return tuple(body)


def _without_a_root(environ: Mapping[str, str]) -> Dict[str, str]:
    """``environ`` without ``$SESSION_TRACKING_ROOT``: the source and the baseline are read where their
    own git config, or the default, puts the tracking root — never where this shell points."""
    return {name: value for name, value in environ.items() if name != ENV_VAR}


# ---- the plan: every refusal before a directory exists ----------------------------------------------

@dataclass(frozen=True)
class Digest:
    number: int
    bullet: Bullet


@dataclass(frozen=True)
class ArcSeed:
    """One arc as the scratch repository gets it: its guide rows, its digests (one handoff each), and
    the Next its newest handoff writes."""

    plan: ArcPlan
    rows: Tuple[str, ...]
    digests: Tuple[Digest, ...]
    next_lines: Tuple[str, ...]


@dataclass(frozen=True)
class Split:
    guide: GuideTable
    entries: Tuple[GuideEntry, ...]
    shared_rows: Tuple[str, ...]
    shared_status: Tuple[Bullet, ...]
    watch_list: Tuple[Bullet, ...]
    arcs: Tuple[ArcSeed, ...]
    destinations: Dict[str, int]
    uncarried: Tuple[str, ...]
    expected: Dict[str, Dict[str, int]]

    def handoffs(self) -> List[Tuple[Digest, ArcSeed]]:
        """Every seeded session with its arc, in ascending session number across all arcs."""
        return sorted(((digest, seed) for seed in self.arcs for digest in seed.digests), key=lambda pair: pair[0].number)


def plan_split(table: SplitTable, source: Source) -> Split:
    """The split of ``source`` by ``table``, or a ``Refusal`` — before anything is built."""
    guide = parse_guide(source.interiors["reading-guide"])
    routed_rows = route_rows(guide.rows, table.guide)
    routed = route_status(status_bullets(source.interiors["current-status"]), table.status)
    _refuse_a_session_named_twice(table.arcs)
    digests = _digests_by_label([bullet for bullet, rule in routed if rule.to == DIGEST])
    seeds = tuple(_seed(arc, routed_rows, digests, source.log_next) for arc in table.arcs)
    carried = {DIGEST_LABEL.format(number=digest.number) for seed in seeds for digest in seed.digests}
    return Split(
        guide=guide, entries=table.guide,
        shared_rows=tuple(row for row, entry in routed_rows if entry.home == SHARED),
        shared_status=tuple(bullet for bullet, rule in routed if rule.to == SHARED_STATUS),
        watch_list=tuple(bullet for bullet, rule in routed if rule.to == SHARED_WATCH_LIST),
        arcs=seeds, destinations=dict(Counter(rule.to for _, rule in routed)),
        uncarried=tuple(label for label in digests if label not in carried), expected=table.expected,
    )


def _refuse_a_session_named_twice(arcs: Sequence[ArcPlan]) -> None:
    named: Dict[int, str] = {}
    for arc in arcs:
        for number in arc.sessions:
            _require(number not in named, SESSION_TWICE.format(number=number, first=named.get(number), second=arc.name))
            named[number] = arc.name


def _digests_by_label(bullets: Sequence[Bullet]) -> Dict[str, Bullet]:
    by_label: Dict[str, Bullet] = {}
    for bullet in bullets:
        _require(bullet.label not in by_label, f"two digests in the status region are labelled {bullet.label!r}")
        by_label[bullet.label] = bullet
    return by_label


def _seed(arc: ArcPlan, routed_rows, digests: Mapping[str, Bullet], log_next: Tuple[str, ...]) -> ArcSeed:
    rows = tuple(row for row, entry in routed_rows if entry.home == arc.name)
    seeded = []
    for number in arc.sessions:
        label = DIGEST_LABEL.format(number=number)
        _require(label in digests, SESSION_UNKNOWN.format(arc=arc.name, number=number, label=label))
        seeded.append(Digest(number, digests[label]))
    if not seeded and (rows or arc.next_from_log):
        seeded.append(_opening_handoff(arc))
    _require(log_next or not arc.next_from_log,
             f"arc {arc.name!r} has next_from_log, but the session log's newest entry has no `### Next`")
    return ArcSeed(arc, rows, tuple(seeded), log_next if arc.next_from_log else ())


def _opening_handoff(arc: ArcPlan) -> Digest:
    """The handoff an arc that names no session gets: only a handoff can write its rows and its Next."""
    line = f"- **Opening handoff** — {arc.name} takes its reading-guide rows and its Next from the shared files."
    return Digest(OPENING, Bullet("Opening handoff", (line,)))


# ---- the scratch repository: its register, its files, its resume.yaml -------------------------------

SHARED_CONTEXT, SHARED_TASKS = "context.md", "tasks.md"
ARC_CONTEXT = "arcs/{arc}/context.md"
WATCH_LIST, ARC_GUIDE, ARC_WATCH_LIST, ARC_NEXT = "watch-list", "arc-reading-guide", "arc-watch-list", "arc-next"
#: The shared roles in the order their blocks stand in the shared context file.
CONTEXT_ROLES = ("current-status", WATCH_LIST, "reading-guide", "quick-pointers", "active-decisions", "user-prefs")


def scratch_register(source: Source) -> dict:
    """The scratch repository's schema-2 register — a STAND-IN (module doc). Shared roles keep the
    source's block keys and write modes."""
    def shared(role: str, file: str = SHARED_CONTEXT) -> dict:
        return {"scope": "shared", "file": file, "locator": {"type": "ref_block", "key": source.keys[role]},
                "write_mode": source.modes[role]}

    def of_the_arc(key: str) -> dict:
        return {"scope": "arc", "file": ARC_CONTEXT, "locator": {"type": "ref_block", "key": key}, "write_mode": "replace"}

    roles = {role: shared(role) for role in CONTEXT_ROLES if role != WATCH_LIST}
    roles[WATCH_LIST] = {"scope": "shared", "file": SHARED_CONTEXT, "locator": {"type": "ref_block", "key": "watch-list"},
                         "write_mode": "replace"}
    roles["tasks-append"] = shared("tasks-append", SHARED_TASKS)
    roles["tasks-checkoff"] = {"scope": "shared", "file": SHARED_TASKS, "locator": {"type": "checklist", "scope": "file"},
                               "write_mode": "checkoff"}
    roles.update({ARC_NEXT: of_the_arc("next"), ARC_GUIDE: of_the_arc("reading-guide"),
                  ARC_WATCH_LIST: of_the_arc("watch-list")})
    return {"version": 2, "roles": roles}


def shared_interiors(split: Split, source: Source) -> Dict[str, str]:
    """What each shared block of the scratch context file holds."""
    return {
        "current-status": _lines_text(bullet.text for bullet in split.shared_status),
        WATCH_LIST: _lines_text(bullet.text for bullet in split.watch_list),
        "reading-guide": _guide_text(split.guide, split.shared_rows),
        **{role: source.interiors[role] for role in ("quick-pointers", "active-decisions", "user-prefs")},
    }


def shared_context(register: dict, interiors: Mapping[str, str]) -> str:
    blocks = "\n".join(_block(register["roles"][role], interiors[role]) for role in CONTEXT_ROLES)
    return f"# Shared context — the split dry run's scratch copy\n\n{blocks}"


def _block(spec: dict, interior: str) -> str:
    prefix, key = marker_prefix(spec), spec["locator"]["key"]
    return f"<!-- {prefix}:{key} -->\n{_terminated(interior)}<!-- /{prefix}:{key} -->\n"


def _guide_text(guide: GuideTable, rows: Sequence[str]) -> str:
    """A guide block's interior: the table's header and rule lines, then ``rows``."""
    return _lines_text((guide.header, guide.rule, *rows))


def _lines_text(lines) -> str:
    return "".join(f"{line}\n" for line in lines)


def _terminated(text: str) -> str:
    return text if not text or text.endswith("\n") else text + "\n"


BAR = "═══════════════════════════════════════════════════"
GUIDE_FILTERS = ["^<!-- ", "^$", "^\\*What to read", "^## Pre-Session"]
PLAIN_FILTERS = ["^<!-- ", "^$"]
T_GUIDE_SHARED = "── Pre-session reading guide (shared) ──"
T_GUIDE_ARC = "── Pre-session reading guide (this arc) ──"


def scratch_steps() -> List[dict]:
    """The scratch resume.yaml's steps: today's list (llm's `.claude/resume.yaml`) made schema 2, in
    the Exit's order, EVERY step with a unique title so its output can be cut and measured."""
    def region(role, title, *, filters=PLAIN_FILTERS, **options):
        return {"kind": "region", "role": role, "title": title, "filters": list(filters), "trailing_blank": True,
                "fallback": "(nothing here)", **options}

    return [
        {"kind": "text", "title": "── Banner ──", "lines": [BAR, "  PROJECT RESUME — {date}", BAR], "trailing_blank": True},
        region("current-status", "── Status (shared) ──", head=30, fallback="(no shared status block found)"),
        {"kind": "log_next", "role": ARC_NEXT, "title": "── Last session ──",
         "fallback": "(no Next pointer found in the newest entry)", "trailing_blank": True},
        region("reading-guide", T_GUIDE_SHARED, filters=GUIDE_FILTERS, fallback="(no shared reading guide found)"),
        region(ARC_GUIDE, T_GUIDE_ARC, filters=GUIDE_FILTERS, fallback="(no reading-guide rows in this arc)"),
        region(WATCH_LIST, "── Watch list (shared) ──", fallback="(nothing on the shared watch list)"),
        region(ARC_WATCH_LIST, "── Watch list (this arc) ──", fallback="(nothing on this arc's watch list)"),
        {"kind": "arcs", "title": "── Open arcs ──", "fallback": "(no open arc)", "trailing_blank": True},
        {"kind": "recent_sessions", "title": "── Recent sessions ──", "count": 5, "fallback": "(no session entry)",
         "trailing_blank": True},
        region("quick-pointers", "── Key files ──", fallback="(no quick-pointers block found)"),
        region("active-decisions", "── Active decisions ──", head=12, fallback="(no active-decisions block found)"),
        {"kind": "git_log", "count": 5, "title": "── Recent commits ──", "fallback": "(not a git repo)",
         "trailing_blank": True},
        {"kind": "git_status", "title": "── Uncommitted changes ──", "omit_if_empty": True, "trailing_blank": True},
        {"kind": "text", "title": "── Rule before the preferences ──", "lines": [BAR]},
        {"kind": "region", "role": "user-prefs", "title": "  User preferences:", "title_on_empty": False,
         "filters": PLAIN_FILTERS, "fallback": "  (no user-prefs block found)"},
        {"kind": "text", "title": "── Rule before the counts ──", "lines": [BAR]},
        {"kind": "open_tasks", "title": "── Pending tasks ──", "role": "tasks-append",
         "line": "  {count} items pending — see ref:{key}",
         "fallback": "  (no task block found — see the register's tasks-append role)"},
        {"kind": "ref_keys", "title": "── Ref keys ──",
         "line": "  {count} ref keys available — run: .claude/tools/ref-lookup.sh --list",
         "fallback": "  (ref keys not counted: not a git repository)"},
        {"kind": "text", "title": "── Closing rule ──", "lines": [BAR]},
    ]


def _yaml_text(data) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=float("inf"))


# ---- the engine and the commands it runs -------------------------------------------------------------

#: The launchers the scratch repository is written and read through.
LAUNCHED = {"st-arc": "sessiontracking.arcs.cli", "st-handoff": "sessiontracking.handoff.cli",
            "st-resume": "sessiontracking.resume.cli"}


def build_engine(bin_dir: Path) -> Path:
    """Launchers over THIS tree's src/ in ``bin_dir`` (as ``conftest.st_engine`` writes them)."""
    for command, module in LAUNCHED.items():
        launcher = bin_dir / command
        launcher.write_text("#!/bin/sh\n"
                            f"exec env PYTHONPATH={shlex.quote(str(_SRC))} {shlex.quote(sys.executable)} -m {module} \"$@\"\n")
        launcher.chmod(0o755)
    return bin_dir


def require_launchers(engine: Path) -> None:
    """Each launcher must be found IN ``engine`` — or a missing one would fall through to whatever is
    installed on PATH."""
    for command in LAUNCHED:
        found = shutil.which(command, path=str(engine))
        _require(found is not None and Path(found).parent.resolve() == Path(engine).resolve(),
                 f"the engine directory {engine} has no `{command}` launcher")


def scratch_env(engine: Path) -> Dict[str, str]:
    """The environment of every command run in the scratch repository: PATH starts at ``engine``; no
    ``GIT_*``, no ``$SESSION_TRACKING_ROOT`` (an exported root would send the handoffs' writes
    elsewhere); no global or system git config; a fixed author."""
    env = {name: value for name, value in os.environ.items()
           if not name.startswith("GIT_") and name not in (ENV_VAR, "PYTHONVERBOSE")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="split-dryrun",
               GIT_AUTHOR_EMAIL="split-dryrun@localhost", GIT_COMMITTER_NAME="split-dryrun",
               GIT_COMMITTER_EMAIL="split-dryrun@localhost")
    env["PATH"] = f"{engine}{os.pathsep}{env.get('PATH', os.defpath)}"
    return env


def baseline_env(engine: Path) -> Dict[str, str]:
    """The baseline's environment: the same launchers first on PATH, no ``$SESSION_TRACKING_ROOT``, no
    ``GIT_*`` — but the user's git config kept: the baseline is a real repository, read as it is."""
    env = {name: value for name, value in os.environ.items()
           if not name.startswith("GIT_") and name not in (ENV_VAR, "PYTHONVERBOSE")}
    env["PATH"] = f"{engine}{os.pathsep}{env.get('PATH', os.defpath)}"
    return env


def engine_imported(engine: Path, cwd: Path) -> str:
    """The ``sessiontracking/__init__.py`` the launchers import — read from the interpreter's own
    verbose import trace, not assumed from how the launchers were written."""
    probe = subprocess.run(["st-resume", "--help"], cwd=cwd, env={**scratch_env(engine), "PYTHONVERBOSE": "1"},
                           capture_output=True, encoding="utf-8", errors="replace")
    found = re.search(r"([^\s'\"]*sessiontracking[\\/]__init__\.py)", probe.stderr)
    _require(probe.returncode == 0 and found is not None,
             f"cannot tell which sessiontracking the launchers import (st-resume --help exited {probe.returncode})")
    return found.group(1)


class Scratch:
    """The scratch repository and the commands that write and read it — each run in it, with
    ``scratch_env``. Writes happen through the launchers only."""

    def __init__(self, repo: Path, engine: Path):
        self.repo = repo
        self.env = scratch_env(engine)
        self._last_promote_second: Optional[int] = None
        self.written: List[Tuple[str, object]] = []  # (entry handle, its `written`), in promote order

    # -- running ----------------------------------------------------------------------------------------
    def _run(self, *command: str) -> subprocess.CompletedProcess:
        return subprocess.run(list(command), cwd=self.repo, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str) -> str:
        done = self._run("git", *args)
        _require(done.returncode == 0, f"git {' '.join(args)} failed in the scratch repository: {done.stderr.strip()}")
        return done.stdout

    def _json(self, *command: str) -> dict:
        import json
        done = self._run(*command)
        try:
            return json.loads(done.stdout)
        except ValueError:
            raise Refusal(f"{' '.join(command[:2])} printed no JSON (exit {done.returncode}): "
                          f"{done.stdout.strip()} {done.stderr.strip()}") from None

    # -- the named commands --------------------------------------------------------------------------
    def commit_main(self, paths: Sequence[str]) -> None:
        self.git("init", "-q", "-b", "main")
        self.git("add", "--", *paths)
        self.git("commit", "-q", "-m", "split dry run: the shared tracking files")

    def checkout(self, branch: str) -> None:
        self.git("checkout", "-q", branch)

    def start_arc(self, name: str, key: str) -> str:
        """``st-arc start`` from ``main``; the arc's branch."""
        self.checkout("main")
        started = self._json("st-arc", "start", name, "--key", key, "--from", "main")
        _require(started.get("status") == "committed", f"the engine refused `st-arc start {name} --key {key}`: {started}")
        return started["branch"]

    def base_of(self, role: str, arc: str) -> str:
        fetched = self._run("st-resume", "--region", role, "--arc", arc)
        _require(fetched.returncode == 0 and fetched.stdout.startswith("base: "),
                 f"the engine refused `st-resume --region {role} --arc {arc}`: {fetched.stderr.strip()}")
        return fetched.stdout.split("\n", 1)[0][len("base: "):]

    def hand_off(self, arc: str, payload: str, payload_file: Path) -> str:
        """Stage and promote one handoff of ``arc``; its entry's handle. The promote waits until the
        clock has passed the previous promote's second."""
        payload_file.parent.mkdir(parents=True, exist_ok=True)
        payload_file.write_bytes(payload.encode("utf-8"))
        staged = self._json("st-handoff", "--payload", str(payload_file), "--arc", arc)
        _require(staged.get("status") == "stage_ok", f"the engine refused the handoff of {arc!r} at stage: {staged}")
        self._wait_past_the_last_promote()
        before = time.time()
        done = self._json("st-handoff", "--id", staged["handle"])
        self._last_promote_second = int(max(before, time.time()))
        _require(done.get("status") == "committed", f"the engine refused the handoff of {arc!r} at promote: {done}")
        return done["entry"]

    def summary(self, arc: Optional[str] = None) -> str:
        done = self._run("st-resume", *([arc] if arc else []))
        _require(done.returncode == 0, f"the engine refused `st-resume {arc or ''}`: {done.stderr.strip()}")
        return done.stdout

    def _wait_past_the_last_promote(self) -> None:
        while self._last_promote_second is not None and time.time() < self._last_promote_second + 1 + CLOCK_STEP:
            time.sleep(0.05)


# ---- building it --------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Built:
    branches: Dict[str, str]                    # arc → its branch
    handoffs: Tuple[Tuple[int, str, str], ...]  # (session number, arc, entry handle), in promote order


def build_scratch(scratch: Scratch, split: Split, source: Source) -> Built:
    """``main`` with the shared files, then each arc started and handed off — launchers only."""
    roots = resolve_roots(scratch.repo, environ=_without_a_root(os.environ))
    register = scratch_register(source)
    files = {roots.registry: _yaml_text(register), roots.resume_config: _yaml_text({"version": 1, "steps": scratch_steps()}),
             roots.tracking / SHARED_CONTEXT: shared_context(register, shared_interiors(split, source)),
             roots.tracking / SHARED_TASKS: source.tasks, scratch.repo / ".gitignore": ".claude/local/\n"}
    for path, text in files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    loaded = _prove_the_shared_blocks(roots, shared_interiors(split, source))
    scratch.commit_main([str(path.relative_to(scratch.repo)) for path in files])
    branches = {seed.plan.name: scratch.start_arc(seed.plan.name, seed.plan.key) for seed in split.arcs}
    handoffs = tuple(_hand_off(scratch, roots, loaded, split.guide, digest, seed, branches)
                     for digest, seed in split.handoffs())
    _require_ascending_timestamps(handoffs)
    scratch.checkout("main")
    return Built(branches, tuple((number, arc, handle) for number, arc, handle, _ in handoffs))


def _prove_the_shared_blocks(roots, interiors: Mapping[str, str]):
    """Locate every shared block of the written files with the package's own locator, before any
    launcher runs; the register as the package loads it."""
    register = load_register(roots.registry, schemas=(2,))
    for role, interior in interiors.items():
        found = locate(register[role], fileio.read_text(roots.tracking / register[role]["file"])).interior
        if found != _terminated(interior):
            raise RuntimeError(f"tool bug: the scratch block of {role!r} does not read back as written")
    return register


def _hand_off(scratch: Scratch, roots, register, guide: GuideTable, digest: Digest, seed: ArcSeed,
              branches) -> Tuple[int, str, str, object]:
    """One seeded session's handoff on its arc's branch: the arc's guide rows with its FIRST, its Next
    with its NEWEST. ``(number, arc, handle, written)`` — ``written`` read back from the entry."""
    arc = seed.plan.name
    scratch.checkout(branches[arc])
    sections = ""
    if digest == seed.digests[0] and seed.rows:
        sections += _block_section(ARC_GUIDE, scratch.base_of(ARC_GUIDE, arc), _guide_text(guide, seed.rows))
    if digest == seed.digests[-1] and seed.next_lines:
        sections += _block_section(ARC_NEXT, scratch.base_of(ARC_NEXT, arc), _lines_text(seed.next_lines))
    handle = scratch.hand_off(arc, _payload(digest, sections), roots.tracking / "local" / "split-dryrun-payload.md")
    return digest.number, arc, handle, _newest_entry_written(roots.tracking / arc_sessions_folder(register, arc), handle)


def _newest_entry_written(sessions: Path, handle: str):
    """The ``written`` of the newest entry in ``sessions`` — which must be ``handle``'s."""
    names = [path.name for path in sessions.iterdir() if path.suffix == ".md" and number_of(path.name)]
    newest = sessions / max(names, key=number_of)
    try:
        entry = parse_entry(fileio.read_text(newest), source=str(newest))
    except EntryError as exc:
        raise Refusal(f"the entry the engine wrote cannot be read back: {exc}") from exc
    if entry.handle != handle:
        raise RuntimeError(f"tool bug: the newest entry in {sessions} is {entry.handle}, not {handle}")
    return entry.written


def _block_section(role: str, base: str, content: str) -> str:
    return f"\n## role: {role} base: {base}\n{_terminated(content)}"


def _payload(digest: Digest, sections: str) -> str:
    """A schema-2 payload: the digest's label as the title, its words as the entry's summary."""
    return (f"---\nsession_title: {digest.bullet.label}\n---\n## role: log-entry\n\n### summary\n"
            f"{digest.bullet.after_label()}\n\n### what_was_done\n- seeded by the split dry run from the status "
            f"digest {digest.bullet.label!r}\n{sections}")


def _require_ascending_timestamps(handoffs) -> None:
    """The entries' ``written``, in promote order, must be strictly ascending: the recent-sessions view
    sorts on it alone, and two in one second would list in an arbitrary order."""
    for (_, _, earlier, then), (_, _, later, now) in zip(handoffs, handoffs[1:]):
        _require(now > then, f"entries {earlier} and {later} were written in the same second ({now.isoformat()}): "
                             f"the recent-sessions view could list them in either order")


# ---- measuring: from st-resume's OUTPUT only -----------------------------------------------------------

@dataclass(frozen=True)
class Run:
    """One summary as printed: cut into its steps' sections, with the reading-guide rows it shows —
    ``(group, title)``, in output order, from the data rows of its two guide sections."""

    view: str
    read_on: str
    output: str
    sections: Tuple[Section, ...]
    rows: Tuple[Tuple[str, str], ...]

    @property
    def label(self) -> str:
        return f"{self.view} ({self.read_on})"

    @property
    def byte_count(self) -> int:
        return len(self.output.encode("utf-8"))

    def counts(self) -> Dict[str, int]:
        return dict(Counter(group for group, _ in self.rows))


def read_run(view: str, read_on: str, output: str, titles: Sequence[str], guide_titles: Sequence[str],
             entries: Sequence[GuideEntry]) -> Run:
    sections = cut_sections(output, titles)
    _require(sum(section.byte_count for section in sections) == len(output.encode("utf-8")),
             f"the summary of {view} ({read_on}) does not end with a newline: its sections cannot be measured")
    rows = tuple(row for section in sections if section.title in guide_titles for row in table_rows(section.lines))
    return Run(view, read_on, output, sections, attribute_rows(rows, entries))


def measure_split(scratch: Scratch, split: Split, built: Built) -> Tuple[Run, ...]:
    """Each arc's summary on its own branch and from ``main`` (read from its ref), then the summary
    with no arc, on ``main``."""
    titles = [step["title"] for step in scratch_steps()]

    def read(view: str, read_on: str, output: str) -> Run:
        return read_run(view, read_on, output, titles, (T_GUIDE_SHARED, T_GUIDE_ARC), split.entries)

    runs = []
    for seed in split.arcs:
        arc = seed.plan.name
        scratch.checkout(built.branches[arc])
        runs.append(read(arc, ON_ITS_BRANCH, scratch.summary(arc)))
        scratch.checkout("main")
        runs.append(read(arc, ON_MAIN, scratch.summary(arc)))
    runs.append(read(NO_ARC, ON_MAIN, scratch.summary()))
    return tuple(runs)


def measure_baseline(baseline: Path, engine: Path, entries: Sequence[GuideEntry]) -> Run:
    """Today's summary at ``baseline``, read-only, cut on its OWN resume.yaml's titles (an untitled step
    falls in the section before it)."""
    env = baseline_env(engine)
    roots = resolve_roots(baseline, environ=env)
    try:
        steps = load_resume_config(roots.resume_config).steps
    except ResumeConfigError as exc:
        raise Refusal(f"the baseline's resume.yaml cannot be read — {exc}") from exc
    done = subprocess.run(["st-resume"], cwd=baseline, env=env, capture_output=True, encoding="utf-8")
    _require(done.returncode == 0, f"st-resume refused at the baseline {baseline}: {done.stderr.strip()}")
    titles = [step.title for step in steps if step.title]
    guide = [step.title for step in steps if step.title and step.role == "reading-guide"]
    return read_run("baseline", str(baseline), done.stdout, titles, guide, entries)


def mismatches_of(runs: Sequence[Run], expected: Mapping[str, Mapping[str, int]]) -> Tuple[str, ...]:
    """One line per group whose count in a run differs from the table's — a group the table does not
    name is expected 0."""
    found = []
    for run in runs:
        want, got = expected[run.view], run.counts()
        for group in [*want, *(group for group in got if group not in want)]:
            if want.get(group, 0) != got.get(group, 0):
                found.append(f"MISMATCH {run.label}: {group} expected {want.get(group, 0)}, found {got.get(group, 0)}")
    return tuple(found)


def disagreements_of(runs: Sequence[Run]) -> Tuple[str, ...]:
    """One line per arc whose two read paths show different rows (as multisets of row titles)."""
    by = {(run.view, run.read_on): run for run in runs}
    found = []
    for (view, read_on), own in by.items():
        if read_on != ON_ITS_BRANCH:
            continue
        mine, main = Counter(own.rows), Counter(by[(view, ON_MAIN)].rows)
        if mine != main:
            found.append(f"DISAGREE {view}: only on its branch {sorted((mine - main).elements())}; "
                         f"only on main {sorted((main - mine).elements())}")
    return tuple(found)


# ---- the result and its report -----------------------------------------------------------------------

@dataclass(frozen=True)
class Result:
    engine: str
    runs: Tuple[Run, ...]
    baseline: Run
    mismatches: Tuple[str, ...]
    disagreements: Tuple[str, ...]
    report: str

    @property
    def exit_code(self) -> int:
        return EXIT_DIFFERS if self.mismatches or self.disagreements else EXIT_MET

    def on_its_branch(self, arc: str) -> Run:
        return self._run(arc, ON_ITS_BRANCH)

    def from_main(self, arc: str) -> Run:
        return self._run(arc, ON_MAIN)

    def without_an_arc(self) -> Run:
        return self._run(NO_ARC, ON_MAIN)

    def _run(self, view: str, read_on: str) -> Run:
        return next(run for run in self.runs if (run.view, run.read_on) == (view, read_on))


@dataclass(frozen=True)
class Facts:
    """Everything the report states, gathered by ``dry_run``."""

    table: Path
    source: Source
    baseline: Run
    engine: str
    scratch: Path
    kept: bool
    split: Split
    built: Built
    runs: Tuple[Run, ...]
    mismatches: Tuple[str, ...]
    disagreements: Tuple[str, ...]


STAND_INS = (
    "each seeded entry's summary is its session's hand-written digest (the words after its bold label), "
    "its title the label; an arc that names no session has one opening entry of one sentence",
    "the watch list is kept whole and shared; every arc's own watch list stays as `st-arc start` made it, empty",
    "an arc's Next is a region (arc-next) its newest handoff writes — the engine refuses a `next` slot in an "
    "arc's entry — and the `log_next` step names it, so `Last session` shows the entry's heading line, then "
    "that region",
    "the scratch resume.yaml is today's step list made schema 2, in the Exit's order, every step titled "
    "(a title is a line of bytes today's untitled steps do not print)",
    "role names watch-list, arc-reading-guide, arc-watch-list, arc-next and one shared file, context.md, "
    "are this tool's, not step 5.2's",
    "the scratch repository holds the tracking files only: `ref_keys` counts its ref blocks, `git_log` its commits",
    "`recent_sessions` shows the newest 5 entries across arcs (its default `count:`): with the seeded digests that "
    "is the same five for every summary, so an arc whose sessions are all older sees none of its own there",
)


def render_report(facts: Facts) -> str:
    lines = [f"split dry run — table {facts.table}",
             f"source:   {facts.source.root} (register schema 1, tracking root {facts.source.tracking})",
             f"baseline: {facts.baseline.read_on}",
             f"engine:   launchers import sessiontracking from {facts.engine}",
             f"          this tool imports sessiontracking from {sessiontracking.__file__}",
             f"scratch:  {facts.scratch} ({'kept' if facts.kept else 'removed at exit'})", ""]
    lines += _split_lines(facts.split, facts.built)
    lines += _count_lines(facts.runs, facts.mismatches, facts.disagreements)
    lines += _size_lines((facts.baseline, *facts.runs))
    lines += ["", "stand-ins the numbers rest on:", *(f"  - {stand_in}" for stand_in in STAND_INS),
              f"  - {len(facts.split.uncarried)} digest(s) no arc names, not carried: {', '.join(facts.split.uncarried) or 'none'}",
              "", _verdict(facts)]
    return "\n".join(lines) + "\n"


def _split_lines(split: Split, built: Built) -> List[str]:
    homes = Counter(entry.home for entry in split.entries)
    status = ", ".join(f"{to} {split.destinations.get(to, 0)}" for to in DESTINATIONS)
    handoffs = ", ".join(f"{_session_name(number)} → {arc} {handle}" for number, arc, handle in built.handoffs)
    return ["the split, from the source's own files:",
            f"  reading guide: {len(split.guide.rows)} rows — " + ", ".join(f"{home} {n}" for home, n in homes.items()),
            f"  status: {sum(split.destinations.values())} bullets — {status}",
            f"  handoffs, in session order: {handoffs or 'none'}", ""]


def _session_name(number: int) -> str:
    return "opening" if number == OPENING else DIGEST_LABEL.format(number=number)


def _count_lines(runs: Sequence[Run], mismatches: Sequence[str], disagreements: Sequence[str]) -> List[str]:
    lines = ["reading-guide rows in st-resume's output (data rows of the two guide sections; header and rule "
             "lines excluded):"]
    for run in runs:
        groups = " · ".join(f"{group} {count}" for group, count in run.counts().items()) or "none"
        lines.append(f"  {run.label:<36} {len(run.rows):>4}  {groups}")
    lines += [f"  {line}" for line in (*mismatches, *disagreements)]
    if not disagreements:
        lines.append("  the two read paths of every arc show the same rows")
    return lines + [""]


def _size_lines(runs: Sequence[Run]) -> List[str]:
    lines = ["summary size in bytes, step by step (a section: its title line, its lines, its blank):"]
    for run in runs:
        counted = f", {len(run.rows)} guide rows" if run.view == "baseline" else ""
        lines.append(f"  {run.label}: {run.byte_count}{counted}")
        lines += [f"    {section.byte_count:>7}  {section.title.strip()}" for section in run.sections]
    return lines


def _verdict(facts: Facts) -> str:
    if facts.mismatches or facts.disagreements:
        return f"result: exit {EXIT_DIFFERS} — {len(facts.mismatches)} count(s) differ, {len(facts.disagreements)} arc(s) disagree"
    return f"result: exit {EXIT_MET} — every expected count met; both read paths of every arc agree"


# ---- the run ---------------------------------------------------------------------------------------------

def dry_run(table_path, source, *, engine: Path, baseline=None, keep=None) -> Result:
    """The whole dry run; a ``Refusal`` for anything refused. ``engine`` holds the launchers."""
    table_path, source = Path(table_path), Path(source).absolute()
    baseline = Path(baseline).absolute() if baseline else source
    files = read_source(source)
    split = plan_split(load_split_table(table_path), files)
    keep = _checked_keep(keep, source, baseline)
    require_launchers(engine)
    baseline_run = measure_baseline(baseline, engine, split.entries)
    with _scratch_repository(keep) as repo:
        scratch = Scratch(repo, engine)
        imported = engine_imported(engine, repo)
        built = build_scratch(scratch, split, files)
        runs = measure_split(scratch, split, built)
    facts = Facts(table_path, files, baseline_run, imported, repo, keep is not None, split, built, runs,
                  mismatches_of(runs, split.expected), disagreements_of(runs))
    return Result(imported, runs, baseline_run, facts.mismatches, facts.disagreements, render_report(facts))


def _checked_keep(keep, source: Path, baseline: Path) -> Optional[Path]:
    """``--keep``: absent or an empty folder, outside the source, the baseline and this repository."""
    if keep is None:
        return None
    keep = Path(keep)
    for what, where in (("source", source), ("baseline", baseline), ("repository this tool lives in", _THIS_REPOSITORY)):
        _require(not _is_inside(keep.resolve(), Path(where).resolve()), KEEP_INSIDE.format(keep=keep, what=what, where=where))
    _require(not keep.exists() or (keep.is_dir() and not any(keep.iterdir())), f"--keep {keep} must be absent or an empty folder")
    return keep.absolute()


def _is_inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


class _scratch_repository:
    """The scratch repository's folder: ``keep`` (made, and left), or a temporary one removed at exit."""

    def __init__(self, keep: Optional[Path]):
        self.keep = keep

    def __enter__(self) -> Path:
        self.path = self.keep or Path(tempfile.mkdtemp(prefix="split-dryrun-"))
        self.path.mkdir(parents=True, exist_ok=True)
        return self.path

    def __exit__(self, *exc) -> None:
        if self.keep is None:
            shutil.rmtree(self.path, ignore_errors=True)


def _parse_args(argv) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="split-dryrun", description="Render a schema-1 repository's tracking files into "
                                     "a scratch schema-2 repository and count what each arc's summary shows.")
    parser.add_argument("--split", required=True, type=Path, help="the split table (YAML, version 1)")
    parser.add_argument("--source", type=Path, default=_THIS_REPOSITORY,
                        help="the repository whose schema-1 tracking is rendered; default: this one")
    parser.add_argument("--baseline", type=Path, default=None, help="where today's summary is measured; default: the source")
    parser.add_argument("--keep", type=Path, default=None, help="build the scratch repository here and leave it")
    return parser.parse_args(argv)


def main(argv=None, *, engine: Optional[Path] = None, out: TextIO = None, err: TextIO = None) -> int:
    """The command line. ``engine``: a folder of launchers (tests pass ``conftest.st_engine``); without
    it, launchers over this tree's src/ are written to a temporary folder."""
    out, err = out or sys.stdout, err or sys.stderr
    args = _parse_args(argv)
    try:
        if engine is not None:
            result = dry_run(args.split, args.source, engine=engine, baseline=args.baseline, keep=args.keep)
        else:
            with tempfile.TemporaryDirectory(prefix="split-dryrun-engine-") as bin_dir:
                result = dry_run(args.split, args.source, engine=build_engine(Path(bin_dir)),
                                 baseline=args.baseline, keep=args.keep)
    except Refusal as exc:
        print(f"split-dryrun: refused — {exc}", file=err)
        return EXIT_REFUSED
    out.write(result.report)
    return result.exit_code


if __name__ == "__main__":
    from sessiontracking.console import use_utf8_output
    use_utf8_output()
    raise SystemExit(main())
