"""What a harness reads — THE one answer the rules placements, ``recorded``, the check and the warnings start from
(the mends after review 4.1-2 C: H1–H5, H11 (d)).

**R2 — after an install no harness it was about reads an OLD block, and an answer that says ``same`` is true of what
the harness READS, not only of one file.**

- ``files_read`` — pure: entry files and a reader in, facts out, never a refusal. Each file the harness reads, in
  reading order, once by identity: who imports it (``via``), the version of the block it holds, and its ``problem``
  (``UnreadableFile`` / ``rules.RulesRefusal``, as a value). Claude Code follows imports four hops deep; Codex none
  (H4: what ``AGENTS.md`` imports records nothing). ``harness_reads`` asks it of the table's entry files for a
  profile (``harnesses``).
- **ONE failure rule** (H11 (d), H5): a file there that cannot be read, is not UTF-8, or whose markers are broken is
  refused when the install would write it or reads its imports — an entry file (``refuse_what_cannot_be_read``),
  or a placement (``steps``); a file only imported holds no block, and stops nothing. ``bytes_or_none`` is THE
  reader: a folder is no file to read (a placement there is refused by ``steps``); a link loop on the way is a
  ``LinkLoop`` naming it (N10).
- ``rules_plan`` (H2, H3) — a harness's rules placements are EVERY file it reads that holds the block, so none stays
  old; none holds it → the first rules file that is there; else a new one at the first, which (H3, Q1 ruled by
  the user) starts with ``@AGENTS.md`` where ``AGENTS.md`` is there or is made by this run and none of the files
  that silence it is — that import followed at once, every file in the ground it reads that holds the block a
  placement of this run, and the block below the import only when none holds it (N1). Asked of the world AS
  PLANNED (what this run writes, over the disk), Codex first: Claude Code's choice depends on what Codex gets.
- **The ground** (``in_ground``): in-repo, a file whose FOLDER lies in the repository; zero-footprint, in the home
  folder or a harness's configured folder and not in the repository. Only files in the ground count (H1): a
  harness's own rules files are always its own; an IMPORTED file outside the ground holds nothing for the placements
  or for ``recorded``, is never written, and is named in ``warnings`` when it holds a block.
- **What is said is true of the world it is said of:** an install and a dry run speak of the world as planned; a
  check (``as_found``) of the disk.
- ``read_through`` — the files between a harness's rules file and a placement (``CLAUDE.md`` = ``@AGENTS.md``):
  another clone reads the rules only once they are committed too, so ``next`` names them.
"""

from __future__ import annotations

import errno
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from sessiontracking.install.harnesses import (
    HARNESSES, Harness, files_that_silence_the_import, home_rules_file, import_line, repository_rules_files,
)
from sessiontracking.install.placements import IN_REPO, RULES, RULES_ASSET, ZERO_FOOTPRINT, Folders, Placement
from sessiontracking.install.rules import VERSION, RulesRefusal, block_version, imports_of, text_of, the_block, with_block
from sessiontracking.roots import folder_identity, relative_parts

Reader = Callable[[Path], Optional[bytes]]
Identity = Callable[[Path], object]


class UnreadableFile(Exception):
    """A file is there and cannot be read; the message names it."""


class LinkLoop(UnreadableFile):
    """A symbolic link loop lies on the way to a file the install reads or places; the message names the loop (N10).
    Read as a file that cannot be read where one only imported is asked; answered ``folder_error`` where it stops."""


def link_loop(path: Path) -> LinkLoop:
    """The refusal for a loop met on the way to ``path``, naming the first part of it, from the top down, that the
    loop makes unreachable."""
    loop = next((part for part in (*reversed(path.parents), path) if _loops(part)), path)
    return LinkLoop(f"{loop}: a symbolic link loop lies on the way to {path}, and the install writes through none. "
                    f"Mend the link and run again.")


def _loops(path: Path) -> bool:
    try:
        os.stat(path)
    except OSError as exc:
        return exc.errno == errno.ELOOP
    return False


