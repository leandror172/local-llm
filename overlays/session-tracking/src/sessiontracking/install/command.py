"""``st-tracking install`` — the rules block, the skills and, for a new in-repo repository, its ``.tracking/``
(session-arcs steps 4.1 and 4.6; ARC-D4, ARC-D14, ARC-D15, AB-D34).

``st-tracking install [--profile in-repo|zero-footprint] [--harness NAMES] [--level user|project]
[--check | --dry-run] [--repo-root PATH]``. Every run asks, in this order, and refuses before the first change:
the harnesses ``--harness`` names (an unknown name is a usage error, so it is refused first); the project (the top
of the work tree ``--repo-root`` or the folder names, git asked — ``repository.work_tree_top``: none where no
``.git`` lies at or above it, a refusal where one does and git gives no answer); its roots
(``roots.resolve_roots``); the profile (``profile.decide_profile``); the level (``project`` is in-repo's alone);
what the checkout's tracking is (``tracking``: a register it does not serve, a setting naming a folder of the
repository that holds no register, v11 files, a foreign ``.tracking/``, another branch of the clone that holds a
register); the harnesses (``choose``: those recorded are asked of ``reads``); the rules files each harness reads
and which of them get the block (``reads.rules_plan``: R2 — after an install no harness it was about reads an OLD
block, and ``same`` is true of what the harness READS); every placement (``placements.placements``) — none of
zero-footprint's in the repository (``profile``); what git ignores of them (``repository.ignoring_rules``: a new
``.tracking/`` git would ignore, or its ``handoff/``, is refused); then each placement's step (``steps.plan_step``,
which reads its file). An install then
writes the steps in order — the register last — and undoes nothing: a step that fails says what exists, and the
same command completes it. It commits nothing in the project. ``--dry-run`` answers the steps and writes nothing;
``--check`` answers each placement's state and the register's contract (``check``), and writes nothing.

Output: ONE JSON object on stdout; a question to the user goes to stderr, and only when stdin and stderr are both
a terminal. Every answer of a run that got as far as its plan carries ``status``, ``project`` (the top it took, or
``null``), ``profile`` (its name, ``why`` — named or found — and what was ``found``), ``level``, ``harnesses`` (each
with its ``why``: named, recorded, found, asked), ``placements`` (each with ``kind``, ``path``, ``harnesses`` and
its ``action`` or ``state``; ``backup`` for a replaced skill; ``written_at`` for a file written through a link
outside the profile's ground), ``warnings`` (``reads``, ``notices``) and ``next``; a check adds ``register``. Every
refusal is ``status`` + ``reason``. ``next`` is asked of git (R3, ``repository``): the files the install places,
and those a harness reads them through, that git says are not committed, whichever run wrote them — the files of a
new ``.tracking/`` only while its register is not committed (after that they are the user's work in progress) —
and a ``git -C <top> add …`` that works from any folder. Every install command a sentence prints names the
repository the run found, ``--repo-root <top>`` (a ``--repo-root`` given is kept as given), so it too works from any
folder (check 4.1-5 D-1); a run outside any repository names none (``_naming_the_repository``).

====  ==================  ===========================================================================
exit  status              meaning
====  ==================  ===========================================================================
0     ``installed``       every placement written or already in place
0     ``dry_run``         what an install would do; nothing written
0     ``checked``         every placement the same and the register's contract holds
1     ``differs``         a check: a placement differs or is missing, or the contract does not hold
1     ``profile_error``   the profile given contradicts what was found, or would write in the repository
1     ``layout_error``    the checkout's tracking is not what this command serves
1     ``rules_error``     a rules file it will not edit (not UTF-8, a broken or doubled block, a marker inside code,
                          a block of a later version than this package writes)
1     ``folder_error``    a path that should be a folder is a file, or the reverse; a file in the way; a symbolic
                          link loop on the way to a placement
1     ``read_error``      a file the install must read before writing cannot be read; nothing written
1     ``failed``          a write failed after the install began; nothing undone — run it again
1     ``internal_tool_bug``  anything this package did not foresee, a missing asset among them: report it
2     ``error``           usage, an unknown harness, ``--level project`` with zero-footprint, git giving no
                          answer where a ``.git`` lies
2     ``no_harness``      no harness named, recorded or the only one found, and none could be asked
====  ==================  ===========================================================================
"""

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from sessiontracking.install.assets import AssetMissing, asset_bytes
from sessiontracking.install.check import register_contract
from sessiontracking.install.choose import (
    Chosen, NoHarnessChosen, UnknownHarness, choose, named_harnesses, program_paths,
)
from sessiontracking.install.harnesses import configured_folders
from sessiontracking.install.notices import notices, written_outside
from sessiontracking.install.placements import (
    IGNORE, IN_REPO, PROJECT, REGISTER, RULES, RULES_ASSET, SKILL, USER, Folders, Placement, placements,
    tracking_folder_files,
)
from sessiontracking.install.profile import (
    INSTALL_COMMAND, Profile, ProfileRefusal, decide_profile, names_an_external_root, refuse_a_home_placement_in_the_repository,
    refuse_an_in_repo_default_beside_a_home_block, takes_in_repo_by_default,
)
from sessiontracking.install.reads import (
    LinkLoop, UnreadableFile, home_files_holding_the_block, link_loop, records_the_block, rules_plan,
)
from sessiontracking.install.repository import (
    GitGivesNoAnswer, committed, ignoring_rules, uncommitted, uncommitted_links, work_tree_top,
)
from sessiontracking.install.rules import RulesRefusal
from sessiontracking.install.steps import SAME, Step, StepRefusal, plan_step, write_step
from sessiontracking.install.tracking import (
    LayoutRefusal, ignore_bytes, new_tracking_folder, refuse_a_named_root_with_no_register,
    refuse_a_register_it_does_not_serve, refuse_a_register_on_another_branch, refuse_an_ignored_tracking_folder,
)
from sessiontracking.register.schema import Register
from sessiontracking.roots import (
    NotInAWorkTree, RootError, Roots, TRACKING_DIRNAME, folder_identity, relative_parts, resolve_roots, same_folder,
    unread_register_warnings,
)
from sessiontracking.store.usable import store_finding
from sessiontracking.store.starter import StarterMissing, starter_files

