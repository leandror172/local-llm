"""Which layout a checkout is on, and what is answered where another installer serves it (AB-D34 (4), AB-D42).

An overlay whose manifest names another installer (``other_layouts: served_by:``) is this installer's on the v11
layout alone. ``the_checkout`` asks which layout it is, once per run, with the package's own root resolution, register
loader and names: v11 is what the package's install refuses naming THIS installer (``install/tracking.py``), and
``test_other_layouts.py`` pins the two to each other. **They part where the package stops before it looks at the
tracking** — a target in no work tree, a repository git gives no answer for, v11 files and no register beside our rules
block at home: tracking alone is asked here, so v11 there is v11, and today's code runs. Off v11, ``--verify`` is the
package's own check (``the_packages_check``) and whatever writes, or previews a write, is refused (``the_refusal``).

**Two questions can fail:** where the tracking root is, and what its register holds (``LayoutUnreadable``). The
installer then says so itself, in one row, and does not ask the package, which takes some of those damaged files for a
defect of its own.

Every function here returns its ``Answer``; ``install-overlay.py`` prints it. The package is imported inside the
functions that ask it: an overlay that names no other installer never imports it.
"""

import os
import shlex
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from .actions import _load_register_api

V11_ONLY = "this installer writes the v11 layout only"
MEND_IT = "Mend it and run again."
#: The installer's default ``--install-level``, spelled as the package's own ``--level`` spells it.
USER_LEVEL = "user"
#: What a damaged register raises beside the loader's own ``RegistryError``: a file that cannot be opened; bytes that
#: are not UTF-8, or a value that does not exist (a date); nesting too deep; a tag PyYAML cannot build its value for; a
#: character escape past the last there is (``OverflowError``).
A_DAMAGED_REGISTER_RAISES = (OSError, ValueError, RecursionError, LookupError, AttributeError, ArithmeticError)


class PackageNotImportable(Exception):
    """The session-tracking package, or a part of it the question needs, cannot be imported; the message says which.
    ``came_from`` is the file of a copy that WAS imported, from elsewhere than this overlay, and lacks that part."""

    def __init__(self, reason: str, came_from: Optional[Path] = None):
        super().__init__(reason)
        self.came_from = came_from


class LayoutUnreadable(Exception):
    """The layout of the repository at ``top`` cannot be told: ``what`` was asked, and ``why`` it gave no answer."""

    def __init__(self, top: Path, what: str, why: str):
        super().__init__(f"{what} {why}")
        self.top, self.what, self.why = top, what, why


@dataclass(frozen=True)
class Row:
    """One row of the report, as ``lib.report.record`` takes it."""
    action: str
    target: str
    reason: str = ""


@dataclass(frozen=True)
class Answer:
    rows: tuple[Row, ...]
    exit_code: int
    #: The header's line that says who answered; empty when nobody was asked.
    checker: str = ""


@dataclass(frozen=True)
class Tracking:
    """Where a checkout tracks, as the package resolves it (its ``Roots``), and what that folder is."""
    roots: Any
    is_the_default: bool
    is_a_store: bool


@dataclass(frozen=True)
class Checkout:
    """The target, the top of the project it lies in — which the answer is about — whether that is on the v11 layout,
    what was found, as a refusal says it, and whether a setting points the clone at a store."""
    target: Path
    top: Path
    is_v11: bool
    found: str
    is_a_store: bool


def who_serves_other_layouts(manifest: Mapping) -> Optional[str]:
    """The command that serves a checkout off the v11 layout; ``None`` for an overlay that names none."""
    return manifest.get("other_layouts", {}).get("served_by")


# ── the question ──────────────────────────────────────────────────────────────


def the_checkout(overlay_dir: Path, target_root: Path, environ: Mapping[str, str]) -> Checkout:
    """What the target is; ``PackageNotImportable`` or ``LayoutUnreadable`` where that cannot be told."""
    _import_the_package(overlay_dir)
    from sessiontracking.roots import work_tree_top
    top = work_tree_top(target_root)
    tracking = _where_it_tracks(top, environ)
    return Checkout(target_root, top, is_v11=is_on_the_v11_layout(tracking), found=_what_is_there(tracking.roots),
                    is_a_store=tracking.is_a_store)


