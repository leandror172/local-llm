"""Where session tracking lives — the one root resolver (session-arcs step 0.4; ARC-D3, ARC-D9).

Two roots, kept apart everywhere:

- the **project** root — the git work tree the session works in: code, its history (which harvest
  reads), and project tools such as ref-indexing's ``.claude/tools/ref-lookup.sh`` (ARC-D3 keeps those
  out of scope — they are not tracking files);
- the **tracking** root — where the tracking files live: session log, archive, register, resume
  config, per-run handoff logs.

**Lookup order (ARC-D9):** ``$SESSION_TRACKING_ROOT`` → ``git config --local sessiontracking.root`` →
the in-repo default ``<project>/.claude``, which stays the default so v11 repos change nothing
(ARC-D3). ``--local`` on purpose: the pointer belongs to ONE clone (ARC-D9); a value in the user's
global config would silently point every repository at one folder.

**Register v1 is coherent only with the default root.** Its ``file:`` paths spell ``.claude/`` and are
joined to the PROJECT root, while code-owned paths (rotation, run logs) follow the TRACKING root — so
any other root would send one handoff's writes to two places. ``check_v1_register_fits`` refuses that
(AB-D10). Register schema 2 joins its ``file:`` paths to the tracking root instead, so it fits any
root: ``register_root`` is the one place that says which root a register's paths hang off.

**The project is the TOP of the work tree a command names, and two paths are compared by IDENTITY (T-190, ruled
2026-12-11).** Every command takes ``work_tree_top`` of its ``--repo-root`` (else of the folder it runs in): a
subdirectory becomes its top, and a top keeps the spelling it was given (unless that spelling holds a ``..``:
then git's own, T-195). "Are these one folder" is
``same_folder`` and "is this inside that" is ``relative_parts`` — the inode, never the spelling: on a
case-insensitive filesystem ``/mnt/i/WORKSPACES/x`` and ``/mnt/i/workspaces/x`` are one folder, and an in-repo
root named in another letter case is still in-repo.

**Identity says WHERE a path lies, not how git spells it (T-194).** ``relative_parts`` returns the parts below a
root in the PATH's own spelling, and git matches a pathspec by its letters: what git is handed is the adapter's
to decide (``handoff.gitio.SubprocessGit._pathspec_call`` — letter-case magic on a disk that ignores letter
case — and ``spellings_on_a_ref`` for a read on a ref's tree; AB-D31). **A path git PRINTED is read by
``path_git_printed`` (T-195):** the one newline git ends it with comes off and nothing else — a folder's name may
end in white space.

**The folder a command is given decides which repository git answers for (T-177, ruled 2026-12-12):** every process
the engine starts runs without the environment variables that name another one (``gitenv.git_environment``).
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping, Optional, Tuple

from sessiontracking.gitenv import git_environment

ENV_VAR = "SESSION_TRACKING_ROOT"
GIT_CONFIG_KEY = "sessiontracking.root"
DEFAULT_DIRNAME = ".claude"
#: The two settings a tracking root can come from, as every message names them.
FROM_ENV, FROM_GIT_CONFIG = f"${ENV_VAR}", f"git config {GIT_CONFIG_KEY}"


class RootError(Exception):
    """The resolved tracking root cannot be used with this repository's register."""