INSTALL, CHECK, DRY_RUN = "install", "check", "dry_run"
INSTALLED, CHECKED, DIFFERS = "installed", "checked", "differs"


class UsageError(Exception):
    """An option the profile does not take."""


class InstallFailed(Exception):
    """A write failed after the install began; the message says what exists now."""


@dataclass(frozen=True)
class Options:
    profile: Optional[str] = None
    harness: Optional[str] = None
    level: str = USER
    mode: str = INSTALL
    repo_root: Optional[Path] = None
    #: The command line the sentences of ``no_harness`` repeat, ``--harness`` aside.
    command: str = INSTALL_COMMAND
    #: The same, its mode (``--check``, ``--dry-run``) aside: what a ``differs`` check names (N12).
    install_command: str = INSTALL_COMMAND


@dataclass(frozen=True)
class Plan:
    """Everything an install, a dry run or a check rests on — read, never written."""
    profile: Profile
    level: str
    chosen: Chosen
    roots: Optional[Roots]
    project: Optional[Path]
    steps: Tuple[Step, ...]
    #: What the run says: git ignoring a placed file, a store that cannot be used, a second register in the
    #: checkout, then what ``reads`` and ``notices`` say of what each harness reads.
    warnings: Tuple[str, ...] = ()
    #: The files in the repository a harness reads the rules through (``reads.RulesPlan.read_through``).
    read_through: Tuple[Path, ...] = ()
    #: The folders the placements hang off — the ground a written file is asked of.
    folders: Optional[Folders] = None