@dataclass(frozen=True)
class Read:
    """One file a harness reads, as found."""
    path: Path
    #: The file that imports it; ``None`` for one of the harness's own rules files.
    via: Optional[Path]
    hop: int
    text: Optional[str] = None
    #: The version of the block it holds; ``None`` when it holds none (or one that cannot be trusted).
    version: Optional[int] = None
    #: Why its text or its block cannot be used: an ``UnreadableFile`` or a ``RulesRefusal``.
    problem: Optional[Exception] = None


@dataclass(frozen=True)
class RulesPlan:
    placements: Tuple[Placement, ...]
    #: The files in the ground between a harness's rules file and a placement.
    read_through: Tuple[Path, ...]
    warnings: Tuple[str, ...]


# ---- the reader and the facts -------------------------------------------------------------------------------------

def bytes_or_none(path: Path) -> Optional[bytes]:
    """THE reader of a file the install reads: its bytes; ``None`` when there is no file (nothing, or a folder);
    ``UnreadableFile`` when it is there and cannot be read."""
    try:
        return path.read_bytes()
    except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise link_loop(path) from exc
        raise UnreadableFile(f"{path} cannot be read ({exc.strerror or exc}): the install reads each file it places "
                             f"before it writes one, and wrote nothing. Make it readable and run again.") from exc


def files_read(entries: Sequence[Path], import_hops: int, home: Path, read: Reader,
               identity: Identity = folder_identity) -> Tuple[Read, ...]:
    """Which files a harness reads (module doc): each entry that is there, then what it imports, depth first in
    reading order, ``import_hops`` hops deep, each file once by identity."""
    found, seen = [], set()
    pending = [(path, None, 0) for path in reversed(entries)]
    while pending:
        path, via, hop = pending.pop()
        key = _key(path, identity)
        fact = None if key in seen else _fact(path, via, hop, read)
        seen.add(key)
        if fact is not None:
            found.append(fact)
            pending.extend(reversed(_imports_to_follow(fact, import_hops, home)))
    return tuple(found)


def _key(path: Path, identity: Identity) -> object:
    """``identity(path)``; a link loop has none — then the path's spelling."""
    try:
        return identity(path)
    except RuntimeError:
        return ("a link loop", path.as_posix())


def _fact(path: Path, via: Optional[Path], hop: int, read: Reader) -> Optional[Read]:
    """The file as found: ``None`` when it is not there; else its text, its block's version, or its problem."""
    try:
        data = read(path)
        if data is None:
            return None
        text = text_of(data, path)
    except (UnreadableFile, RulesRefusal) as exc:
        return Read(path, via, hop, problem=exc)
    try:
        return Read(path, via, hop, text, block_version(text, path))
    except RulesRefusal as exc:
        return Read(path, via, hop, text, problem=exc)


def _imports_to_follow(fact: Read, import_hops: int, home: Path) -> Tuple[Tuple[Path, Path, int], ...]:
    if fact.text is None or fact.hop >= import_hops:
        return ()
    return tuple((imported, fact.path, fact.hop + 1) for imported in imports_of(fact.text, fact.path.parent, home))


def rules_entries(harness: Harness, profile: str, folders: Folders) -> Tuple[Path, ...]:
    """The harness's own rules files under ``profile``: the repository's in-repo, its home one else."""
    if profile == IN_REPO:
        return repository_rules_files(harness, folders.project)
    return (home_rules_file(harness, folders.home, folders.configured),)


def harness_reads(harness: Harness, profile: str, folders: Folders, read: Reader = bytes_or_none,
                  identity: Identity = folder_identity) -> Tuple[Read, ...]:
    """H1: which files ``harness`` reads under ``profile`` — ``files_read`` over the table's entry files."""
    return files_read(rules_entries(harness, profile, folders), harness.import_hops, folders.home, read, identity)


def refuse_what_cannot_be_read(reads: Sequence[Read]) -> None:
    """The ONE failure rule for a harness's own rules file: its problem is the refusal (module doc)."""
    problem = next((fact.problem for fact in reads if fact.via is None and fact.problem is not None), None)
    if problem is not None:
        raise problem