@dataclass(frozen=True)
class Roots:
    project: Path
    tracking: Path
    #: Which setting named ``tracking`` — ``$SESSION_TRACKING_ROOT`` or ``git config
    #: sessiontracking.root`` — or ``None`` for the in-repo default (session-arcs step 3.4: a stale
    #: pointer is reported by its source). Not part of a root's identity.
    source: Optional[str] = field(default=None, compare=False)

    @classmethod
    def in_repo_default(cls, project: Path) -> "Roots":
        """The default layout, consulting neither the environment nor git config."""
        return cls(Path(project), Path(project) / DEFAULT_DIRNAME)

    @property
    def is_default(self) -> bool:
        return same_folder(self.tracking, self.project / DEFAULT_DIRNAME)

    @property
    def is_external(self) -> bool:
        """Whether the tracking root resolves OUTSIDE the project's work tree (session-arcs step 3.4;
        AB-D25): its own repository — a store — never the project's. THE one test of "external";
        every decision that differs between the two layouts asks it."""
        return relative_parts(self.tracking, self.project) is None

    @property
    def registry(self) -> Path:
        return self.tracking / "handoff" / "registry.yaml"

    @property
    def resume_config(self) -> Path:
        return self.tracking / "resume.yaml"

    @property
    def session_log(self) -> Path:
        return self.tracking / "session-log.md"

    @property
    def archive(self) -> Path:
        return self.tracking / "archive"

    @property
    def handoff_runs(self) -> Path:
        """The run directories' folder under the tracking root — where an IN-REPO root keeps them.
        Where THIS clone's are is ``runlog.runs_folder`` (an external root keeps them elsewhere)."""
        return self.tracking / "local" / "handoff-runs"


# ---- which folder is the project, and are two paths one folder (T-190) ----------------------------------

def work_tree_top(path: Path) -> Path:
    """The project a command takes for ``path``: the TOP of the git work tree ``path`` is in (git is asked once,
    ``git rev-parse --show-toplevel`` in ``path``). ``path`` itself, made absolute and spelled AS GIVEN, when it
    IS that top (``same_folder``) — a ``--repo-root ~/workspaces/llm`` keeps printing ``~/workspaces/…`` paths,
    though git answers the physical one; git's answer when ``path`` lies below it, or is spelled with a ``..``
    part (``git_work_tree_top``). Outside any work tree — git
    says so, or cannot be run there (a folder that does not exist) — ``path`` as given, made absolute: a path in
    no repository is taken as it always was."""
    try:
        return git_work_tree_top(path)
    except (NotInAWorkTree, OSError):
        return Path(path).absolute()


class NotInAWorkTree(Exception):
    """git says a folder is in no work tree; the message is git's own words (its stderr)."""


def git_work_tree_top(path: Path) -> Path:
    """``work_tree_top``'s answer for a command that REFUSES a folder outside any work tree (``st-arc`` and
    ``st-harvest --arc`` with no ``--repo-root``): ``NotInAWorkTree`` where git says there is none, and the
    ``OSError`` of a folder git cannot be run in, instead of the path as given.

    git's answer is read as git prints it (T-195): one newline off (``path_git_printed``), a name that is not
    UTF-8 as ``pathlib`` spells it. A ``path`` with a ``..`` part gets git's own spelling even when it IS the
    top: ``Path.absolute()`` keeps the ``..`` (``<top>/sub/..``, whose ``.name`` is ``..``), and
    ``os.path.abspath`` is lexical — wrong across a symlink."""
    answer = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=path, capture_output=True,
                            errors="surrogateescape",  # a top whose name is not UTF-8, as `pathlib` spells it
                            encoding="utf-8", env=git_environment())
    top = path_git_printed(answer.stdout)
    if answer.returncode != 0 or not top:
        raise NotInAWorkTree(answer.stderr)
    if ".." in Path(path).parts:
        return Path(top)
    return Path(path).absolute() if same_folder(path, top) else Path(top)


def path_git_printed(answer: str) -> str:
    """A PATH as git printed it: ``answer`` without the ONE newline git ends a line with, and with every other
    character kept — a folder's name may end in white space, which ``strip()`` would eat (T-195). An answer
    that is not a path (a ref, a count, a config value) is not read with this. ``""`` still means "no answer"."""
    return answer[:-1] if answer.endswith("\n") else answer