@dataclass(frozen=True)
class Checkout:
    """What the run found of the checkout: the project (``None`` outside any repository), its roots, the profile and
    — in-repo — the ``.tracking/`` it creates, or the register the checkout holds."""
    project: Optional[Path]
    roots: Optional[Roots]
    profile: Profile
    new_tracking: Optional[Path] = None
    register: Optional[Register] = None


def run(options: Options, environ: Mapping[str, str] = os.environ, ask: Optional[Callable[[str], str]] = None,
        start: Optional[Path] = None) -> Tuple[Dict, int]:
    """``st-tracking install``: the plan (every refusal), then the mode's answer and its exit code."""
    planned = plan(options, environ, ask, start or Path.cwd())
    if options.mode == CHECK:
        return checked(planned, _as_given(replace(options, command=options.install_command), planned.project))
    if options.mode == DRY_RUN:
        return _answer(planned, DRY_RUN, "action", "Nothing was written: run without --dry-run to install."), 0
    return installed(planned), 0


# ---- the plan --------------------------------------------------------------------------------------------------

def plan(options: Options, environ: Mapping[str, str], ask, start: Path) -> Plan:
    """What the run rests on — see the module doc — or the refusal; it reads only."""
    named = named_harnesses(options.harness)
    checkout = the_checkout(options, environ, start)
    folders = Folders(_home(environ), configured_folders(environ), checkout.project, checkout.new_tracking)
    profile = checkout.profile.name
    chosen = choose(named, lambda harness: records_the_block(harness, profile, folders), program_paths(environ), ask,
                    _naming_the_repository(options, checkout.project))
    rules = _the_rules_plan(chosen, profile, folders, options.mode)
    every = placements(profile, chosen.harnesses, options.level, folders, rules.placements, identity=_identity_or_loop)
    refuse_a_home_placement_in_the_repository(checkout.profile, [p.path for p in every], checkout.project,
                                              folders.configured)
    ignored = _what_git_ignores_of_a_tracking_folder_it_takes(every, folders)
    steps = tuple(plan_step(placement, _wanted(placement)) for placement in every)
    said = rules.warnings + _notices_of(steps, chosen, profile, options, folders)
    return Plan(checkout.profile, options.level, chosen, checkout.roots, checkout.project, steps,
                _the_runs_warnings(checkout, ignored) + said, rules.read_through, folders)


def the_checkout(options: Options, environ: Mapping[str, str], start: Path) -> Checkout:
    """The project, its roots, the profile and the level's refusal, then what the checkout's tracking is (module doc)."""
    project = work_tree_top(options.repo_root or start)
    _refuse_a_repo_root_in_no_repository(options.repo_root, project)
    roots = resolve_roots(project, environ=environ) if project is not None else None
    holds = roots is not None and roots.registry.is_file()
    profile = _the_profile(options, environ, roots, holds, project)
    refuse_a_named_root_with_no_register(roots, holds)
    if profile.name != IN_REPO:
        return Checkout(project, roots, profile)
    if holds:
        return Checkout(project, roots, profile, register=refuse_a_register_it_does_not_serve(roots))
    new_tracking = new_tracking_folder(project)
    refuse_a_register_on_another_branch(project)
    return Checkout(project, roots, profile, new_tracking=new_tracking)


def _the_profile(options: Options, environ: Mapping[str, str], roots: Optional[Roots], holds: bool,
                 project: Optional[Path]) -> Profile:
    """The profile (``profile.decide_profile``), and the refusals it alone decides: a level it does not take; an
    in-repo default beside a block at home (N7)."""
    profile = decide_profile(options.profile, roots, holds)
    _refuse_a_level_the_profile_does_not_take(profile, options.level)
    if takes_in_repo_by_default(profile, roots, holds):
        refuse_an_in_repo_default_beside_a_home_block(_blocks_at_home(environ, project), _as_given(options, project),
                                                      project)
    return profile


def _notices_of(steps: Sequence[Step], chosen: Chosen, profile: str, options: Options, folders: Folders) \
        -> Tuple[str, ...]:
    """What ``notices`` says of the steps the mode speaks of (``_said_of``)."""
    return notices(_said_of(steps, options.mode), chosen.harnesses, profile, options.level, folders, _rules_text())


