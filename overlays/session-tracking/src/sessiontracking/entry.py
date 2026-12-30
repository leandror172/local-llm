"""Session entries — one file per handoff (session-arcs step 1.6; ARC-D5, ARC-D6, AB-D15, AB-D19,
AB-D20).

Where register schema 1 prepends every session to one ``session-log.md``, schema 2 writes each as a
file of its own: ``arcs/<name>/sessions/<NNN>-<slug>.md`` for an arc, ``sessions/<NNN>-<slug>.md``
outside one (AB-D15). An arc has one writer, so a file per entry never conflicts at merge.

**The file** is YAML frontmatter between two ``---`` lines, then the entry's sections:

- ``handle`` — ``KEY#N`` for an arc (``P3#3``), ``sN`` outside one (``s144``) (ARC-D5);
- ``title`` — one line;
- ``written`` — when the handoff ran, WITH its UTC offset: the cross-arc view sorts by it (ARC-D5),
  and a date alone would leave same-day entries of different arcs unordered (AB-D20);
- ``summary`` — one paragraph, authored once at handoff. A later session may correct it in place,
  with a dated note (ARC-D6 item 1) — so it is ALWAYS written as a block, which a person edits
  without getting any quoting right: as a plain value, a summary holding ``: `` or `` #`` would be
  quoted, and the correction would have to be too.

**Numbers.** An arc's next number is its highest entry file's plus one (AB-D20) — one source, and
nothing stored that the folder tells. Outside an arc it comes from ``sessions/LATEST``, which holds
the newest entry's stem and is rewritten by every no-arc handoff: two branches minting one number
change that line differently, so their merge conflicts (AB-D15) — where two new entry FILES would
merge cleanly, with a duplicate handle.

**Unknown fields are refused, and every value is checked for its exact type** — as ``arc.py`` does,
and for its reason: YAML types a value by its spelling. Measured (PyYAML 6.0.3): ``handle: P3 #3``
loads as ``P3`` (a comment), ``title: NO`` as ``False``, an unquoted ``written:`` as a ``datetime``
that is aware only when it spells an offset.

This module reads and formats; it writes nothing. The handoff creates the file (``handoff/``), and
resume's views read it (step 2.2) — so it sits beside ``arc.py``, importing neither of them.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

import yaml

from sessiontracking import fileio
from sessiontracking.arc import validate_key

#: Every frontmatter field, in the order ``dump_entry`` writes them. All are required.
FIELDS = ("handle", "title", "written", "summary")
#: ``KEY#N`` — the key by ARC-D13's format, the number without padding.
ARC_HANDLE = re.compile(r"[A-Z][A-Z0-9]{1,5}#[1-9][0-9]*")
#: ``sN`` — a session outside any arc.
NO_ARC_HANDLE = re.compile(r"s[1-9][0-9]*")
#: Entry numbers are padded to this width in a file name, never in a handle.
NUMBER_WIDTH = 3
#: The longest slug a file name carries.
SLUG_MAX = 40
#: The pointer to the newest entry of the sessions outside any arc, beside those entries.
LATEST = "LATEST"
#: ``sessions/LATEST`` holds one entry stem: a number, then optionally ``-`` and a slug.
_LATEST_LINE = re.compile(r"([0-9]+)(?:-[a-z0-9]+)*")
#: A name that starts like an entry's: digits, then ``-``, ``.`` or nothing.
_LEADING_NUMBER = re.compile(r"([0-9]+)(?=[-.]|$)")
_FENCE = "---"


class EntryError(Exception):
    """A session entry, a handle or a ``LATEST`` file this package will not read or write."""


@dataclass(frozen=True)
class Entry:
    """One session entry. Constructing one validates it, so an ``Entry`` that exists is one
    ``parse_entry`` would read back."""

    handle: str
    title: str
    written: datetime
    summary: str
    body: str = ""

    def __post_init__(self) -> None:
        for name in ("handle", "title", "summary"):
            _require_text(name, getattr(self, name))
        if not (ARC_HANDLE.fullmatch(self.handle) or NO_ARC_HANDLE.fullmatch(self.handle)):
            raise EntryError(
                f"handle {self.handle!r}: must be KEY#N for an arc (P3#3) or sN outside one (s144)")
        if "\n" in self.title or "\r" in self.title:
            raise EntryError(f"title {self.title!r}: must be one line")
        if not isinstance(self.written, datetime):
            raise EntryError(
                f"written {self.written!r} ({type(self.written).__name__}): must be a timestamp "
                f"with its UTC offset, such as 2026-12-06T14:03:22+00:00")
        if self.written.utcoffset() is None:
            raise EntryError(
                f"written {self.written.isoformat()!r}: needs its UTC offset (…+00:00) — entries "
                f"of different arcs are ordered by it")
        if not isinstance(self.body, str):
            raise EntryError(f"body {self.body!r}: must be text")


@dataclass(frozen=True)
class EntrySlots:
    """What a handoff payload says about the session — the summary, and each section's content.
    Which slots a handoff requires depends on its arc, so the payload's validation decides."""

    summary: str = ""
    what_was_done: List[str] = field(default_factory=list)
    context: str = ""
    decisions: List[str] = field(default_factory=list)
    next: List[str] = field(default_factory=list)
    gotchas: List[str] = field(default_factory=list)