def records_the_block(harness: Harness, profile: str, folders: Folders, read: Reader = bytes_or_none) -> bool:
    """Whether ``harness`` is recorded: a file it reads holds our block (``choose``)."""
    reads = harness_reads(harness, profile, folders, read)
    refuse_what_cannot_be_read(reads)
    return bool(_held_in_ground(reads, profile, folders))


def reads_in_the_repository(harness: Harness, folders: Folders, read: Reader = bytes_or_none) -> Tuple[Read, ...]:
    """What ``harness`` reads in the repository, whatever the profile: its own rules files and their imports — and,
    where none of the files that silence it is there, the shared file it then reads on its own, with what that
    imports (Claude Code's ``AGENTS.md``, AB-D35; N2, check 4.1-4 V2)."""
    own = harness_reads(harness, IN_REPO, folders, read)
    shared = _shared_file_to_keep(harness, IN_REPO, folders, read)
    return own if shared is None else own + files_read((shared,), harness.import_hops, folders.home, read)


def home_files_holding_the_block(folders: Folders, read: Reader = bytes_or_none) -> Tuple[Path, ...]:
    """The files at home — each harness's home rules file, or a file it imports there — that hold our block, in the
    table's order (N7). A file that cannot be read or used holds none: this asks, it never refuses."""
    return tuple(fact.path for harness in HARNESSES
                 for fact in _held_in_ground(harness_reads(harness, ZERO_FOOTPRINT, folders, read), ZERO_FOOTPRINT,
                                             folders))


def _held_in_ground(reads: Sequence[Read], profile: str, folders: Folders) -> List[Read]:
    """The files read that hold a block and count (H1): the harness's own, or an import in the ground."""
    return [fact for fact in reads
            if fact.version is not None and (fact.via is None or in_ground(fact.path, profile, folders))]


# ---- the ground ---------------------------------------------------------------------------------------------------

def in_ground(path: Path, profile: str, folders: Folders) -> bool:
    """Whether ``path`` lies in the profile's ground (module doc), by the identity of its folder."""
    folder = path.parent
    if profile == IN_REPO:
        return _lies_in(folder, folders.project)
    in_the_project = folders.project is not None and _lies_in(folder, folders.project)
    return not in_the_project and any(_lies_in(folder, base) for base in (folders.home, *folders.configured.values()))


def _lies_in(folder: Path, base: Optional[Path]) -> bool:
    try:
        return base is not None and relative_parts(folder, base) is not None
    except RuntimeError:
        return False


def ground_name(profile: str) -> str:
    return "repository" if profile == IN_REPO else "home folder"


# ---- the rules placements (H2, H3) ----------------------------------------------------------------------------------

def rules_plan(harnesses: Sequence[Harness], profile: str, folders: Folders, rules: str, read: Reader = bytes_or_none,
               identity: Identity = folder_identity, *, as_found: bool = False) -> RulesPlan:
    """Each harness's rules placements, the files read through, and what is said — of the world as planned, or
    ``as_found`` (a check: module doc)."""
    planned: Dict[object, bytes] = {}
    chosen: Dict[str, Tuple[Placement, ...]] = {}
    for harness in sorted(harnesses, key=lambda each: each.import_hops):
        before = _as_planned(read, planned, identity)
        chosen[harness.name] = _targets(harness, profile, folders, before, identity)
        planned = {**planned, **_planned_bytes(chosen[harness.name], rules, before, identity)}
    after = read if as_found else _as_planned(read, planned, identity)
    placed = _merged([placement for harness in HARNESSES for placement in chosen.get(harness.name, ())], folders,
                     identity)
    return RulesPlan(placed, _read_through(harnesses, profile, folders, after, placed, identity),
                     _what_is_read_twice(harnesses, profile, folders, after, placed, identity)
                     + _what_lies_outside(harnesses, profile, folders, after, identity))