def _where_it_tracks(top: Path, environ: Mapping[str, str]) -> Tracking:
    """The tracking root and its two properties, asked together: a link loop shows when a path is first resolved."""
    from sessiontracking.install.profile import names_an_external_root
    from sessiontracking.roots import FROM_GIT_CONFIG, RootError, resolve_roots
    try:
        roots = resolve_roots(top, environ=environ)
        return Tracking(roots, roots.is_default, names_an_external_root(roots))
    except RootError as exc:
        raise _root_untold(top, str(exc)) from exc
    except UnicodeDecodeError as exc:   # what git prints of the setting is all that is decoded there
        raise _root_untold(top, f"{FROM_GIT_CONFIG}: {_named_by_its_kind(exc)}") from exc
    except (OSError, RuntimeError) as exc:   # git that may not be run; a link loop (Python < 3.13)
        raise _root_untold(top, _named_by_its_kind(exc)) from exc


def is_on_the_v11_layout(tracking: Tracking) -> bool:
    """Whether the package leaves the checkout to this installer: at the default root — a store a setting names aside —
    a schema-1 register; or none, no setting, and a v11 tracking file."""
    roots = tracking.roots
    if not tracking.is_the_default or tracking.is_a_store:
        return False
    if _holds_a_register(roots):
        return _the_register(roots).version == 1
    return roots.source is None and _holds_a_v11_tracking_file(roots.tracking)


def _the_register(roots):
    """Loaded, of either schema: 2 at the default root is the package's to answer for."""
    from sessiontracking.register import RegistryError, load_register
    try:
        return load_register(roots.registry, schemas=(1, 2))
    except RegistryError as exc:
        raise _register_unread(roots, str(exc)) from exc
    except A_DAMAGED_REGISTER_RAISES as exc:
        raise _register_unread(roots, _named_by_its_kind(exc)) from exc


def _holds_a_register(roots) -> bool:
    try:
        return roots.registry.is_file()
    except OSError as exc:   # a folder on the way that may not be searched
        raise _register_unread(roots, _named_by_its_kind(exc)) from exc


def _holds_a_v11_tracking_file(folder: Path) -> bool:
    from sessiontracking.install.tracking import V11_TRACKING_FILES
    return any(os.path.lexists(folder / name) for name in V11_TRACKING_FILES)


def _what_is_there(roots) -> str:
    """Said of the folder that is read: a root a setting names is named, with the setting, for the checkout may hold
    another register that is not."""
    held = _holds_a_register(roots)
    if roots.source is None:
        return f"its register is {roots.registry}" if held else "it holds no register"
    return (f"its tracking root, {roots.tracking} (named by {roots.source}), holds "
            f"{f'the register {roots.registry}' if held else 'no register'}")


def _root_untold(top: Path, reason: str) -> LayoutUnreadable:
    return LayoutUnreadable(top, "its tracking root", f"cannot be told ({reason})")


def _register_unread(roots, reason: str) -> LayoutUnreadable:
    return LayoutUnreadable(roots.project, f"its register {roots.registry}", f"cannot be read ({reason})")


def _named_by_its_kind(exc: Exception) -> str:
    """For what is no refusal of the package's: its words alone may say nothing (a ``KeyError``'s are the key)."""
    return f"{type(exc).__name__}: {exc}"


def _import_the_package(overlay_dir: Path) -> None:
    """The installer's one loader (``actions._load_register_api``) finds it — on the import path, else in the overlay's
    own ``src/``, which it then puts there; what is asked for here is a module an older package lacks."""
    _load_register_api(overlay_dir)
    try:
        import sessiontracking.install.command   # noqa: F401
    except ImportError as exc:
        raise PackageNotImportable(str(exc), _a_copy_from_elsewhere(overlay_dir / "src")) from exc


def _a_copy_from_elsewhere(own_src: Path) -> Optional[Path]:
    """The file ``sessiontracking`` was imported from; ``None`` when nothing was, or when it is the overlay's own."""
    file = getattr(sys.modules.get("sessiontracking"), "__file__", None)
    return None if file is None or Path(file).is_relative_to(own_src) else Path(file)


# ── the commands a sentence names ─────────────────────────────────────────────