# ---- handles, slugs, file names -----------------------------------------------------------------

def handle_for(key: Optional[str], number: int) -> str:
    """``KEY#N`` for the arc whose key is ``key``; ``sN`` when ``key`` is ``None`` (no arc)."""
    if type(number) is not int or number < 1:
        raise EntryError(f"entry number {number!r}: must be a whole number, 1 or more")
    if key is None:
        return f"s{number}"
    validate_key(key)
    return f"{key}#{number}"


def slug(title: str) -> str:
    """What ``title`` becomes in an entry's file name: ``Fix the parser`` -> ``fix-the-parser``.

    The contract ``tests/test_entry.py`` pins, whatever the rule inside it:

    - only lowercase ASCII letters, digits and SINGLE dashes — safe in a file name on Linux, macOS,
      Windows and OneDrive, and the same characters ``sessions/LATEST`` accepts;
    - no dash at either end, **also after the cut** (v11's archive name cut first and kept one);
    - at most ``SLUG_MAX`` characters;
    - the same title always gives the same slug;
    - ``""`` is a legal answer — the file is then named by its number alone.

    The rule: lowercase; accented letters lose their accents (``Sessão`` -> ``sessao``) and
    compatibility forms unfold (a ligature, a full-width digit); every run of anything else — a
    letter with no ASCII base included — becomes one dash; then the cut, at ``SLUG_MAX`` exactly.
    """
    # Lowercase BEFORE decomposing: `İ`.lower() is `i` plus a combining dot, which must then go.
    decomposed = unicodedata.normalize("NFKD", title.lower())
    unaccented = "".join(char for char in decomposed if not unicodedata.combining(char))
    dashed = re.sub(r"[^a-z0-9]+", "-", unaccented).strip("-")
    return dashed[:SLUG_MAX].rstrip("-")


def entry_stem(number: int, title: str) -> str:
    """An entry's file name without ``.md``: the padded number, then ``-<slug>`` when there is one.
    It is also what ``sessions/LATEST`` holds."""
    if type(number) is not int or number < 1:
        raise EntryError(f"entry number {number!r}: must be a whole number, 1 or more")
    padded = f"{number:0{NUMBER_WIDTH}d}"
    text = slug(title)
    return f"{padded}-{text}" if text else padded