def same_folder(a: Path, b: Path) -> bool:
    """Whether ``a`` and ``b`` are ONE folder (or file) — by identity, never by spelling. Both existing: the
    comparison ``os.path.samefile`` makes, ``(st_dev, st_ino)``. Either absent: the nearest EXISTING ancestor of
    each is compared by identity and the absent rest by spelling — what does not exist has no inode, so on a
    case-insensitive filesystem ``x/New`` and ``x/new`` compare UNEQUAL while neither exists (measured, accepted:
    T-190). Both sides are ``resolve()``d first, as every comparison here was before. Never raises for a missing
    path; a symlink loop raises ``RuntimeError``, as ``Path.resolve`` does (Python < 3.13)."""
    return folder_identity(a) == folder_identity(b)


def folder_identity(path: Path) -> tuple:
    """What ``same_folder`` compares, as a value that can be kept: two paths are ONE folder (or file) when theirs are
    equal. It asks the disk; a caller with many paths in few folders asks once per folder."""
    return _identity(Path(path).resolve())


def relative_parts(path: Path, root: Path) -> Optional[Tuple[str, ...]]:
    """The parts of ``path`` below ``root`` — ``()`` when it IS ``root`` — when it is ``root`` or lies inside it
    BY IDENTITY (``same_folder``), else ``None``. ``path``'s own folders are asked from the deepest up; the parts
    below the first that is ``root``'s folder are returned in ``path``'s own spelling (its symlinks resolved, as
    every comparison here was before) — not in git's: what git is handed is the adapter's to decide
    (``handoff.gitio.SubprocessGit._pathspec_call``, ``spellings_on_a_ref``; T-194). Never raises for a missing
    path; a symlink loop raises ``RuntimeError``, as ``Path.resolve`` does (Python < 3.13)."""
    wanted = _identity(Path(root).resolve())
    resolved = Path(path).resolve()
    for folder in (resolved, *resolved.parents):
        if _identity(folder) == wanted:
            return resolved.parts[len(folder.parts):]
    return None


def _identity(resolved: Path) -> tuple:
    """What the resolved path IS: the ``(st_dev, st_ino)`` of its nearest existing ancestor (itself, when it
    exists) and the parts below that one, which do not exist and so are known by their spelling alone. A part
    ``os.stat`` cannot read, for any reason, counts as absent (as ``os.path.exists`` reads it)."""
    for ancestor in (resolved, *resolved.parents):
        try:
            found = os.stat(ancestor)
        except OSError:
            continue
        return (found.st_dev, found.st_ino), resolved.parts[len(ancestor.parts):]
    return None, resolved.parts


def interpret_root_value(raw: str, project: Path, *, source: str = ENV_VAR) -> Optional[Path]:
    """Turn one configured value (from the environment or git config) into a tracking root.

    The policy (AB-D11, decided 2026-11-20):

    - an EMPTY or whitespace-only value means "not set", so the lookup falls through to the next
      source (``export SESSION_TRACKING_ROOT=`` is how a variable is usually cleared);
    - a leading ``~`` is expanded (OneDrive paths are written ``~/OneDrive/...``; git config does not
      expand it);
    - the result must be ABSOLUTE — a relative value raises ``RootError``. The git config pointer is
      shared by every worktree of a clone, so "relative to the project" would give each worktree a
      different folder and break ARC-D9's same-answer-from-every-worktree rule; "relative to the
      current directory" would change with where the command runs.

    Spaces inside the path are kept (``OneDrive - Corp``, measured for ARC-D9). ``project`` is unused
    by this policy; it stays in the signature so a later in-repo meaning needs no caller change.
    """
    value = raw.strip()
    if not value:
        return None
    try:
        path = Path(value).expanduser()
    except RuntimeError:  # pathlib's answer to an unknown ``~user`` — a crash, not a message
        raise RootError(f"{source} is {raw!r}: cannot expand its leading ~ (no such user's home).")
    if not path.is_absolute():
        raise RootError(
            f"{source} is {raw!r}, a relative path. The tracking root must be absolute (a leading "
            f"~ is expanded): a relative value would mean a different folder in each worktree."
        )
    return path