def _as_planned(read: Reader, planned: Mapping[object, bytes], identity: Identity) -> Reader:
    """A reader of the world as planned: what this run writes, over the disk."""
    return lambda path: planned[_key(path, identity)] if _key(path, identity) in planned else read(path)


def _targets(harness: Harness, profile: str, folders: Folders, read: Reader, identity: Identity) \
        -> Tuple[Placement, ...]:
    """H2: every file in the ground it reads that holds the block; none → the first of its own that is there; else a
    new one (``_a_new_rules_file``)."""
    reads = harness_reads(harness, profile, folders, read, identity)
    refuse_what_cannot_be_read(reads)
    holders = _held_in_ground(reads, profile, folders)
    if holders:
        return tuple(_rules_placement(harness, fact.path) for fact in holders)
    own = next((fact for fact in reads if fact.via is None), None)
    if own is not None:
        return (_rules_placement(harness, own.path),)
    return _a_new_rules_file(harness, profile, folders, read, identity)


def _rules_placement(harness: Harness, path: Path) -> Placement:
    return Placement(RULES, RULES_ASSET, path, (harness.name,))


def _a_new_rules_file(harness: Harness, profile: str, folders: Folders, read: Reader,
                      identity: Identity) -> Tuple[Placement, ...]:
    """H3: the new rules file, at the first of the harness's own — starting with the import of the shared file where
    one is to be kept read. That import is followed at once (N1, check 4.1-4 V1): every file in the ground it then
    reads that holds the block is a placement of this run, and the new file gets the block only when none does."""
    new = _rules_placement(harness, rules_entries(harness, profile, folders)[0])
    shared = _shared_file_to_keep(harness, profile, folders, read)
    if shared is None:
        return (new,)
    holders = _held_in_ground(_read_through_the_import(harness, shared, folders, read, identity), profile, folders)
    seeded = replace(new, start=import_line(harness.imports_when_made), gets_block=not holders)
    return (seeded, *(_rules_placement(harness, fact.path) for fact in holders))


def _read_through_the_import(harness: Harness, shared: Path, folders: Folders, read: Reader,
                             identity: Identity) -> Tuple[Read, ...]:
    """What the new file's import makes the harness read: the shared file and what it imports, one hop less deep
    than from the new file, which imports it."""
    return files_read((shared,), harness.import_hops - 1, folders.home, read, identity)


def _shared_file_to_keep(harness: Harness, profile: str, folders: Folders, read: Reader) -> Optional[Path]:
    """The repository's ``imports_when_made`` when it is there (or planned) and none of the files that silence it
    is; else ``None``."""
    if profile != IN_REPO or harness.imports_when_made is None:
        return None
    shared = folders.project / harness.imports_when_made
    silenced = any(_is_there(path, read) for path in files_that_silence_the_import(harness, folders.project))
    return shared if _is_there(shared, read) and not silenced else None


def _is_there(path: Path, read: Reader) -> bool:
    try:
        return read(path) is not None
    except UnreadableFile:
        return True


def _planned_bytes(chosen: Sequence[Placement], rules: str, read: Reader, identity: Identity) -> Dict[object, bytes]:
    """What each placement will hold after this run."""
    return {_key(placement.path, identity): _text_after(placement, rules, read).encode("utf-8") for placement in chosen}


def _text_after(placement: Placement, rules: str, read: Reader) -> str:
    data = read(placement.path)
    text = placement.start if data is None else text_of(data, placement.path)
    return with_block(text, the_block(rules), placement.path) if placement.gets_block else text


def _merged(every: Sequence[Placement], folders: Folders, identity: Identity) -> Tuple[Placement, ...]:
    """One placement per file, spelled from the ground, naming every harness it serves in the table's order."""
    merged: Dict[object, Placement] = {}
    for placement in every:
        key, first = _key(placement.path, identity), merged.get(_key(placement.path, identity))
        merged[key] = replace(placement, path=spelled(placement.path, folders)) if first is None else replace(
            first, harnesses=_in_table_order(first.harnesses + placement.harnesses))
    return tuple(merged.values())