def number_of(name: str) -> Optional[int]:
    """The entry number a file name or a stem starts with; ``None`` when it starts with none.

    Deliberately loose about what FOLLOWS the number (``003-Fix.MD``, ``003-x.md.st-tmp``): the
    answer feeds ``highest_number``, where a name missed would let its number be minted twice. A name
    counted by mistake, when it is the highest, stops the handoff (``what_is_no_entry``) — or, a write cut off, costs
    a skipped number.
    """
    match = _LEADING_NUMBER.match(name)
    if not match or int(match.group(1)) < 1:
        return None
    return int(match.group(1))


def highest_number(sessions: Path) -> int:
    """The highest entry number among the FILES in ``sessions``; 0 when there is none, or no such
    folder. Compared as numbers: ``1000-x.md`` is after ``999-y.md``."""
    if not sessions.is_dir():
        return 0
    return max((number_of(path.name) or 0 for path in sessions.iterdir() if path.is_file()), default=0)


def what_is_no_entry(sessions: Path, number: int) -> Optional[Tuple[str, str]]:
    """``(name, why)`` of a file in ``sessions`` that carries ``number`` in its name and is no entry, when NO entry
    carries it; else ``None``. Asked of the highest number, which the next entry is counted from: ``2026-12-24-notes.md``
    made the next one 2027 for good (T-282). A write cut off (``*.st-tmp``) is the engine's own: a skipped number."""
    if not sessions.is_dir():
        return None
    carriers = [path for path in sorted(sessions.iterdir()) if number_of(path.name) == number and path.is_file()
                and not path.name.endswith(fileio.TMP_SUFFIX)]
    found = [(path.name, _why_no_entry(path)) for path in carriers]
    return None if not found or any(not why for _, why in found) else found[0]


def _why_no_entry(path: Path) -> str:
    try:
        text = fileio.read_text(path)
        if text.startswith("\ufeff"):
            return "it begins with a byte-order mark, which hides its first line: save it as UTF-8 without one"
        parse_entry(text, source=path.name)
    except (EntryError, UnicodeDecodeError) as exc:
        return str(exc)
    except OSError as exc:
        return f"it cannot be read: {exc.strerror or exc}"
    return ""


# ---- sessions/LATEST ----------------------------------------------------------------------------

def parse_latest(text: str, *, source: str) -> int:
    """The entry number ``sessions/LATEST`` names. The file is one line holding one entry stem;
    anything else is refused — above all the text of an unresolved merge, which is what the file
    turns into when two branches minted the same number."""
    line = text[:-1] if text.endswith("\n") else text
    match = _LATEST_LINE.fullmatch(line)
    if not match or int(match.group(1)) < 1:
        raise EntryError(
            f"{source}: must be one line naming the newest entry (such as 144-fix-the-parser), "
            f"got {text!r} — if a merge left conflict markers here, two branches minted the same "
            f"session number: keep both entry files, renumber one, and write the higher stem here")
    return int(match.group(1))


def latest_number(path: Path) -> int:
    """The number in the ``LATEST`` file at ``path``; 0 when there is no such file — no entry yet."""
    try:
        text = fileio.read_text(path)
    except FileNotFoundError:
        return 0
    return parse_latest(text, source=str(path))


# ---- the entry's sections -----------------------------------------------------------------------

def render_body(slots: EntrySlots) -> str:
    """The entry's sections, in v11's order and wording; a slot with nothing in it has no section.
    The summary is not here — it is frontmatter. Ends with one newline, or is empty."""
    parts: List[str] = []
    if slots.context:
        parts.append(f"### Context\n\n{slots.context}\n")
    for heading, items in (("What Was Done", slots.what_was_done), ("Decisions Made", slots.decisions),
                           ("Next", slots.next), ("Gotchas", slots.gotchas)):
        if items:
            parts.append(f"### {heading}\n\n" + "".join(f"- {item}\n" for item in items))
    return "\n".join(parts)


# ---- the file -----------------------------------------------------------------------------------

class _Dumper(yaml.SafeDumper):
    """``safe_dump``'s quoting, with two spellings chosen for a file people read and correct."""


class _Block(str):
    """Text to write as a literal block, whatever it holds."""


