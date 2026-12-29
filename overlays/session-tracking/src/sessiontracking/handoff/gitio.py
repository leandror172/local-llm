# gitio.py
#
# Tiny git adapter for the handoff orchestrator. Injected so the orchestration
# logic can be unit-tested with a fake, while production uses real git. All
# methods run with cwd = repo_root.
#
# The store seam (session-arcs step 0.6; ARC-D2, ARC-D16): callers hand in ABSOLUTE
# paths, and this adapter alone turns each into a pathspec relative to its own root.
# Where git runs is therefore independent of where the register's paths resolve and
# of the project: the v1 layout, a tracking root inside the project, and Phase 3's
# external store (this class pointed at the tracking folder) all use this one class.
#
# What git is handed (T-194; measured, AB-D31): a path is PLACED by identity
# (roots.relative_parts), but git matches a pathspec by its LETTERS and names an UNTRACKED file
# by the letters the disk lists — no one spelling serves every call. So on a disk that ignores
# letter case a PATHSPEC call hands git each path under letter-case magic (`pathspec_for`,
# `_pathspec_call`; no listing of the index — but a part holding a letter outside ASCII, which the magic
# does not fold, spelled first as the disk lists it), and a read on a REF's tree — which takes no such
# magic — asks under the spelling given AND the one git's INDEX holds, in one process
# (`spellings_on_a_ref`; ONE `git ls-files` per adapter, when the first ref read needs it — and one more
# after a switch, `forget_the_index`). On a disk that tells letter case apart: the path as given, and no
# process more.

import glob
import os
import subprocess
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sessiontracking.gitenv import git_environment
from sessiontracking.roots import folder_identity, relative_parts


#: What ``git cat-file --batch`` gives for an object it found: (object id, type, content bytes).
_Object = Tuple[str, str, bytes]


class StoreError(Exception):
    """A path handed to the adapter is relative, or lies outside the adapter's repository."""