def read_git_config_root(project: Path) -> Optional[str]:
    """``git config --local --get sessiontracking.root`` in ``project``; ``None`` when unset, when
    ``project`` is not inside a git repository, or when git is missing."""
    try:
        result = subprocess.run(
            ["git", "config", "--local", "--get", GIT_CONFIG_KEY],
            cwd=project, capture_output=True, encoding="utf-8", env=git_environment(),
        )
    except (FileNotFoundError, NotADirectoryError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def read_git_common_dir(project: Path) -> Path:
    """The clone's git COMMON dir — the folder every worktree of the clone shares (for the main
    checkout ``<top>/.git``; a linked worktree names the same one) — as an absolute, resolved
    path. Raises ``RootError`` when ``project`` is not inside a git work tree."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--git-common-dir"],
            cwd=project,
            capture_output=True,
            encoding="utf-8", env=git_environment(),
        )
    except (FileNotFoundError, NotADirectoryError):
        raise RootError(_not_in_a_clone(project)) from None
    if result.returncode != 0:
        raise RootError(_not_in_a_clone(project))
    common_dir = Path(path_git_printed(result.stdout))
    return common_dir.resolve() if common_dir.is_absolute() else (project / common_dir).resolve()


def _not_in_a_clone(project: Path) -> str:
    return (f"{project} is not inside a git work tree — the run directories of an external tracking root "
            f"live in the clone's git folder")


def resolve_roots(
    project: Path,
    *,
    environ: Mapping[str, str] = os.environ,
    git_config: Callable[[Path], Optional[str]] = read_git_config_root,
) -> Roots:
    """The project's roots, by the ARC-D9 lookup order. The git config is read only when the
    environment does not decide."""
    project = Path(project)
    from_env = environ.get(ENV_VAR)
    if from_env is not None:
        tracking = interpret_root_value(from_env, project, source=FROM_ENV)
        if tracking is not None:
            return Roots(project, tracking, FROM_ENV)
    from_config = git_config(project)
    if from_config is not None:
        tracking = interpret_root_value(from_config, project, source=FROM_GIT_CONFIG)
        if tracking is not None:
            return Roots(project, tracking, FROM_GIT_CONFIG)
    return Roots.in_repo_default(project)


def register_root(roots: Roots, register) -> Path:
    """The root ``register``'s ``file:`` paths are joined to: the PROJECT root for schema 1, the
    TRACKING root for schema 2 — see the module doc. ``register`` is the loaded ``Register``."""
    return roots.project if register.version == 1 else roots.tracking


def check_v1_register_fits(roots: Roots, register) -> None:
    """Refuse a non-default tracking root while ``register`` is schema 1 (AB-D10) — see the module
    doc. A schema-2 register fits any root. ``register`` must be the loaded ``Register``: a plain
    copy of its roles has no ``.version``, and that fails here instead of being guessed."""
    if register.version == 1:
        _refuse_unless_default(roots, "this repository's register is schema 1")


def check_default_root(roots: Roots, command: str = "this command") -> None:
    """The same refusal for a command that runs schema 1 only — ``st-rotate``, which refuses a
    schema-2 repository outright (rotation is schema 1's) and so reaches this with schema 1 or with
    no register at all."""
    _refuse_unless_default(roots, f"{command} runs register schema 1 only")


def _refuse_unless_default(roots: Roots, why: str) -> None:
    if not roots.is_default:
        raise RootError(
            f"the tracking root resolves to {roots.tracking}, but {why}, whose file: paths are "
            f"fixed at {roots.project / DEFAULT_DIRNAME} — the handoff would write to both places. "
            f"Unset ${ENV_VAR} and `git config --local --unset {GIT_CONFIG_KEY}`, or move this "
            f"repository's register to schema 2, whose paths hang off the tracking root."
        )