def _represent_block(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    # Where YAML cannot write a block (a line ending in a space, a tab) the emitter falls back to a
    # quoted scalar by itself — measured; it still reads back equal.
    return dumper.represent_scalar("tag:yaml.org,2002:str", str(value), style="|")


def _represent_timestamp(dumper: yaml.SafeDumper, value: datetime) -> yaml.ScalarNode:
    # ISO 8601 with the `T`; PyYAML's own spelling puts a space there.
    return dumper.represent_scalar("tag:yaml.org,2002:timestamp", value.isoformat())


_Dumper.add_representer(_Block, _represent_block)
_Dumper.add_representer(datetime, _represent_timestamp)


def dump_entry(entry: Entry) -> str:
    """The entry file's text: the frontmatter in ``FIELDS`` order, one blank line, the body. The same
    entry always yields the same text."""
    fields = {name: getattr(entry, name) for name in FIELDS} | {"summary": _Block(entry.summary)}
    front = yaml.dump(fields, Dumper=_Dumper, sort_keys=False,
                      allow_unicode=True, default_flow_style=False, width=float("inf"))
    return f"{_FENCE}\n{front}{_FENCE}\n" + (f"\n{entry.body}" if entry.body else "")


def parse_entry(text: str, *, source: str) -> Entry:
    """Read one entry from its TEXT — from a file, or from ``git show <ref>:<path>`` (step 2.2).
    ``source`` names where the text came from; every refusal starts with it."""
    try:
        return _parse(text)
    except EntryError as exc:
        raise EntryError(f"{source}: {exc}") from exc


def _parse(text: str) -> Entry:
    front, body = _split(text)
    try:
        data = yaml.safe_load(front)
    except (yaml.YAMLError, ValueError) as exc:  # ValueError: a month 13 raises from INSIDE safe_load
        raise EntryError(f"frontmatter is not readable as YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise EntryError("frontmatter is not a mapping of fields")
    # str(): an unquoted `on:` KEY loads as True, and sorted() cannot order a bool against a str.
    unknown = sorted(str(key) for key in data if key not in FIELDS)
    if unknown:
        raise EntryError(f"frontmatter contains unknown fields: {', '.join(unknown)}")
    missing = [name for name in FIELDS if name not in data]
    if missing:
        raise EntryError(f"frontmatter is missing required fields: {', '.join(missing)}")
    written = data["written"]
    if isinstance(written, str):  # quoted in the file; unquoted, YAML has already made a datetime
        try:
            data["written"] = datetime.fromisoformat(written)
        except ValueError as exc:
            raise EntryError(
                f"written {written!r}: not a timestamp such as 2026-12-06T14:03:22+00:00") from exc
    return Entry(body=body, **data)


def _split(text: str) -> tuple:
    """``(frontmatter, body)``. The first line must be ``---`` and the next line that is exactly
    ``---`` closes the frontmatter — the rule YAML itself has, so a ``---`` inside a summary block
    (indented) or anywhere in the body is content."""
    lines = text.split("\n")
    if lines[0].rstrip() != _FENCE:
        raise EntryError("no frontmatter: the first line must be ---")
    for index in range(1, len(lines)):
        if lines[index].rstrip() == _FENCE:
            rest = "\n".join(lines[index + 1:])
            return "\n".join(lines[1:index]), rest[1:] if rest.startswith("\n") else rest
    raise EntryError("the frontmatter is never closed by a --- line")


def _require_text(name: str, value: object) -> None:
    if value is None:
        raise EntryError(
            f"{name} is required, but YAML read it as null (empty, `~` or an unquoted `null`); "
            f"give a value, and quote it if it is one of those words")
    if not isinstance(value, str):
        raise EntryError(
            f"{name} {value!r} ({type(value).__name__}): must be text; if it was written unquoted "
            f"in YAML, quote it")
    if not value.strip():
        raise EntryError(f"{name} {value!r}: must not be empty")
