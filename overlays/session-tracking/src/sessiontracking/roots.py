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
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Optional

ENV_VAR = "SESSION_TRACKING_ROOT"
GIT_CONFIG_KEY = "sessiontracking.root"
DEFAULT_DIRNAME = ".claude"


class RootError(Exception):
    """The resolved tracking root cannot be used with this repository's register."""


@dataclass(frozen=True)
class Roots:
    project: Path
    tracking: Path

    @classmethod
    def in_repo_default(cls, project: Path) -> "Roots":
        """The default layout, consulting neither the environment nor git config."""
        return cls(Path(project), Path(project) / DEFAULT_DIRNAME)

    @property
    def is_default(self) -> bool:
        return self.tracking.resolve() == (self.project / DEFAULT_DIRNAME).resolve()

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
        return self.tracking / "local" / "handoff-runs"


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
            cwd=project, capture_output=True, encoding="utf-8",
        )
    except (FileNotFoundError, NotADirectoryError):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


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
        tracking = interpret_root_value(from_env, project, source=f"${ENV_VAR}")
        if tracking is not None:
            return Roots(project, tracking)
    from_config = git_config(project)
    if from_config is not None:
        tracking = interpret_root_value(from_config, project, source=f"git config {GIT_CONFIG_KEY}")
        if tracking is not None:
            return Roots(project, tracking)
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