def _identity_or_loop(path: Path) -> tuple:
    """``roots.folder_identity``; a link loop on the way to ``path`` (``Path.resolve`` raises, Python < 3.13) is the
    refusal that names it (N10, check 4.1-4 V13)."""
    try:
        return folder_identity(path)
    except RuntimeError as exc:
        raise link_loop(path) from exc


def _blocks_at_home(environ: Mapping[str, str], project: Path) -> Tuple[Path, ...]:
    """The files at home that hold our block (``reads.home_files_holding_the_block``), for N7's refusal."""
    return home_files_holding_the_block(Folders(_home(environ), configured_folders(environ), project))


def _as_given(options: Options, project: Optional[Path]) -> str:
    """The command as it was given, ``--harness`` included, naming the repository (``_naming_the_repository``) —
    what a sentence offers to run again."""
    harness = f" --harness {shlex.quote(options.harness)}" if options.harness is not None else ""
    return f"{_naming_the_repository(options, project)}{harness}"


def _naming_the_repository(options: Options, project: Optional[Path]) -> str:
    """``options.command`` with ``--repo-root <top>``, quoted, right after the command's name — a printed command
    works from any folder (D-1) — unless a ``--repo-root`` was given (kept as given) or there is no repository."""
    if options.repo_root is not None or project is None:
        return options.command
    return options.command.replace(INSTALL_COMMAND, f"{INSTALL_COMMAND} --repo-root {shlex.quote(str(project))}", 1)


def _what_git_ignores_of_a_tracking_folder_it_takes(every: Sequence[Placement], folders: Folders) -> Dict[Path, str]:
    """``_what_git_ignores``, once a new ``.tracking/`` it would hide is refused (``tracking``)."""
    ignored = _what_git_ignores(every, folders)
    refuse_an_ignored_tracking_folder(folders.new_tracking, ignored)
    return ignored


def _what_git_ignores(every: Sequence[Placement], folders: Folders) -> Dict[Path, str]:
    """The placements in the repository that git ignores, each with the rule that does (``repository.ignoring_rules``).
    A new ``.tracking/`` is asked as its FOLDERS — ``.tracking/`` and ``.tracking/handoff/``: a rule on the second
    hides the register — and its files are not asked: its own ``.gitignore``, which takes them back, is not there
    yet."""
    if folders.project is None:
        return {}
    new = folders.new_tracking
    asked = {_name_below(p.path, folders.project): p.path for p in every
             if _in(p.path, folders.project) and not (new is not None and _in(p.path, new))}
    asked.update({f"{_name_below(folder, folders.project)}/": folder for folder in _new_tracking_folders(new)})
    return {asked[name]: rule for name, rule in ignoring_rules(folders.project, list(asked)).items()}


def _new_tracking_folders(new: Optional[Path]) -> List[Path]:
    """The folders of a new ``.tracking/``: itself, and each that holds one of its files."""
    if new is None:
        return []
    return list({str(p.path.parent): p.path.parent for p in tracking_folder_files(new)}.values())


def _the_rules_plan(chosen: Chosen, profile: str, folders: Folders, mode: str):
    """``reads.rules_plan`` for the harnesses chosen — what is said, of the disk for a check."""
    return rules_plan(chosen.harnesses, profile, folders, _rules_text(), as_found=mode == CHECK)


def _rules_text() -> str:
    """The package's rules text, the block's body."""
    return asset_bytes(RULES_ASSET).decode("utf-8")


def _said_of(steps: Sequence[Step], mode: str) -> Tuple[Step, ...]:
    """The steps what is said speaks of: a check, of what is there — its placements that are the same."""
    return tuple(step for step in steps if mode != CHECK or step.state == SAME)