def _command_line(top: Path, served_by: str, level: str) -> str:
    """The install every sentence offers, the package's and this module's own, as the package's CLI composes it: the
    level when it is not the default, and the repository, without which the package's sentences name none."""
    at_level = "" if level == USER_LEVEL else f" --level {level}"
    return f"{served_by}{at_level} --repo-root {shlex.quote(str(top))}"


def _takes_the_level(checkout: Checkout, level: str) -> bool:
    """The package places nothing in the repository of a clone that points at a store (``install/command.py``)."""
    return level == USER_LEVEL or not checkout.is_a_store


def _is_in_a_work_tree(top: Path) -> bool:
    """As the package's install asks it. A repository git gives no answer for is one: that command says what to mend."""
    from sessiontracking.install.repository import GitGivesNoAnswer, work_tree_top
    try:
        return work_tree_top(top) is not None
    except GitGivesNoAnswer:
        return True


# ── the package's check, as rows ──────────────────────────────────────────────


def the_packages_check(checkout: Checkout, served_by: str, level: str, environ: Mapping[str, str]) -> Answer:
    """``st-tracking install --check`` in this process: exit 0 when it answers ``checked``, 1 for all else."""
    from sessiontracking.install.command import CHECK, CHECKED, Options, run
    install = _command_line(checkout.top, served_by, level)
    options = Options(mode=CHECK, level=level, repo_root=checkout.top, command=f"{install} --check",
                      install_command=install)
    checker = _who_answers(checkout, served_by)
    try:
        answer, _ = run(options, environ, ask=None)
    except Exception as exc:   # every refusal of the package is raised
        return Answer((_refused_by_the_package(exc, _at_user_level_instead(exc, checkout, served_by)),), 1, checker)
    return Answer(_rows_of(answer), 0 if answer["status"] == CHECKED else 1, checker)


def _who_answers(checkout: Checkout, served_by: str) -> str:
    of_the_top = "" if checkout.target == checkout.top else f" of {checkout.top}, which the target lies below"
    return f"{served_by} --check{of_the_top} (this checkout is not on the v11 layout)"


def _at_user_level_instead(exc: Exception, checkout: Checkout, served_by: str) -> str:
    """The check that works where the package refused the LEVEL: that refusal names no command. Its kind is
    ``UsageError``, raised for one thing more a check asked from here can meet: no work tree, where none works."""
    from sessiontracking.install.command import UsageError
    if not isinstance(exc, UsageError) or not _is_in_a_work_tree(checkout.top):
        return ""
    return f" Here that is `{_command_line(checkout.top, served_by, USER_LEVEL)} --check`."


def _refused_by_the_package(exc: Exception, instead: str) -> Row:
    """The status and the reason as the package's CLI words them: a defect of the package's is named by its kind."""
    from sessiontracking.install.command import status_of
    status, _ = status_of(exc)
    reason = str(exc) if status != "internal_tool_bug" else f"{_named_by_its_kind(exc)} — report this"
    return Row("REFUSED", status, f"{reason}{instead}")


def _rows_of(answer: Mapping) -> tuple[Row, ...]:
    """The whole answer: the harnesses checked, each placement, the register, what is warned of, what to do next."""
    return (*(Row("HARNESS", harness["name"], harness["why"]) for harness in answer["harnesses"]),
            *placement_rows(answer["placements"]),
            *_register_rows(answer["register"]),
            *(Row("WARN", "st-tracking", warning) for warning in answer["warnings"]),
            Row("INFO", "next", answer["next"]))


def placement_rows(placements: Iterable[Mapping]) -> tuple[Row, ...]:
    """One row per placement; a state not known here keeps its own name, so it never reads as SAME."""
    from sessiontracking.install.steps import DIFFERS, MISSING, SAME
    tags = {SAME: "SAME", DIFFERS: "DIFF", MISSING: "MISSING"}
    return tuple(Row(tags.get(placed["state"], placed["state"].upper()), placed["path"], placed["kind"])
                 for placed in placements)


def _register_rows(register: Optional[Mapping]) -> tuple[Row, ...]:
    """The contract: held, or each role that does not resolve — and what the package says of it. Not held with no role
    asked (a store that cannot be used), what it says is why. With no register, ``next`` says that none was checked."""
    if register is None:
        return ()
    path, roles = register["path"], register["roles"]
    held = (Row("SAME", path, f"{len(roles)}/{len(roles)} register roles resolve"),) if register["holds"] else ()
    said = "INFO" if register["holds"] or roles else "BROKEN"
    return (*held, *(_unresolved(role) for role in roles if not role["resolves"]),
            *(Row(said, path, sentence) for sentence in register["sentences"]))