def _in_table_order(names: Sequence[str]) -> Tuple[str, ...]:
    return tuple(harness.name for harness in HARNESSES if harness.name in names)


def spelled(path: Path, folders: Folders) -> Path:
    """``path`` without a ``..`` part: its folder as found below the repository or a home folder (by identity — a
    lexical normalisation is wrong across a link), its name kept; else its folder resolved."""
    if ".." not in path.parts:
        return path
    for base in (folders.project, folders.home, *folders.configured.values()):
        parts = None if base is None else relative_parts(path.parent, base)
        if parts is not None:
            return base.joinpath(*parts, path.name)
    return path.parent.resolve() / path.name


# ---- what is read through, and what is said -------------------------------------------------------------------------

def _read_through(harnesses: Sequence[Harness], profile: str, folders: Folders, read: Reader,
                  placed: Sequence[Placement], identity: Identity) -> Tuple[Path, ...]:
    """The files in the ground on the way from a harness's rules file to one of the placements."""
    keys = {_key(placement.path, identity) for placement in placed}
    above = [path for harness in harnesses for path in _files_above(harness_reads(harness, profile, folders, read,
                                                                                   identity), keys, identity)]
    kept = {_key(path, identity): spelled(path, folders) for path in above
            if _key(path, identity) not in keys and in_ground(path, profile, folders)}
    return tuple(kept.values())


def _files_above(reads: Sequence[Read], keys, identity: Identity) -> List[Path]:
    """Every file that imports, at any hop, one of ``reads`` whose key is in ``keys``."""
    by_key = {_key(fact.path, identity): fact for fact in reads}
    return [path for fact in reads if _key(fact.path, identity) in keys
            for path in _importers_of(fact, by_key, identity)]


def _importers_of(fact: Read, by_key: Mapping[object, Read], identity: Identity) -> List[Path]:
    """The files that import ``fact``, one above the other, up to the harness's own rules file."""
    above, current = [], fact
    while current.via is not None and _key(current.via, identity) in by_key:
        current = by_key[_key(current.via, identity)]
        above.append(current.path)
    return above


def _what_is_read_twice(harnesses: Sequence[Harness], profile: str, folders: Folders, read: Reader,
                        placed: Sequence[Placement], identity: Identity) -> Tuple[str, ...]:
    """H2: a harness that reads the block in more than one file — of this run, or reading a placement of it."""
    keys = {_key(placement.path, identity) for placement in placed}
    said = []
    for harness in HARNESSES:
        holders = [fact for fact in harness_reads(harness, profile, folders, read, identity) if fact.version is not None]
        touched = harness in harnesses or any(_key(fact.path, identity) in keys for fact in holders)
        if touched and len(holders) > 1:
            said.append(_read_twice(harness, holders, folders))
    return tuple(said)


def _read_twice(harness: Harness, holders: Sequence[Read], folders: Folders) -> str:
    named = ", ".join(f"{spelled(fact.path, folders)} (v{fact.version})" for fact in holders)
    return (f"{harness.name} reads the session rules {len(holders)} times, in {named}. Keep the block in one of them "
            f"and remove the others by hand.")


def _what_lies_outside(harnesses: Sequence[Harness], profile: str, folders: Folders, read: Reader,
                       identity: Identity) -> Tuple[str, ...]:
    """An imported file outside the ground that holds a block: read, never written."""
    return tuple(_outside(harness, fact, profile, folders) for harness in harnesses
                 for fact in harness_reads(harness, profile, folders, read, identity)
                 if fact.version is not None and fact.via is not None and not in_ground(fact.path, profile, folders))


def _outside(harness: Harness, fact: Read, profile: str, folders: Folders) -> str:
    return (f"{spelled(fact.path, folders)} lies outside the {ground_name(profile)} and holds a session-tracking rules "
            f"block, v{fact.version} (this package writes v{VERSION}); {harness.name} reads it through {fact.via}. The "
            f"install writes nothing outside the {ground_name(profile)}: mend that file by hand where it lives.")
