"""One tracking arc's metadata — its ``arc.yaml`` (session-arcs step 1.1; ARC-D8, ARC-D13, AB-D14).

The folder ``arcs/<name>/`` names the arc. ``arc.yaml`` stores only what neither that folder nor git
can tell (ARC-D8):

- ``key`` — mints the arc's session handles and task ids (ARC-D5): uppercase ASCII letters and
  digits, 2-6 characters, starting with a letter (ARC-D13). This module checks the FORMAT only; the
  refusals at creation (another arc's key, a ``KEY-N`` prefix already in tracked text, a reserved
  key) belong to ``st-arc`` (step 1.8).
- ``status`` — ``open`` or ``closed``, a human decision (ARC-D8).
- ``branch`` — the arc's CURRENT branch. Whether it exists, is ahead, or is merged is derived at
  resume time, never stored.
- ``created`` — a calendar date.
- optional ``title`` — free display text (AB-D14); when absent, a view shows the folder name.
- optional ``phase`` — the per-arc home of the session log's "Current Layer" (ARC-D6 item 4).
- optional ``last_handoff_head`` — the harvest boundary (step 1.6): a full lowercase commit id.
- optional ``ticket`` — an external ticket id (ARC-D5).

There is no ``worktree``: an arc binds a branch, and a worktree is only one place to check it out
(ARC-D11); ``git worktree list`` derives it (AB-D14).

**Unknown fields are refused, never ignored.** An ignored typo (``stauts:``) loses its value, and an
older package that dropped a field a newer one wrote would erase it at the next rewrite.

**YAML types values by their spelling, so a hand edit can change a type.** Unquoted, ``key: NO``
loads as ``False``, ``ticket: 0123`` as the integer 83, ``created: 2026-12-03 10:00:00`` as a
timestamp — and ``created: 2026-13-01`` raises ``ValueError``, not a YAML error. Every field is
checked for its exact type, and the refusal says to quote the value. ``dump_arc`` writes through
``yaml.safe_dump``, which quotes such strings itself, so whatever this module writes reads back equal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import yaml

from sessiontracking import fileio

#: ARC-D13's key format. ``[A-Z0-9]`` is ASCII by construction; always match with ``fullmatch``.
KEY_PATTERN = re.compile(r"[A-Z][A-Z0-9]{1,5}")
#: A full commit id as git prints it: 40 lowercase hex digits (SHA-1) or 64 (SHA-256 repositories).
HEAD_PATTERN = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
#: ``created`` when written as a quoted string: exactly ``YYYY-MM-DD`` in ASCII digits.
DATE_PATTERN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
STATUSES = ("open", "closed")
#: Every field, in the order ``dump_arc`` writes them.
FIELDS = ("key", "title", "status", "branch", "created", "phase", "last_handoff_head", "ticket")
REQUIRED = ("key", "status", "branch", "created")


class ArcError(Exception):
    """An ``arc.yaml`` this package will not read or write, or a malformed key."""


@dataclass(frozen=True)
class ArcMeta:
    """One arc's metadata. Constructing one validates it, so an ``ArcMeta`` that exists is valid —
    including one made by ``dataclasses.replace`` (as a handoff will do to set ``last_handoff_head``)."""

    key: str
    status: str
    branch: str
    created: date
    title: Optional[str] = None
    phase: Optional[str] = None
    last_handoff_head: Optional[str] = None
    ticket: Optional[str] = None

    def __post_init__(self) -> None:
        """Raise ``ArcError`` at the first failing check, running the checks in THIS order. Every
        message starts with the name of the field it refuses.

        1. Type: ``key``, ``status``, ``branch``, and each of ``title``, ``phase``,
           ``last_handoff_head``, ``ticket`` that is not ``None``, in ``FIELDS`` order, must be a
           ``str`` (``isinstance``). Anything else — ``key: NULL`` loads as ``None`` — is refused
           with a message naming the field, the value's type and its ``repr``, and saying: if it was
           written unquoted in YAML, quote it. This runs BEFORE ``validate_key``, so a retyped key
           gets that advice too.
        2. ``validate_key(self.key)``.
        3. Every ``str`` field must be non-empty after ``.strip()``.
        4. ``status`` must be in ``STATUSES``.
        5. ``created`` must be a ``date`` and NOT a ``datetime`` (``datetime`` is a subclass of
           ``date``, so test ``isinstance(v, datetime)`` first and refuse it: a timestamp is not a
           date).
        6. ``last_handoff_head``, when not ``None``: ``HEAD_PATTERN.fullmatch``.
        """
        for field in FIELDS:
            value = getattr(self, field)
            if field == "created":
                continue
            if value is None:
                if field in REQUIRED:  # `branch:`, `~` and `null` all load as None
                    raise ArcError(
                        f"{field} is required, but YAML read it as null (empty, `~` or an unquoted "
                        f"`null`); give a value, and quote it if it is one of those words"
                    )
                continue
            if not isinstance(value, str):
                raise ArcError(
                    f"{field} {value!r} ({type(value).__name__}): must be a string; if it was "
                    f"written unquoted in YAML, quote it"
                )

        validate_key(self.key)

        for field in FIELDS:
            value = getattr(self, field)
            if field == "created":
                continue
            if value is None:
                continue
            if not value.strip():
                raise ArcError(f"{field} {value!r}: must be non-empty")

        if self.status not in STATUSES:
            raise ArcError(f"status {self.status!r}: must be one of {STATUSES}")

        if isinstance(self.created, datetime) or not isinstance(self.created, date):
            raise ArcError(f"created {self.created!r}: must be a calendar date, written YYYY-MM-DD")

        if self.last_handoff_head and not HEAD_PATTERN.fullmatch(self.last_handoff_head):
            raise ArcError(f"last_handoff_head {self.last_handoff_head!r}: must be a full lowercase commit id")


def validate_key(key: object) -> None:
    """Refuse a key that breaks ARC-D13's format: it must be a ``str`` and
    ``KEY_PATTERN.fullmatch(key)`` must match. Otherwise raise ``ArcError`` whose message starts with
    ``"key "`` and includes ``repr(key)``.

    Lowercase is refused, never upper-cased: the key the user typed is the key every id will carry.
    """
    if not isinstance(key, str):
        raise ArcError(f"key {key!r}: must be a string; quote the value")
    if not KEY_PATTERN.fullmatch(key):
        raise ArcError(
            f"key {key!r}: must be uppercase ASCII letters and digits, 2-6 characters, "
            f"starting with a letter"
        )


def parse_arc(text: str, *, source: str) -> ArcMeta:
    """Read one ``arc.yaml`` from its TEXT — from a file, or from ``git show <ref>:<path>`` (steps 1.8,
    2.1). ``source`` names where the text came from, for messages.

    1. ``data = yaml.safe_load(text)``. Catch ``yaml.YAMLError`` AND ``ValueError`` (an invalid date
       such as ``2026-13-01`` raises ``ValueError`` from inside ``safe_load``) and raise ``ArcError``.
    2. ``data`` must be a ``dict`` (an empty document loads as ``None`` and is refused).
    3. Keys of ``data`` not in ``FIELDS`` -> ``ArcError`` naming every one, sorted.
    4. Fields of ``REQUIRED`` missing from ``data`` -> ``ArcError`` naming every one, sorted.
    5. If ``data["created"]`` is a ``str``: it must ``DATE_PATTERN.fullmatch``, then becomes
       ``date.fromisoformat(...)`` — whose ``ValueError`` (``2026-02-30``) becomes ``ArcError``.
       Any other type is left for ``ArcMeta`` to judge.
    6. ``return ArcMeta(**data)``.

    EVERY ``ArcError`` this function raises — including one ``ArcMeta`` raises — has a message that
    starts with ``f"{source}: "``; re-raise with ``from`` the original.
    """
    try:
        return _parse(text)
    except ArcError as exc:
        raise ArcError(f"{source}: {exc}") from exc


def _parse(text: str) -> ArcMeta:
    """``parse_arc``'s steps 1-6, its refusals not yet prefixed with the source."""
    try:
        data = yaml.safe_load(text)
    except (yaml.YAMLError, ValueError) as exc:
        raise ArcError(f"not readable as YAML: {exc}") from exc

    if not isinstance(data, dict):
        raise ArcError("document is not a mapping")

    # str(): an unquoted `on:` KEY loads as True, and sorted() cannot order a bool against a str.
    unknown_fields = sorted(str(k) for k in data if k not in FIELDS)
    if unknown_fields:
        raise ArcError(f"contains unknown fields: {', '.join(unknown_fields)}")

    missing_fields = sorted(set(REQUIRED) - set(data.keys()))
    if missing_fields:
        raise ArcError(f"missing required fields: {', '.join(missing_fields)}")

    created = data["created"]
    if isinstance(created, str):
        if not DATE_PATTERN.fullmatch(created):
            raise ArcError(f"created {created!r}: must be a calendar date, written YYYY-MM-DD")
        try:
            data["created"] = date.fromisoformat(created)
        except ValueError as exc:
            raise ArcError(f"created {created!r}: not a calendar date ({exc})") from exc

    return ArcMeta(**data)


