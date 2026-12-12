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

import glob
import os
import subprocess
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from sessiontracking.gitenv import git_environment
from sessiontracking.roots import folder_identity, relative_parts


class StoreError(Exception):
    """A path handed to the adapter is relative, or lies outside the adapter's repository."""


class SubprocessGit:
    """Real-git implementation of the adapter the orchestrator depends on."""

    def __init__(self, repo_root):
        self.repo_root = str(repo_root)

    def _run(self, args: List[str]) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", *args],
            cwd=self.repo_root,
            capture_output=True,
            encoding="utf-8",  # git's output is UTF-8; never the platform default (ARC-D17)
            check=True, env=git_environment(),
        )

    def _pathspecs(self, paths: Iterable) -> List[str]:
        """Each absolute path as a pathspec relative to this repository's root.

        The path is placed by IDENTITY (``roots.relative_parts``; T-190), so a path reached through a
        symlink (``~/workspaces`` -> ``/mnt/i/workspaces`` on the dev machine) or spelled in another letter
        case on a case-insensitive filesystem still roots correctly. A relative path is refused, never
        guessed at: read against the wrong root, git reports a missing file as clean, and the
        precondition passes vacuously.
        """
        root = Path(self.repo_root).resolve()
        specs = []
        for path in map(Path, paths):
            if not path.is_absolute():
                raise StoreError(f"{path} is a relative path; the store at {root} takes absolute paths only")
            parts = relative_parts(path, root)
            if parts is None:
                raise StoreError(f"{path} is outside the store at {root}")
            specs.append(PurePosixPath(*parts).as_posix())
        return specs

    def is_clean(self, paths: Iterable) -> bool:
        """True if none of the given absolute paths have uncommitted changes."""
        result = self._run(["status", "--porcelain", "--", *self._pathspecs(paths)])
        return result.stdout.strip() == ""

    def add(self, paths: Iterable) -> None:
        self._run(["add", "--", *self._pathspecs(paths)])

    def commit(self, message: str) -> None:
        self._run(["commit", "-m", message])

    def restore_head(self, paths: Iterable) -> None:
        """Reset the given absolute paths to HEAD, index AND work tree (the rollback primitive).

        ``--no-overlay`` also removes a file HEAD lacks — a staged new archive file. Restoring
        from HEAD, not the index, is AB-D12: the handoff stages its own edits before it commits,
        so a plain ``checkout --`` "restored" the new content after a failed commit. Every path
        must be known to git (in HEAD or the index), or git aborts the whole restore.
        """
        self._run(["checkout", "--no-overlay", "HEAD", "--", *self._pathspecs(paths)])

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
        self._pathspecs(file for file in files if not file.is_absolute())  # refuses a relative one, in its words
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
        once however many refs share it."""
        (spec,) = self._pathspecs([folder])
        names: dict = {}
        found: List[Tuple[str, str]] = []
        for ref, answer in zip(refs, self.read_objects([f"{ref}:{spec}" for ref in refs])):
            if answer is None or answer[1] != "tree":
                continue
            oid, _, content = answer
            if oid not in names:
                names[oid] = tree_folders(content, len(oid) // 2)
            found.extend((ref, f"{spec}/{name}") for name in names[oid])
        return found

    def files_in(self, folders: Sequence[Tuple[str, object]]) -> List[List[str]]:
        """For each ``(ref, ABSOLUTE folder)``, the names of the files directly inside that folder on
        that ref — none when the ref has no such folder. ONE ``git cat-file --batch`` for them all."""
        specs = [f"{ref}:{self._pathspecs([folder])[0]}" for ref, folder in folders]
        return [[] if answer is None or answer[1] != "tree" else tree_files(answer[2], len(answer[0]) // 2)
                for answer in self.read_objects(specs)]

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
        type) is overridden. A line that is not UTF-8 is decoded with replacement characters."""
        result = subprocess.run(
            ["git", "grep", "-z", "-n", "--no-column", "-I", "--full-name", "--no-color", "-E", "-e", pattern,
             "--", ":/"],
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
        (spec,) = self._pathspecs([path])
        listing = self._run(["--literal-pathspecs", "log", "-1", "--format=%H", ref, "--", spec])
        return listing.stdout.strip() or None

    def file_states(self, ref: str, path) -> List[str]:
        """Every content the ABSOLUTE ``path`` has held in ``ref``'s history, as blob ids, NEWEST FIRST,
        each once (at its most recent appearance). A merge is compared with each parent (``-m``), so
        a state a merge itself wrote is among them; a deletion is no state. Empty when no commit
        there touched the path."""
        (spec,) = self._pathspecs([path])
        listing = self._run(["--literal-pathspecs", "log", "-m", "--no-renames", "--format=", "--raw", "--no-abbrev",
                             ref, "--", spec])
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