def _the_runs_warnings(checkout: Checkout, ignored: Mapping[Path, str]) -> Tuple[str, ...]:
    """Git ignoring a placed file; the store check's own sentence for an external root that cannot be used (the
    install still writes the home files); AB-D33 (1)'s line for a checkout that holds two registers."""
    finding = store_finding(checkout.roots) if checkout.roots is not None and names_an_external_root(checkout.roots) \
        else None
    two = unread_register_warnings(checkout.roots, checkout.register) if checkout.register is not None else ()
    return (*(_ignored_warning(path, rule) for path, rule in ignored.items()),
            *((finding.reason,) if finding is not None else ()), *two)


def _ignored_warning(path: Path, rule: str) -> str:
    return (f"git ignores {path} ({rule}): it is installed, and left out of the commit `next` asks for — another "
            f"clone will not have it.")


def _refuse_a_repo_root_in_no_repository(repo_root: Optional[Path], project: Optional[Path]) -> None:
    """A ``--repo-root`` names a repository: one in no work tree (or not there) is a mistake, not zero-footprint."""
    if repo_root is not None and project is None:
        raise UsageError(f"--repo-root {repo_root} is not inside a git work tree. Name a repository, or run outside "
                         f"any repository with no --repo-root for the zero-footprint profile.")


def _home(environ: Mapping[str, str]) -> Path:
    return Path(environ["HOME"]) if environ.get("HOME") else Path.home()


def _refuse_a_level_the_profile_does_not_take(profile: Profile, level: str) -> None:
    if level == PROJECT and profile.name != IN_REPO:
        raise UsageError(f"--level project places the skills in the repository, which the {profile.name} profile "
                         f"never writes ({profile.found}). Run with --level user, the default.")


def _wanted(placement: Placement) -> bytes:
    """The bytes the placement's asset holds (for a rules file, the rules text)."""
    if placement.kind == IGNORE:
        return ignore_bytes()
    if placement.kind in (RULES, SKILL):
        return asset_bytes(placement.asset)
    return starter_files()[placement.asset.split("/", 1)[1]]


# ---- the answers -----------------------------------------------------------------------------------------------

def installed(planned: Plan) -> Dict:
    """Write every step in order — the register last — and answer what was done."""
    done: List[Step] = []
    try:
        for step in planned.steps:
            write_step(step)
            done.append(step)
    except OSError as exc:
        raise InstallFailed(_what_exists_now(planned, done, exc)) from exc
    return _answer(planned, INSTALLED, "action", _what_to_do_next(planned))


def checked(planned: Plan, mend: str = INSTALL_COMMAND) -> Tuple[Dict, int]:
    """Each placement's state, then the register's contract; exit 0 only when all is the same and it holds. ``mend``
    is the command that puts the placements in place: the check's own, its mode aside."""
    contract = register_contract(planned.roots) if _a_register_is_owed(planned) else None
    same = all(step.state == SAME for step in planned.steps)
    holds = contract is None or contract.holds
    answer = _answer(planned, CHECKED if same and holds else DIFFERS, "state", _check_summary(same, contract, mend))
    answer["register"] = _contract_answer(contract)
    return answer, 0 if same and holds else 1


def _a_register_is_owed(planned: Plan) -> bool:
    """A store always owes one (a store that cannot be used, or holds none, is said); an in-repo root when it holds
    one — with none, the new tracking folder's placements already answer ``missing``."""
    roots = planned.roots
    return roots is not None and (names_an_external_root(roots) or roots.registry.is_file())


def _check_summary(same: bool, contract, mend: str) -> str:
    """The check's ``next``: what it found, and — when a placement is not the same — the command that mends it (N12,
    check 4.1-4 V18; a contract that does not hold is the register's to mend, not the install's)."""
    placed = "every placement is the same" if same else "a placement differs or is missing"
    found = "no register to check" if contract is None else \
        f"the register's contract {'holds' if contract.holds else 'does not hold'}"
    return f"{placed}; {found}." + ("" if same else f" `{mend}` puts them in place.")


def _contract_answer(contract) -> Optional[Dict]:
    if contract is None:
        return None
    return {"path": contract.register, "holds": contract.holds, "sentences": list(contract.sentences),
            "roles": [{"role": r.role, "arc": r.arc, "file": r.file, "resolves": r.resolves, "why": r.why}
                      for r in contract.roles]}