def _unresolved(role: Mapping) -> Row:
    name = role["role"] + (f"@{role['arc']}" if role["arc"] else "")
    return Row("BROKEN", name, f"does not resolve: {role['why']}")   # `why` names the file


# ── the refusals ──────────────────────────────────────────────────────────────


def the_refusal(checkout: Checkout, served_by: str, level: str) -> Answer:
    """An install, a dry run, a stage or a staged plan, off the v11 layout."""
    return _nothing_written(checkout.target, checkout.top, checkout.found, _the_way_on(checkout, served_by, level))


def _the_way_on(checkout: Checkout, served_by: str, level: str) -> str:
    """What the user does instead: a command that works in this checkout, or what has to come before it."""
    if not _is_in_a_work_tree(checkout.top):
        return (f"It is in no git work tree, and session-tracking tracks a git repository: first make it one with "
                f"`git init {shlex.quote(str(checkout.top))}`, then run this again for the command that installs it.")
    if not _takes_the_level(checkout, level):
        return (f"--install-level {level} places the skills in the repository, which is never written where the "
                f"tracking root is a store; at user level it is installed by "
                f"`{_command_line(checkout.top, served_by, USER_LEVEL)}`")
    return _installed_by(_command_line(checkout.top, served_by, level))


def _installed_by(command: str) -> str:
    return f"A checkout that is not on it is installed by `{command}`"


def the_refusal_of_a_layout_that_cannot_be_read(unread: LayoutUnreadable, target_root: Path) -> Answer:
    """The same where the question failed: no command serves the checkout before what it could not read is mended."""
    return _nothing_written(target_root, unread.top, str(unread), MEND_IT)


def nothing_verified_where_unreadable(unread: LayoutUnreadable, target_root: Path) -> Answer:
    """``--verify`` where the question failed: one row, in the refusal's words, and it gates."""
    said = "; ".join((unread.why, *_where_the_target_lies(target_root, unread.top), "nothing was verified"))
    return Answer((Row("BROKEN", unread.what, f"{said}. {MEND_IT}"),), 1)


def the_refusal_without_the_package(missing: PackageNotImportable, target_root: Path, served_by: str,
                                    level: str) -> Answer:
    """The same where the layout cannot be asked: nothing is written on a guess. Which folder is the top is not known
    either, so the target is named."""
    found = f"its layout cannot be told, for {_not_importable(missing)}"
    way_on = _past_the_older_copy(missing) or _installed_by(_command_line(target_root, served_by, level))
    return _nothing_written(target_root, target_root, found, way_on)


def nothing_verified(missing: PackageNotImportable, overlay_name: str) -> Answer:
    """``--verify`` where the layout cannot be asked: one row, and it gates (AB-D42 (7))."""
    said, way_on = f"nothing was verified: {_not_importable(missing)}", _past_the_older_copy(missing)
    return Answer((Row("BROKEN", overlay_name, f"{said}. {way_on}" if way_on else said),), 1)


def _nothing_written(target: Path, top: Path, found: str, way_on: str) -> Answer:
    said = "; ".join((*_where_the_target_lies(target, top), found, f"{V11_ONLY}, and wrote nothing"))
    return Answer((Row("REFUSED", str(top), f"{said}. {way_on}"),), 1)


def _where_the_target_lies(target: Path, top: Path) -> tuple[str, ...]:
    """Said whenever the two differ: the engine reads the top alone, so the answer is not about the target."""
    return () if target == top else (f"the target {target} lies below {top}",)


def _not_importable(missing: PackageNotImportable) -> str:
    said = f"the session-tracking package cannot be imported ({missing})"
    return said if missing.came_from is None else \
        f"{said}: an older copy, {missing.came_from}, came first on the import path, before this overlay's own src/"


def _past_the_older_copy(missing: PackageNotImportable) -> str:
    """What to do where an older copy came first, else nothing: the package's command is no way past it, for in a v11
    repository that one sends the reader back here."""
    return "" if missing.came_from is None else "Take that copy off the import path and run again."
