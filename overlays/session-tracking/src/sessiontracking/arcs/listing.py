"""``st-arc list``: every arc on every ref, read-only (session-arcs step 1.8, slice B; ARC-D8, AB-D14).

Read with the key checks' own reader, ``keys.scan_arcs`` — every local branch and remote-tracking
ref as it is (nothing is fetched) and the working tree. One row per arc FOLDER NAME: key, title,
status, bound branch, whether that branch exists LOCALLY, and where the record shown was seen. An
unreadable ``arc.yaml`` is listed with its reason.

**One name, several records** (refs disagree — a bind on one branch, the old record on another):
ONE is shown, and the others are flagged. ``shown_record``'s rule:

1. a record seen on the local branch it names is the arc's own word;
2. among several such, the one whose branch CONTAINS every other one's wins — a later ``bind``,
   which is refused until the branch it moves from is merged;
3. otherwise (none, or no single winner) the record in the working tree, else the first by ref.

A title that is absent shows as the folder name in the table (AB-D14); the JSON keeps ``null``.

**What the listing SAYS of where it read** (T-175) follows ``on_refs`` — ``keys.refs_hold_arcs``' answer, the one
the scan was given: every place it prints (``_seen``: the SEEN column, a ``!`` line, the JSON's ``seen``) and its
closing note are ``keys``' words for that answer. Which record is shown is decided on the places' identity,
before anything is printed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Sequence, Tuple

from sessiontracking.arcs.keys import (
    WORKING_TREE, ArcRecord, ArcScan, UnreadableArc, note_of_what_was_read, printed_places,
)

HEADS = "refs/heads/"
COLUMNS = ("KEY", "NAME", "TITLE", "STATUS", "BRANCH", "LOCAL", "SEEN")


@dataclass(frozen=True)
class ArcRow:
    """One arc as listed: the record shown, the others refs hold, and whether its branch exists."""

    shown: ArcRecord
    others: Tuple[ArcRecord, ...]
    branch_exists: bool


def arc_rows(scan: ArcScan, local_branches: Sequence[str], contains: Callable[[str, str], bool]) -> List[ArcRow]:
    """One row per arc name, by name. ``contains(ancestor_ref, descendant_ref)`` answers rule 2."""
    rows = []
    for name, records in _by_name(scan.arcs).items():
        shown = shown_record(records, contains)
        others = tuple(record for record in records if record is not shown)
        rows.append(ArcRow(shown, others, shown.meta.branch in local_branches))
    return rows


def _by_name(records: Sequence[ArcRecord]) -> Dict[str, List[ArcRecord]]:
    grouped: Dict[str, List[ArcRecord]] = {}
    for record in records:
        grouped.setdefault(record.name, []).append(record)
    return dict(sorted(grouped.items()))


def shown_record(records: Sequence[ArcRecord], contains: Callable[[str, str], bool]) -> ArcRecord:
    """The record an arc is listed by — the module doc's rule."""
    own = [record for record in records if _own_ref(record) in record.where]
    latest = [record for record in own
              if all(other is record or contains(_own_ref(other), _own_ref(record)) for other in own)]
    if len(latest) == 1:
        return latest[0]
    pool = latest or list(records)
    return next((record for record in pool if WORKING_TREE in record.where), pool[0])


def _own_ref(record: ArcRecord) -> str:
    return f"{HEADS}{record.meta.branch}"


# ---- output ---------------------------------------------------------------------------------------

def as_json(rows: Sequence[ArcRow], unreadable: Sequence[UnreadableArc], *, on_refs: bool) -> dict:
    return {
        "status": "ok",
        "arcs": [_row_json(row, on_refs) for row in rows],
        "unreadable": [{"name": item.name, "file": item.file, "seen": _seen(item.where, on_refs),
                        "reason": item.reason} for item in unreadable],
        "note": note_of_what_was_read(on_refs=on_refs),
    }


def _row_json(row: ArcRow, on_refs: bool) -> dict:
    meta = row.shown.meta
    return {
        "name": row.shown.name, "key": meta.key, "title": meta.title, "status": meta.status,
        "branch": meta.branch, "branch_exists": row.branch_exists, "seen": _seen(row.shown.where, on_refs),
        "disagree": [{"key": other.meta.key, "status": other.meta.status, "branch": other.meta.branch,
                      "seen": _seen(other.where, on_refs)} for other in row.others],
    }


def as_table(rows: Sequence[ArcRow], unreadable: Sequence[UnreadableArc], *, on_refs: bool) -> str:
    """The human listing: a table, then a line per disagreement and per unreadable file, then the note."""
    lines = _table(rows, on_refs) if rows else ["no arcs" if not unreadable else "no readable arcs"]
    lines += [_disagreement(row, on_refs) for row in rows if row.others]
    lines += [f"! {item.name}: {item.file} cannot be read ({', '.join(_seen(item.where, on_refs))}): "
              f"{' '.join(item.reason.split())}" for item in unreadable]
    lines.append(f"({note_of_what_was_read(on_refs=on_refs)}.)")
    return "\n".join(lines) + "\n"


def _seen(where: Sequence[str], on_refs: bool) -> List[str]:
    """The places of ``where`` as the listing prints them (``keys.printed_places``)."""
    return list(printed_places(where, on_refs=on_refs))


def _table(rows: Sequence[ArcRow], on_refs: bool) -> List[str]:
    cells = [COLUMNS] + [_cells(row, on_refs) for row in rows]
    widths = [max(len(line[column]) for line in cells) for column in range(len(COLUMNS))]
    return ["  ".join(cell.ljust(width) for cell, width in zip(line, widths)).rstrip() for line in cells]


def _cells(row: ArcRow, on_refs: bool) -> Tuple[str, ...]:
    meta = row.shown.meta
    return (meta.key, row.shown.name, meta.title or row.shown.name, meta.status, meta.branch,
            "yes" if row.branch_exists else "no", ", ".join(_seen(row.shown.where, on_refs)))


def _disagreement(row: ArcRow, on_refs: bool) -> str:
    others = "; ".join(f"branch {other.meta.branch} ({other.meta.status}, key {other.meta.key}) on "
                       f"{', '.join(_seen(other.where, on_refs))}" for other in row.others)
    return f"! {row.shown.name}: refs disagree — shown from {', '.join(_seen(row.shown.where, on_refs))}; also {others}"