def _answer(planned: Plan, status: str, verb: str, next_sentence: str) -> Dict:
    return {"status": status, "project": None if planned.project is None else str(planned.project),
            "profile": {"name": planned.profile.name, "why": planned.profile.why, "found": planned.profile.found},
            "level": planned.level,
            "harnesses": [{"name": h.name, "why": planned.chosen.why} for h in planned.chosen.harnesses],
            "placements": [_placement_answer(step, verb, planned) for step in planned.steps],
            "warnings": list(planned.warnings), "next": next_sentence}


def _placement_answer(step: Step, verb: str, planned: Plan) -> Dict:
    answer = {"kind": step.placement.kind, "path": str(step.placement.path),
              "harnesses": list(step.placement.harnesses), verb: step.action if verb == "action" else step.state}
    if verb == "action" and step.backup is not None:
        answer["backup"] = str(step.backup)
    if written_outside(step, planned.profile.name, planned.folders):
        answer["written_at"] = str(step.at)
    return answer


def _what_to_do_next(planned: Plan) -> str:
    """What the user does now (R3, asked of git): commit the files the install places that git says are not
    committed, whichever run wrote them — by a command that works from any folder. It commits nothing itself. A git
    that gives no answer AFTER the writes is said, not refused: every placement is written (N9, check 4.1-4 V12)."""
    if planned.profile.name != IN_REPO:
        return (f"Nothing was written in the repository: the session rules and the skills are in the home folder."
                f"{_no_store_said(planned)}")
    try:
        return _what_to_commit(planned)
    except GitGivesNoAnswer as exc:
        return (f"Every placement is written; what is left to commit is not known: {exc}. Once git answers, "
                f"`git -C {shlex.quote(str(planned.project))} status` shows it.")


def _no_store_said(planned: Plan) -> str:
    """Zero-footprint in a repository that no setting points at a store (N8, check 4.1-4 V10): nothing tracks it yet,
    and the command that makes a store says so."""
    if planned.project is None or names_an_external_root(planned.roots):
        return ""
    return (f" This clone points at no tracking store, so nothing tracks this repository yet: `st-tracking init "
            f"--external <folder> --repo-root {shlex.quote(str(planned.project))}` makes one and points this clone "
            f"at it.")


def _what_to_commit(planned: Plan) -> str:
    """The in-repo ``next``, asked of git: the files not committed yet, and the command that commits them."""
    left = uncommitted(planned.project, _files_the_install_places(planned))
    links = uncommitted_links(planned.project, _links_on_the_way(planned))
    names = list(dict.fromkeys([_name_below(path, planned.project) for path in left] + links))
    if not names:
        return "Nothing the install places in the repository is left to commit. `st-resume` prints where things stand."
    return (f"Not committed yet, of the files the install places, or that lead a harness to them: {', '.join(names)}. "
            f"Commit them (`git -C "
            f"{shlex.quote(str(planned.project))} add {' '.join(shlex.quote(name) for name in names)}`, then a "
            f"commit): the install commits nothing.{_found_once(planned, left)}{_backups_said(planned)} `st-resume` "
            f"prints where things stand.")


def _files_the_install_places(planned: Plan) -> List[Path]:
    """Every file in the repository the install places — this run's steps, and the files a harness reads them
    through — and the checkout's own ``.tracking/`` files, which an earlier run may have placed, while its register
    is not committed."""
    steps = [step.at for step in planned.steps if _in(step.at, planned.project)]
    through = [path for path in planned.read_through if _in(path, planned.project)]
    tracking = [p.path for p in tracking_folder_files(planned.roots.tracking)] if _a_new_tracking_folder(planned) \
        else []
    return list({folder_identity(path): path for path in through + steps + tracking}.values())