class SubprocessGit:
    """Real-git implementation of the adapter the orchestrator depends on."""

    def __init__(self, repo_root):
        self.repo_root = str(repo_root)
        #: Whether this repository's disk ignores letter case (``_disk_ignores_letter_case``) and what git's index
        #: holds there (``_as_git_holds``) — each asked ONCE, when the first path needs it; ``None`` until then.
        self._ignores_letter_case: Optional[bool] = None
        self._held: Optional[Dict[str, List[str]]] = None

    def _run(self, args: List[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args],
            cwd=self.repo_root,
            capture_output=True,
            encoding="utf-8",  # git's output is UTF-8; never the platform default (ARC-D17)
            check=True, env=git_environment(),
        )

    def _parts_below(self, paths: Iterable) -> List[Tuple[str, ...]]:
        """Each ABSOLUTE path's parts below this repository's root, in the path's OWN spelling.

        The path is placed by IDENTITY (``roots.relative_parts``; T-190), so a path reached through a
        symlink (``~/workspaces`` -> ``/mnt/i/workspaces`` on the dev machine) or spelled in another letter
        case on a case-insensitive filesystem is still found to lie in this repository. How git is handed
        those parts is decided apart: ``_pathspec_call`` for a pathspec, ``spellings_on_a_ref`` for a read on
        a ref's tree (T-194). A relative path is refused, never guessed at: read against the wrong root, git
        reports a missing file as clean, and the precondition passes vacuously.
        """
        root = Path(self.repo_root).resolve()
        found = []
        for path in map(Path, paths):
            if not path.is_absolute():
                raise StoreError(f"{path} is a relative path; the store at {root} takes absolute paths only")
            parts = relative_parts(path, root)
            if parts is None:
                raise StoreError(f"{path} is outside the store at {root}")
            found.append(parts)
        return found

    def _pathspec_call(self, command: Sequence[str], paths: Iterable, *, literal: bool = False) -> List[str]:
        """THE arguments of a git call limited to the ABSOLUTE ``paths``: ``command`` (the subcommand and its
        options), ``--``, then each path as ``pathspec_for`` hands it (T-194, AB-D31). On a disk that ignores
        letter case ``--no-literal-pathspecs`` comes BEFORE the subcommand — an inherited
        ``GIT_LITERAL_PATHSPECS=1`` (``gitenv`` passes it through) would make the magic silent with exit 0 —
        and replaces a ``literal`` call's ``--literal-pathspecs``. On a disk that tells letter case apart: the
        arguments the engine passed before T-194, ``--literal-pathspecs`` where ``literal`` asks for it. On such a
        disk a part holding a letter outside ASCII is first spelled as the disk lists it
        (``outside_ascii_as_the_disk_lists``; AB-D31 (5)): the magic folds ASCII letters only."""
        parts = self._parts_below(paths)
        blind = self._disk_ignores_letter_case()
        flags = ["--no-literal-pathspecs"] if blind else ["--literal-pathspecs"] if literal else []
        spelled = [outside_ascii_as_the_disk_lists(Path(self.repo_root), each) for each in parts] if blind else parts
        return [*flags, *command, "--", *(pathspec_for(each, any_letter_case=blind) for each in spelled)]

    def _disk_ignores_letter_case(self) -> bool:
        """Whether this repository's disk ignores letter case (``ignores_letter_case``) — asked once per adapter."""
        if self._ignores_letter_case is None:
            self._ignores_letter_case = ignores_letter_case(Path(self.repo_root).resolve())
        return self._ignores_letter_case

    def spellings_on_a_ref(self, path) -> Tuple[str, ...]:
        """THE spellings a read on a REF's tree asks for the ABSOLUTE ``path`` (T-194, AB-D31), from this
        repository's root: the path as GIVEN and, on a disk that ignores letter case, as git's INDEX holds it
        (``_as_git_holds``) — the two deduplicated, so a path given as git holds it is asked once, as before.
        ``<ref>:<path>`` and ``ls-tree`` take no letter-case magic (``ls-tree`` refuses it, rc 128), and a ref
        may hold the folder in the caller's spelling while this checkout's index holds another: asked under
        both, in ONE process, each is found. A ref that holds a THIRD spelling is not found there.

        A path that is NOT ON DISK is asked under the given spelling alone: the index's case-variant is taken only
        when it is the same directory entry as the path (``_spelling_in_the_index``), and an absent path has none.
        The world that shows it (the second review's D2, measured 2026-12-14): a checkout that leaves the arcs
        folder out — a sparse checkout without `.claude/`, or the folder moved away — whose index and refs hold
        `.claude/Arcs/…` while the register says `arcs`: no ref's arc is found, as on the engine before T-194.
        Left as it is; whether to ask the index's spelling there too is the user's to rule."""
        (parts,) = self._parts_below([path])
        given, held = (PurePosixPath(*spelled).as_posix() for spelled in (parts, self._as_git_holds(parts)))
        return tuple(dict.fromkeys((given, held)))

    def _as_git_holds(self, parts: Tuple[str, ...]) -> Tuple[str, ...]:
        """``parts`` — a path below this repository's root — as git's INDEX holds them (``spelling_git_holds``).
        On a disk that tells letter case apart, and for the root itself: as given, and nothing is asked. Else git
        is asked once per adapter — ``_index_names`` — when the first path needs it; only ``forget_the_index``
        makes it ask again. Never what a PATHSPEC is handed (``_pathspec_call``): for a new file below a folder
        the index spells otherwise than the disk, that spelling reaches nothing once a second pathspec is in the
        call (AB-D31)."""
        if not parts or not self._disk_ignores_letter_case():
            return parts
        if self._held is None:
            self._held = spellings_by_lowercase(self._index_names())
        return spelling_git_holds(parts, Path(self.repo_root).resolve(), self._held)

    def _index_names(self) -> List[str]:
        """Every path git's index holds — ONE ``git ls-files`` over the whole index, with no pathspec (so
        ``GIT_LITERAL_PATHSPECS`` cannot empty it). Asked only where ``<root>/.git`` exists
        (``ignores_letter_case``), so this adapter's root IS the top of the work tree and the names are relative
        to it. A name that is not UTF-8 is decoded as ``_tracked_names_like`` decodes it."""
        listing = subprocess.run(["git", "ls-files", "-z"], cwd=self.repo_root, capture_output=True,
                                 encoding="utf-8", errors="surrogateescape", check=True, env=git_environment())
        return [name for name in listing.stdout.split("\0") if name]

    def forget_the_index(self) -> None:
        """Forget what git's index held, so the next ref read asks again — for the step that moves the checkout
        to another commit (``ArcGit.switch``), whose index may hold a folder under another spelling."""
        self._held = None

    def name_git_holds(self, path) -> str:
        """The ABSOLUTE ``path`` as git's INDEX names it from this repository's root (``_as_git_holds``) — what a
        caller compares with names git PRINTED (``harvest.written_by_a_handoff``); ``.`` for the root itself."""
        (parts,) = self._parts_below([path])
        return PurePosixPath(*self._as_git_holds(parts)).as_posix()

    def uncommitted_lines(self, paths: Iterable) -> List[str]:
        """``git status --porcelain``'s lines for the given ABSOLUTE paths — ONE process, git handed them as every
        pathspec call hands them (``_pathspec_call``; AB-D29, AB-D31): one line per change git holds uncommitted at
        or below one of them, untracked files included. Empty when none has any. A caller names the paths from these
        lines (``paths_listed``)."""
        result = self._run(self._pathspec_call(["status", "--porcelain"], paths))
        return [line for line in result.stdout.split("\n") if line]

    def is_clean(self, paths: Iterable) -> bool:
        """True if none of the given absolute paths have uncommitted changes."""
        return not self.uncommitted_lines(paths)

    def add(self, paths: Iterable) -> None:
        self._run(self._pathspec_call(["add"], paths))

    def commit(self, message: str) -> None:
        self._run(["commit", "-m", message])

    def restore_head(self, paths: Iterable) -> None:
        """Reset the given absolute paths to HEAD, index AND work tree (the rollback primitive).

        ``--no-overlay`` also removes a file HEAD lacks — a staged new archive file. Restoring
        from HEAD, not the index, is AB-D12: the handoff stages its own edits before it commits,
        so a plain ``checkout --`` "restored" the new content after a failed commit. Every path
        must be known to git (in HEAD or the index), or git aborts the whole restore.
        """
        self._run(self._pathspec_call(["checkout", "--no-overlay", "HEAD"], paths))

    def current_branch(self) -> Optional[str]:
        """The branch this checkout is on, or ``None`` on a detached HEAD (session-arcs step 1.5).

        The SYMBOLIC ref, not ``rev-parse --abbrev-ref HEAD`` — that answers the string "HEAD" when
        detached, which a caller must then tell apart from a name. A branch with no commit yet is
        still a branch. Each linked worktree answers for itself. Ask the adapter rooted at the
        PROJECT: an arc binds a project branch, whatever repository the tracking files live in.
        """
        result = subprocess.run(
            ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
            cwd=self.repo_root, capture_output=True, encoding="utf-8", env=git_environment(),
        )
        if result.returncode == 1:  # --quiet: "HEAD is not a symbolic ref" — detached
            return None
        result.check_returncode()
        return result.stdout.strip()

    def head(self) -> Optional[str]:
        """The commit HEAD names, as a full id; ``None`` on a branch with no commit yet."""
        result = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", "HEAD^{commit}"],
            cwd=self.repo_root, capture_output=True, encoding="utf-8", env=git_environment(),
        )
        return result.stdout.strip() if result.returncode == 0 else None

    def subject_of_run(self, trailer: str, handle: str) -> Optional[str]:
        """The subject of the commit reachable from HEAD whose ``trailer`` is exactly ``handle``;
        ``None`` when there is none (session-arcs step 1.6: a handoff commit carries its run's
        handle, so a promote re-run after a crash finds its own commit).

        ``--grep`` only PRE-FILTERS: it also matches a body line that merely quotes the trailer
        (AB-D8's shape). The answer comes from git's trailer parser.
        """
        result = subprocess.run(
            ["git", "log", "--fixed-strings", f"--grep={trailer}: {handle}",
             f"--format=%s%x1f%(trailers:key={trailer},valueonly,separator=%x1e)%x1d"],
            cwd=self.repo_root, capture_output=True, encoding="utf-8", env=git_environment(),
        )
        if result.returncode != 0:  # no commit yet: nothing to find
            return None
        for record in result.stdout.split("\x1d"):
            subject, _, values = record.strip("\n").partition("\x1f")
            if handle in (value.strip() for value in values.split("\x1e")):
                return subject
        return None

    def tracked(self, paths: Iterable) -> Set[Path]:
        """Those of the ABSOLUTE file ``paths`` that git tracks — in its index: committed or staged; a file
        ``.gitignore`` names is not, unless it was added, nor is one outside this repository that the index does
        not name. ONE ``git ls-files`` (session-arcs step 3.3). A path is tracked when git lists it as it is spelled,
        or lists a name that IS that very file (``_listed_otherwise``): on a case-insensitive disk git may spell the
        name, or a folder above it, in another letter case."""
        files = {Path(path) for path in paths}
        self._parts_below(file for file in files if not file.is_absolute())  # refuses a relative one, in its words
        listed = [Path(self.repo_root) / name for name in self._tracked_names_like({file.name for file in files})]
        as_spelled = files.intersection(listed)
        return as_spelled | _listed_otherwise(files - as_spelled, listed)

    def _tracked_names_like(self, names: Iterable[str]) -> List[str]:
        """Every path git tracks, anywhere in the repository and relative to this adapter's root, whose file name is
        one of ``names`` without regard to letter case. Asked from the repository's top (``top``), because git
        matches the folder it runs in by case even under ``icase``."""
        specs = [f":(top,icase,glob)**/{_as_no_pattern(name)}" for name in names]
        listing = subprocess.run(
            ["git", "--no-literal-pathspecs", "ls-files", "-z", "--", *specs], cwd=self.repo_root,
            capture_output=True, encoding="utf-8",
            errors="surrogateescape",  # a name that is not UTF-8, as `pathlib` spells it
            check=True, env=git_environment())
        return [name for name in listing.stdout.split("\0") if name]

    def status_short(self) -> str:
        return self._run(["status", "--porcelain"]).stdout

    def log_messages(self, n: int = 5) -> List[str]:
        """Return the subject lines of the last n commits."""
        result = self._run(["log", f"--format=%s", f"-{n}"])
        return result.stdout.strip().splitlines()

    # ---- reading arcs on every ref (session-arcs step 1.8; ARC-D13): read-only, never fetches -----

    def branch_refs(self) -> List[str]:
        """Every local branch and remote-tracking ref, by full name, as this repository has them —
        nothing is fetched. A symbolic ref (``refs/remotes/origin/HEAD``) is skipped: it names another
        ref, so it is no place of its own."""
        listing = self._run(["for-each-ref", "--format=%(refname)%00%(symref)", "refs/heads", "refs/remotes"])
        refs = (line.partition("\0") for line in listing.stdout.split("\n") if line)
        return [name for name, _, target in refs if not target]

    def subfolders(self, refs: Sequence[str], folder) -> List[Tuple[str, str]]:
        """``(ref, path)`` for every folder directly inside the ABSOLUTE path ``folder`` on each of
        ``refs``, the path from the top of the repository, in ``refs``' order then the tree's; a ref
        with no such folder gives none. ONE ``git cat-file --batch`` for them all, each tree parsed
        once however many refs share it. The folder is asked under each of ``spellings_on_a_ref``, and a
        path found is below the spelling THAT ref holds; a ref holding both gives the folders of both."""
        names: dict = {}
        found: List[Tuple[str, str]] = []
        for ref, tries in zip(refs, self._on_refs([(ref, folder) for ref in refs])):
            for spelled, answer in tries:
                if answer is None or answer[1] != "tree":
                    continue
                oid, _, content = answer
                if oid not in names:
                    names[oid] = tree_folders(content, len(oid) // 2)
                found.extend((ref, f"{spelled}/{name}") for name in names[oid])
        return found

    def files_in(self, folders: Sequence[Tuple[str, object]]) -> List[List[str]]:
        """For each ``(ref, ABSOLUTE folder)``, the names of the files directly inside that folder on
        that ref — none when the ref has no such folder. ONE ``git cat-file --batch`` for them all. The
        folder is asked under each of ``spellings_on_a_ref``; a ref holding both gives the names of both,
        each once."""
        return [list(dict.fromkeys(name for _, answer in tries if answer is not None and answer[1] == "tree"
                                   for name in tree_files(answer[2], len(answer[0]) // 2)))
                for tries in self._on_refs(folders)]

    def objects_on_refs(self, wanted: Sequence[Tuple[str, object]]) -> List[Optional[Tuple[str, _Object]]]:
        """For each ``(ref, ABSOLUTE path)`` of ``wanted``: ``(<ref>:<path> as found, (object id, type, content))``
        — the path in the first of ``spellings_on_a_ref`` that ref holds — or ``None`` when it holds none. ONE
        ``git cat-file --batch`` for them all."""
        return [next(((f"{ref}:{spelled}", answer) for spelled, answer in tries if answer is not None), None)
                for (ref, _), tries in zip(wanted, self._on_refs(wanted))]

    def _on_refs(self, wanted: Sequence[Tuple[str, object]]) -> List[List[Tuple[str, Optional[_Object]]]]:
        """For each ``(ref, ABSOLUTE path)`` of ``wanted``: ``(spelling, what read_objects answered)`` for each of
        the path's ``spellings_on_a_ref`` — every request of them all in ONE ``git cat-file --batch``."""
        asked = [(ref, self.spellings_on_a_ref(path)) for ref, path in wanted]
        answers = iter(self.read_objects([f"{ref}:{spelled}" for ref, spellings in asked for spelled in spellings]))
        return [[(spelled, next(answers)) for spelled in spellings] for _, spellings in asked]

    def read_objects(self, specs: Sequence[str]) -> List[Optional[Tuple[str, str, bytes]]]:
        """Each ``<rev>:<path>`` of ``specs`` through ONE ``git cat-file --batch``: its (object id,
        type, content bytes), or ``None`` when there is no such object."""
        if not specs:
            return []
        requests = "".join(f"{spec}\n" for spec in specs).encode("utf-8")
        result = subprocess.run(["git", "cat-file", "--batch"], cwd=self.repo_root, input=requests,
                                capture_output=True, check=True, env=git_environment())
        answers = parse_cat_file_batch(result.stdout)
        if len(answers) != len(specs):
            raise ValueError(f"git cat-file --batch answered {len(answers)} of {len(specs)} requests")
        return answers

    def grep_tracked(self, pattern: str) -> List[Tuple[str, int, str]]:
        """ONE ``git grep`` of the extended regex ``pattern`` over every tracked text file of this
        checkout, from the top of the repository, binary files skipped: ``(path, line number, line)``
        for each matching line, in git's order. The user's grep configuration (columns, colour, pattern
        type) is overridden, and the call says ``--no-literal-pathspecs`` itself: under an inherited
        ``GIT_LITERAL_PATHSPECS=1`` git would grep a file NAMED ``:/``, find nothing, and the key scan would
        pass any key (cloud review U4). A line that is not UTF-8 is decoded with replacement characters."""
        result = subprocess.run(
            ["git", "--no-literal-pathspecs", "grep", "-z", "-n", "--no-column", "-I", "--full-name", "--no-color",
             "-E", "-e", pattern, "--", ":/"],
            cwd=self.repo_root, capture_output=True, env=git_environment())
        if result.returncode == 1:  # no line matched
            return []
        result.check_returncode()
        hits = (line.split("\0", 2) for line in result.stdout.decode("utf-8", errors="replace").split("\n") if line)
        return [(path, int(number), text) for path, number, text in hits]

    # ---- whether a ref's record is news (AB-D23): read-only, never fetches ------------------------

    def last_commit_changing(self, ref: str, path) -> Optional[str]:
        """The full id of the commit that last changed the ABSOLUTE ``path`` in ``ref``'s history —
        git's default history simplification: a merge that took the file from one parent unchanged
        leads to that parent's change — or ``None`` when no commit there touched it."""
        listing = self._run(self._pathspec_call(["log", "-1", "--format=%H", ref], [path], literal=True))
        return listing.stdout.strip() or None

    def file_states(self, ref: str, path) -> List[str]:
        """Every content the ABSOLUTE ``path`` has held in ``ref``'s history, as blob ids, NEWEST FIRST,
        each once (at its most recent appearance). A merge is compared with each parent (``-m``), so
        a state a merge itself wrote is among them; a deletion is no state. Empty when no commit
        there touched the path."""
        listing = self._run(self._pathspec_call(["log", "-m", "--no-renames", "--format=", "--raw", "--no-abbrev", ref],
                                                [path], literal=True))
        states: List[str] = []
        for line in listing.stdout.split("\n"):
            if not line.startswith(":"):
                continue
            blob = line.split()[3]
            if blob.strip("0") and blob not in states:
                states.append(blob)
        return states

    def contains(self, ancestor: str, descendant: str) -> bool:
        """Whether ``descendant`` holds every commit of ``ancestor`` — ``False`` when either names no
        commit (a branch with no commit yet holds nothing)."""
        return subprocess.run(["git", "merge-base", "--is-ancestor", ancestor, descendant],
                              cwd=self.repo_root, capture_output=True, env=git_environment()).returncode == 0


def _as_no_pattern(name: str) -> str:
    """``name`` as a git glob that matches that name alone (``glob.escape`` leaves the backslash, git's own escape)."""
    return glob.escape(name.replace("\\", "\\\\"))


def porcelain_names(lines: Iterable[str]) -> List[str]:
    """Every path ``git status --porcelain`` (v1) names in ``lines``, from the repository's top, as git spells it:
    a line's ``XY <path>``, and both sides of a rename's or copy's ``<from> -> <to>``; a name git quoted unquoted
    (``_unquoted``). A folder git lists whole keeps its ``/``."""
    names: List[str] = []
    for line in lines:
        both = line[3:].split(" -> ") if {"R", "C"} & set(line[:2]) else [line[3:]]
        names.extend(_unquoted(name) for name in both)
    return names


def _unquoted(name: str) -> str:
    """``name`` as git printed it, its C-style quoting undone: git quotes a name holding a ``"``, a backslash, a
    control character or (under ``core.quotePath``) a byte outside ASCII, the bytes as octal escapes."""
    if not (len(name) > 1 and name[0] == name[-1] == '"'):
        return name
    escaped = name[1:-1].encode("utf-8").decode("unicode_escape")
    return escaped.encode("latin-1").decode("utf-8", errors="surrogateescape")


def paths_listed(paths: Sequence[Path], lines: Sequence[str], top: Path) -> List[Path]:
    """Those of the ABSOLUTE ``paths`` — each at or below the repository's top ``top`` — that the lines of ONE
    ``git status --porcelain`` over them all (``SubprocessGit.uncommitted_lines``) name, in ``paths``' order: a name
    that IS the path, lies below it, or is a folder git lists whole above it — compared part by part, and in lower
    case on a disk that ignores letter case (git spells a name as its index or the disk holds it).

    Should the lines name none of them, git's own names, from ``top``: a change git listed is never named as none."""
    fold = str.lower if ignores_letter_case(top) else str
    names = [name.rstrip("/") for name in porcelain_names(lines)]
    listed = [_folded(name.split("/"), fold) for name in names]
    named = [path for path in paths
             if any(_one_holds_the_other(_folded(relative_parts(path, top), fold), name) for name in listed)]
    return named or [top / name for name in names]


def _folded(parts: Iterable[str], fold) -> Tuple[str, ...]:
    return tuple(fold(part) for part in parts)


def _one_holds_the_other(one: Tuple[str, ...], other: Tuple[str, ...]) -> bool:
    """Whether one path's parts begin the other's — the same path, or a folder and something below it."""
    shorter = min(len(one), len(other))
    return one[:shorter] == other[:shorter]


def _listed_otherwise(files: Set[Path], listed: Sequence[Path]) -> Set[Path]:
    """Those of ``files`` that ARE one of the tracked paths ``listed``, spelled otherwise: in the same folder, under
    the same name — or under one that differs only in letter case and is the same file on disk. (On a case-sensitive
    disk those are two files.) The disk is asked about each folder ONCE: every arc may hold a file of one name, and a
    question costs milliseconds on a Windows folder under WSL."""
    names = {file.name.lower() for file in files}
    place = lru_cache(maxsize=None)(folder_identity)
    held: Dict[tuple, List[Path]] = {}
    for path in (path for path in listed if path.name.lower() in names):
        held.setdefault((place(path.parent), path.name.lower()), []).append(path)
    return {file for file in files for path in held.get((place(file.parent), file.name.lower()), ())
            if path.name == file.name or _same_directory_entry(path, file)}


def pathspec_for(parts: Tuple[str, ...], *, any_letter_case: bool) -> str:
    """THE pathspec git is handed for ``parts`` — a path below a repository's top, in any spelling (T-194, AB-D31).
    With ``any_letter_case`` (the disk ignores it): ``:(top,icase,literal)<parts joined by "/">``, measured right
    in every index/disk world for ``status``, ``add``, ``commit --``, ``checkout --no-overlay HEAD --``,
    ``rm --cached`` and ``log`` — git reaches a tracked file and an untracked one under any spelling, and a new
    file is recorded under the folder spelling the index holds, else the disk's. The root itself stays ``.``:
    the magic followed by ``.`` lists NOTHING, with exit 0. Else the parts as given, joined.

    Measured limits, left as they are: git's letter-case magic folds ASCII letters only, so a part holding a letter
    outside ASCII reaches here already spelled as the DISK lists it (``outside_ascii_as_the_disk_lists``) — what is
    left is a name whose INDEX and DISK spellings differ in the case of such a letter (the index holds ``É.md``, the
    disk lists ``é.md``): not matched, silently, on git 2.34 and Git for Windows 2.55 alike. One FILE the index
    holds under two spellings (``x.md`` and ``X.md``, one file on such a disk) is listed twice by ``status`` and
    taken once by ``add`` and ``commit``, so it reads dirty until the index is mended (AB-D31, 4.6)."""
    spelled = PurePosixPath(*parts).as_posix()
    return f":(top,icase,literal){spelled}" if any_letter_case and parts else spelled


def outside_ascii_as_the_disk_lists(root: Path, parts: Tuple[str, ...]) -> Tuple[str, ...]:
    """``parts`` — a path below the repository's top ``root``, on a disk that ignores letter case — with each part
    that holds a letter outside ASCII spelled as the DISK lists it (``name_on_disk``: its folder listed once, the
    entry found by identity), before git's letter-case magic, which folds ASCII letters only, is applied to them
    (T-194, AB-D31 (5)): a held ``é.md`` given as ``É.md`` — ONE file on such a disk — was silently missed. A part
    that is pure ASCII is kept, and its folder is not listed: the magic matches it. A part that is not on disk stays
    as given. Each part's folder is the parts before it, as already spelled. Not for a read on a ref: there the
    index's spelling is asked (``spellings_on_a_ref``), which folds any letter. "A letter outside ASCII" is any
    character outside it: the disk folds some that are no ``isalpha()`` letter (``Ⓐ.md`` and ``ⓐ.md`` are one file
    on drvfs, measured 2026-12-14), and a part looked up that needed none costs one listing."""
    spelled: Tuple[str, ...] = ()
    for part in parts:
        outside_ascii = not part.isascii()
        spelled += (name_on_disk(root.joinpath(*spelled), part) if outside_ascii else part,)
    return spelled


def ignores_letter_case(root: Path) -> bool:
    """Whether the disk under the repository at ``root`` ignores letter case — by identity and without a process:
    its ``.git`` and ``.GIT`` are ONE directory entry. With no ``.git`` there (``root`` is no work tree's top):
    ``False``, and its paths are handed to git as given."""
    return _same_directory_entry(root / ".git", root / ".GIT")


def spellings_by_lowercase(names: Iterable[str]) -> Dict[str, List[str]]:
    """Every path git's index holds — each of ``names`` AND each folder above one — keyed by its lower-cased
    spelling: the spellings the index holds for it, in the order met, each once. Folders are in it because git
    holds a folder only as the prefix of its files, and a caller names folders too (an archive, ``<ref>:<folder>``)."""
    seen: Set[str] = set()
    held: Dict[str, List[str]] = {}
    for name in names:
        spelled = name
        while spelled and spelled not in seen:   # a folder already seen brought the folders above it
            seen.add(spelled)
            held.setdefault(spelled.lower(), []).append(spelled)
            spelled = spelled.rpartition("/")[0]
    return held


def spelling_git_holds(parts: Tuple[str, ...], root: Path, held: Dict[str, List[str]]) -> Tuple[str, ...]:
    """THE spelling git is handed for ``parts`` — a path below the repository's top ``root`` — on a disk that
    ignores letter case; ``held`` is what git's index holds (``spellings_by_lowercase``). Measured (AB-D29):
    1. the path as the INDEX holds it (``_spelling_in_the_index``) — for a tracked file only that spelling works;
    2. else the same question for its parent, then its last part as that folder lists it ON DISK
       (``name_on_disk``) — where git holds nothing of a folder, ``git add`` records the spelling it is handed;
    3. a part that is not on disk: as given."""
    if not parts:
        return ()
    in_the_index = _spelling_in_the_index(parts, root, held)
    if in_the_index is not None:
        return in_the_index
    parent = spelling_git_holds(parts[:-1], root, held)
    return (*parent, name_on_disk(root.joinpath(*parts[:-1]), parts[-1]))


def _spelling_in_the_index(parts: Tuple[str, ...], root: Path,
                           held: Dict[str, List[str]]) -> Optional[Tuple[str, ...]]:
    """The spelling git's index holds for ``parts`` (a tracked file, or a folder above one): ``parts`` themselves
    when the index holds exactly that — the disk is not asked — else the first held spelling that differs only in
    letter case AND is the same file on disk; ``None`` when it holds neither (a case-variant that is gone from
    disk, or is a second file on a disk that tells letter case apart, is not this path)."""
    given = "/".join(parts)
    spellings = held.get(given.lower(), ())
    if given in spellings:
        return parts
    here = root.joinpath(*parts)
    return next((tuple(spelled.split("/")) for spelled in spellings if _same_directory_entry(root / spelled, here)),
                None)


def name_on_disk(folder: Path, name: str) -> str:
    """THE name ``folder`` lists the entry ``name`` under: ``name`` itself when it is listed exactly, else the one
    listed name that differs only in letter case and is the same file; ``name`` as given when the entry is not on
    disk, or the folder cannot be listed. The folder is listed once. Any entry answers — a file or a folder: a caller
    that wants a folder only asks that itself (``keys.arc_name_as_its_folder_spells``)."""
    try:
        listed = os.listdir(folder)
    except OSError:
        return name
    if name in listed:
        return name
    return next((other for other in listed
                 if other.lower() == name.lower() and _same_directory_entry(folder / other, folder / name)), name)


def _same_directory_entry(a: Path, b: Path) -> bool:
    """Whether two paths are one file on disk, a symlink being itself and not what it points at."""
    try:
        return os.path.samestat(os.lstat(a), os.lstat(b))
    except OSError:
        return False


#: A folder's mode in a raw tree object; a submodule's. Every other entry is a file (or a link).
_TREE_MODE, _SUBMODULE_MODE = b"40000", b"160000"


def tree_entries(content: bytes, id_bytes: int) -> List[Tuple[bytes, str]]:
    """``(mode, name)`` for every entry of a raw git tree object. Its entries are
    ``<mode> <name>\\0<id>`` back to back, the id in ``id_bytes`` raw bytes (20 for SHA-1, 32 for
    SHA-256). A name that is not UTF-8 is decoded with replacement characters."""
    entries: List[Tuple[bytes, str]] = []
    at = 0
    while at < len(content):
        space = content.index(b" ", at)
        end = content.index(b"\0", space)
        entries.append((content[at:space], content[space + 1:end].decode("utf-8", errors="replace")))
        at = end + 1 + id_bytes
    return entries


def tree_folders(content: bytes, id_bytes: int) -> List[str]:
    """The names of the FOLDERS in a raw git tree object."""
    return [name for mode, name in tree_entries(content, id_bytes) if mode == _TREE_MODE]


def tree_files(content: bytes, id_bytes: int) -> List[str]:
    """The names of the FILES in a raw git tree object: every entry but a folder or a submodule."""
    return [name for mode, name in tree_entries(content, id_bytes) if mode not in (_TREE_MODE, _SUBMODULE_MODE)]


#: The words ``git cat-file --batch`` ends a line with for an object it cannot give.
_NOT_FOUND = ("missing", "ambiguous")


def parse_cat_file_batch(output: bytes) -> List[Optional[Tuple[str, str, bytes]]]:
    """``git cat-file --batch``'s answers, in request order: ``(object id, type, content)`` for an
    object it found, ``None`` for one it reports missing or ambiguous. Content is cut by the header's
    size, which counts BYTES — never by lines: it may hold newlines, and text that looks like a header."""
    answers: List[Optional[Tuple[str, str, bytes]]] = []
    at = 0
    while at < len(output):
        end = output.find(b"\n", at)
        if end == -1:
            raise ValueError(f"cat-file --batch output ends inside a header at byte {at}")
        header = output[at:end].decode("utf-8", errors="replace")  # a request is echoed as given
        at = end + 1
        if header.rsplit(" ", 1)[-1] in _NOT_FOUND:
            answers.append(None)
            continue
        oid, kind, size = _batch_header(header, at)
        if output[at + size:at + size + 1] != b"\n":
            raise ValueError(f"cat-file --batch output is cut short in the object at byte {at}")
        answers.append((oid, kind, output[at:at + size]))
        at += size + 1
    return answers


def _batch_header(header: str, at: int) -> Tuple[str, str, int]:
    parts = header.split(" ")
    if len(parts) != 3 or not parts[2].isdigit():
        raise ValueError(f"cat-file --batch printed {header!r}, not `<oid> <type> <size>`, before byte {at}")
    return parts[0], parts[1], int(parts[2])