def dump_arc(meta: ArcMeta) -> str:
    """The ``arc.yaml`` text for ``meta``: a ``dict`` of the fields in ``FIELDS`` order, leaving out any
    whose value is ``None``, passed to ``yaml.safe_dump(d, sort_keys=False, allow_unicode=True,
    default_flow_style=False, width=float("inf"))``. ``created`` is passed as the ``date`` itself.

    The same ``meta`` always yields the same text, one field per line: the file is rewritten at every
    handoff, so drift in order, quoting or line wrapping would show as a change to a value that did
    not change.
    """
    data = {field: getattr(meta, field) for field in FIELDS if getattr(meta, field) is not None}
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False, width=float("inf"))


def load_arc(path: Path) -> ArcMeta:
    """``parse_arc(fileio.read_text(path), source=str(path))``. A missing file (``FileNotFoundError``)
    becomes ``ArcError`` naming the path."""
    try:
        text = fileio.read_text(path)
    except FileNotFoundError as exc:
        raise ArcError(f"{path}: no such file") from exc
    return parse_arc(text, source=str(path))


def write_arc(path: Path, meta: ArcMeta) -> None:
    """``fileio.write_text(path, dump_arc(meta))`` — the one write path (step 0.5). The parent
    directory must already exist."""
    fileio.write_text(path, dump_arc(meta))