def _links_on_the_way(planned: Plan) -> List[Tuple[str, ...]]:
    """The symbolic links in the repository on the way to a placement — the file's own or a folder's — each as its
    parts spelled below the top (N4): a clone reads the rules only through them, so they are committed too."""
    found = (_link_on_the_way(step.placement.path, planned.project) for step in planned.steps)
    return list(dict.fromkeys(parts for parts in found if parts is not None))


def _link_on_the_way(path: Path, top: Path) -> Optional[Tuple[str, ...]]:
    """The parts of the first symbolic link from ``top`` down to ``path``, the file itself included — by spelling:
    a link's identity is its target's; ``None`` when there is none, or ``path`` is not spelled below ``top``."""
    if not path.is_relative_to(top):
        return None
    parts = path.relative_to(top).parts
    return next((parts[:n] for n in range(1, len(parts) + 1) if top.joinpath(*parts[:n]).is_symlink()), None)


def _a_new_tracking_folder(planned: Plan) -> bool:
    """Whether the checkout's tracking root is its own ``.tracking/``, found by no setting, and its register is not
    committed yet (H11 (a))."""
    roots = planned.roots
    return (roots is not None and roots.source is None and same_folder(roots.tracking, planned.project / TRACKING_DIRNAME)
            and not committed(planned.project, roots.registry))


def _found_once(planned: Plan, left: Sequence[Path]) -> str:
    """Said while the register is not committed: another work tree finds ``.tracking/`` only once it is."""
    registers = [p.path for p in tracking_folder_files(planned.project / TRACKING_DIRNAME) if p.kind == REGISTER]
    if not any(same_folder(path, registers[0]) for path in left):
        return ""
    return f" Another work tree of this clone finds {TRACKING_DIRNAME}/ only once its register is committed."


def _backups_said(planned: Plan) -> str:
    """Each backup this run kept in the repository, named as one not to commit."""
    kept = [_name_below(step.backup, planned.project) for step in planned.steps
            if step.backup is not None and _in(step.backup, planned.project)]
    return "".join(f" {name} keeps what was there before: it is not one to commit." for name in kept)


def _name_below(path: Path, top: Path) -> str:
    """``path`` as named from the top of the repository, ``/`` between its parts."""
    return "/".join(relative_parts(path, top))


def _in(path: Path, folder: Path) -> bool:
    return relative_parts(path, folder) is not None


def _what_exists_now(planned: Plan, done: Sequence[Step], exc: BaseException) -> str:
    written = [str(step.at) for step in done if step.data is not None] + _backup_made(planned.steps[len(done)])
    rest = [str(step.at) for step in planned.steps[len(done):] if step.data is not None]
    return (f"{exc} Nothing was undone. Written: {', '.join(written) or 'nothing'}; not written: "
            f"{', '.join(rest)}. Run the same command again to complete it once the cause is fixed.")


def _backup_made(failed: Step) -> List[str]:
    """The backup the failed step made before it failed — free when it was planned, so there now only if made by it
    (review 4.1-2 A6) — as the failure names it."""
    if failed.backup is None or not os.path.lexists(failed.backup):
        return []
    return [f"{failed.backup} (what {failed.at} held)"]


# ---- how each refusal is answered ------------------------------------------------------------------------------

_STATUSES = (
    ((UsageError, UnknownHarness, NotInAWorkTree, GitGivesNoAnswer), "error", 2),
    ((NoHarnessChosen,), "no_harness", 2),
    ((ProfileRefusal,), "profile_error", 1),
    ((LayoutRefusal, RootError), "layout_error", 1),
    ((RulesRefusal,), "rules_error", 1),
    ((StepRefusal, LinkLoop), "folder_error", 1),
    ((UnreadableFile,), "read_error", 1),
    ((InstallFailed, OSError), "failed", 1),
    ((AssetMissing, StarterMissing), "internal_tool_bug", 1),
)


def status_of(exc: BaseException) -> Tuple[str, int]:
    """The JSON status and exit code a refusal or failure is answered with."""
    for kinds, status, code in _STATUSES:
        if isinstance(exc, kinds):
            return status, code
    return "internal_tool_bug", 1
