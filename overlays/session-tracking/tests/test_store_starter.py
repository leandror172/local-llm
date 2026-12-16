"""The starter: what `st-tracking init --external` seeds into a store it CREATES (row 4.7; AB-D7, AB-D33 (4)),
and the git steps of `st-resume` with no shell (T-183).

The package holds a schema-2 starter under `src/sessiontracking/assets/starter/` — `handoff/registry.yaml`,
`resume.yaml`, `context.md`, `tasks.md` (`store/starter.py`). init writes them beside `.gitignore` in a new store's
first commit, byte for byte; never into a store it adopts, never under `--fresh-history`; and an interrupted
creation is finished by the same command, while an unborn store holding anything else is refused as before.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- the starter satisfies its own register — a state → verdict family over the package's folder, no git: builder
  nouns (`THE_STARTER`, `a_starter_altered`) and ONE verdict predicate, `what_fails`, parametrized over the
  claims, each claim with an altered starter that must fail it;
- a new store works at once, an interrupted creation, a project path holding a space — stories that vary a
  SEQUENCE of commands: `given_ / when_ / then_`;
- never into a store init adopts or into a fresh history — a state → verdict family: four builders of a store,
  one verdict;
- a starter path git's status does not list, in an interrupted creation — a state → verdict family: two builders,
  the refusal's one verdict (`then_init_refused_naming`);
- a package that holds a stray file or lacks one — structural one-offs on a COPY of the package, imperative;
- schema 1 in-repo (T-183) — in-process, on `resume.steps.Context`, as `tests/test_resume_steps.py` builds it.

Every command runs through the real launchers (`conftest.st_engine`) with HOME and LOCALAPPDATA inside `tmp_path`;
every world is built in the test's body, never in a fixture, and a helper FAILS, it never ERRORS: the mutation tool
reads FAILED lines only and copies one test file plus conftest.py, so the vocabulary lives here.
"""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

import sessiontracking
from sessiontracking.arc import ArcMeta
from sessiontracking.arcs.scaffold import scaffold_arc
from sessiontracking.register.locator import LocatorError, locate
from sessiontracking.register.registry_io import load_register
from sessiontracking.resume.config import Step, load_resume_config
from sessiontracking.resume.counts import open_task_count
from sessiontracking.resume.steps import Context, render

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants ---------------------------------------------------------------------------------

#: The starter as the package holds it — the folder the family reads, and the one a copy alters.
THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
#: The starter's files in the order init names them, and what a new store's first commit holds. Spelled here: the
#: package's own list is what one claim checks (`_the_folder_holds_exactly_the_list`), and the engine before the row
#: has no such module, so the file must import without it.
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
SEEDED_TREE = sorted([".gitignore", *STARTER])
IGNORE = "!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
#: An arc of the stories, and its key (the fixtures' keys are ZA to ZF).
ALPHA, ZA = "alpha", "ZA"
#: The interior of an empty block, as `--region` prints its base.
EMPTY_BASE = "base: e3b0c44298fc1c14\n"
NO_ARC = None

# What init says next (4.4), in its own words.
STARTS_WITH = ("The store starts with handoff/registry.yaml, resume.yaml, context.md and tasks.md. `st-resume` "
               "prints where things stand; `st-arc start <name> --key <KEY>` opens a line of work. The files are "
               "yours to change; commit what you change by hand, since a handoff refuses to write into a file that has "
               "uncommitted changes.")
HOLDS_A_REGISTER = "The store holds a register, `{registry}`; init did not change it."
HOLDS_NO_REGISTER = ("The store holds no register: this clone's st-* commands find none at `{registry}`. init puts "
                     "the starter files only into a store it creates; this one needs a schema-2 register and a "
                     "resume.yaml of its own.")
# The refusal of an unborn store that holds more than init's own files, and a package's defect.
HOLDS_MORE = ("has no commit yet and holds files besides its .gitignore and init's own starter files as the package "
              "ships them")
LACKS_A_FILE = "the installed session-tracking package lacks its starter file"

#: What `st-resume` prints in a store init has just made, for a project with one commit — dates and ids masked.
FRESH_SUMMARY = """\
==== SESSION RESUME - <DATE> ====

== Status (shared) ==
(nothing yet - a handoff writes it: role current-status)

== Last session ==
(no session yet)

== Open arcs ==
(no open arc - `st-arc start <name> --key <KEY>` opens one)

== Recent commits ==
<SHA> init

0 open task(s) in the shared list (tasks.md)
"""


# ---- the vocabulary: the structural family (no git) -------------------------------------------------------------

def a_starter_altered(tmp_path: Path, name: str, old: str, new: str) -> Path:
    """A copy of THE_STARTER in which ``old`` becomes ``new`` in the file ``name`` — the file is created holding
    ``new`` when the starter has none of that name, and ``old`` must then be empty. The copy's folder."""
    copy = tmp_path / "starter"
    shutil.copytree(THE_STARTER, copy)
    path = copy / name
    text = path.read_bytes().decode("utf-8") if path.exists() else ""
    assert old in text, f"{old!r} is not in the starter's {name}: the alteration says nothing"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.replace(old, new, 1).encode("utf-8") if old else (text + new).encode("utf-8"))
    return copy


def _register_of(folder: Path):
    return load_register(folder / "handoff" / "registry.yaml", schemas=(2,))


def _text_of(folder: Path, name: str) -> str:
    return (folder / name).read_bytes().decode("utf-8")


def _is_located(folder: Path, spec: dict) -> bool:
    """Whether a shared role finds its region in the starter's own file. A checklist cannot be located while it
    holds no task: its proof is its file."""
    try:
        if spec["locator"]["type"] == "checklist":
            return (folder / spec["file"]).is_file()
        locate(dict(spec), _text_of(folder, spec["file"]))
        return True
    except (LocatorError, OSError):
        return False


def _every_shared_role_is_located(folder: Path) -> str:
    unlocated = [f"{name} ({spec['file']})" for name, spec in _register_of(folder).items()
                 if spec["scope"] == "shared" and not _is_located(folder, spec)]
    return f"not located: {', '.join(unlocated)}" if unlocated else ""


def _loads_as_schema_2(folder: Path) -> str:
    _register_of(folder)   # raises when it does not
    return ""


def _the_scaffold_proves_the_arc_roles(folder: Path) -> str:
    scaffold_arc(_register_of(folder), ALPHA, ArcMeta(key=ZA, status="open", branch=ALPHA, created=date(2026, 1, 1)))
    return ""   # scaffold_arc proves every arc role against the files it writes, and raises when one fails


def _every_role_a_step_names_exists(folder: Path) -> str:
    roles = {name for name, _spec in _register_of(folder).items()}
    unknown = [step.role for step in load_resume_config(folder / "resume.yaml").steps if step.role not in (None, *roles)]
    return f"resume.yaml names roles the register lacks: {', '.join(unknown)}" if unknown else ""


def _no_step_is_a_run(folder: Path) -> str:
    runs = [step.command for step in load_resume_config(folder / "resume.yaml").steps if step.kind == "run"]
    return f"run steps: {runs}" if runs else ""


def _every_file_is_ascii_with_lf_ends(folder: Path) -> str:
    def plain(data: bytes) -> bool:
        return data.isascii() and b"\r" not in data and data.endswith(b"\n")
    odd = [name for name in STARTER if not plain((folder / name).read_bytes())]
    return f"not ASCII with LF ends: {', '.join(odd)}" if odd else ""


def _no_file_holds_an_open_task_line(folder: Path) -> str:
    holding = [name for name in STARTER if open_task_count(_text_of(folder, name))]
    return f"an open task line in: {', '.join(holding)}" if holding else ""


def _the_folder_holds_exactly_the_list(folder: Path) -> str:
    from sessiontracking.store.starter import STARTER_FILES   # the list the package seeds from
    files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())
    listed = sorted(STARTER_FILES)
    return "" if files == listed == sorted(STARTER) else f"the folder holds {files}, the list names {listed}"


#: Each claim the starter makes about itself, by name.
CLAIMS = {
    "loads-as-schema-2": _loads_as_schema_2,
    "every-shared-role-is-located": _every_shared_role_is_located,
    "the-scaffold-proves-the-arc-roles": _the_scaffold_proves_the_arc_roles,
    "every-role-a-step-names-exists": _every_role_a_step_names_exists,
    "no-step-is-a-run": _no_step_is_a_run,
    "every-file-is-ascii-with-lf-ends": _every_file_is_ascii_with_lf_ends,
    "no-file-holds-an-open-task-line": _no_file_holds_an_open_task_line,
    "the-folder-holds-exactly-the-list": _the_folder_holds_exactly_the_list,
}
#: For each claim, the alterations of the starter that must fail it: (claim, file, old text, new text).
ALTERATIONS = [
    pytest.param("loads-as-schema-2", "handoff/registry.yaml", "version: 2", "version: 1", id="schema-1"),
    pytest.param("every-shared-role-is-located", "context.md", "<!-- ref:user-prefs -->\n", "", id="a-block-gone"),
    pytest.param("the-scaffold-proves-the-arc-roles", "handoff/registry.yaml", "{type: ref_block, key: status}",
                 "{type: field, label: Status}", id="an-arc-role-located-by-a-field"),
    pytest.param("every-role-a-step-names-exists", "resume.yaml", "role: user-prefs", "role: preferences",
                 id="a-role-the-register-lacks"),
    pytest.param("no-step-is-a-run", "resume.yaml", "", "\n  - kind: run\n    command: ls\n", id="a-run-step"),
    pytest.param("every-file-is-ascii-with-lf-ends", "context.md", "# Shared context\n", "# Shared context\r\n",
                 id="a-crlf"),
    pytest.param("every-file-is-ascii-with-lf-ends", "tasks.md", "# Tasks", "# Tâches", id="not-ascii"),
    pytest.param("no-file-holds-an-open-task-line", "tasks.md", "<!-- ref:backlog -->\n",
                 "<!-- ref:backlog -->\n- [ ] T-1 a task\n", id="an-open-task"),
    pytest.param("the-folder-holds-exactly-the-list", "notes.md", "", "a stray file\n", id="a-stray-file"),
]


def what_fails(claim: str, folder: Path) -> str:
    """The family's one verdict: "" when the starter in ``folder`` satisfies ``claim``, else why not.

    It fails, never errors: whatever the claim's check raises is its reason, and an unknown claim is one too.
    """
    if claim not in CLAIMS:
        return f"no such claim: {claim}"
    try:
        return CLAIMS[claim](folder)
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"


# ---- the vocabulary: a project, its store, the commands ----------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               HOME=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _without_an_identity(env: dict) -> dict:
    """git with no author identity and no fallback — a commit fails, every other step works."""
    bare = {k: v for k, v in env.items() if not k.startswith(("GIT_AUTHOR_", "GIT_COMMITTER_"))}
    return {**bare, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "user.useConfigOnly", "GIT_CONFIG_VALUE_0": "true"}


def _with_a_global_ignore_of_md_and_yaml(env: dict, home: Path) -> dict:
    """git whose global excludes file, written under ``home``, holds `*.md` and `*.yaml` — every file of a store."""
    _write(home / "ignore", "*.md\n*.yaml\n")
    return {**env, "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.excludesFile",
            "GIT_CONFIG_VALUE_0": str(home / "ignore")}


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


class World:
    """A project, `my project` (a space in its path), and the folder of its store, `One Drive/tracking` — both under
    ``tmp_path``, with HOME there too, so the store's default git data lands there."""

    def __init__(self, tmp_path: Path, engine: Path):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.project = tmp_path / "my project"
        self.store = tmp_path / "One Drive" / "tracking"
        self.data = self.home / ".local" / "share" / "session-tracking" / "my project.git"

    def run(self, *argv: str, cwd: Path = None, env: dict = None) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=cwd or self.project, env=env or self.env, capture_output=True,
                              encoding="utf-8")

    def git(self, folder: Path, *args: str) -> str:
        done = self.run("git", *args, cwd=folder)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout

    def answer(self, *argv: str, env: dict = None) -> dict:
        """The JSON a command printed, with its exit code as ``rc``."""
        done = self.run(*argv, env=env)
        assert done.stdout.startswith("{"), f"no JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
        return {**json.loads(done.stdout), "rc": done.returncode}

    def pointer(self):
        done = self.run("git", "config", "--local", "--get", "sessiontracking.root")
        return done.stdout.strip() or None

    def registry(self) -> Path:
        return self.store / "handoff" / "registry.yaml"


def _a_project(world: World, *subjects: str) -> None:
    """The project on `main`, one commit per subject, each changing `code.txt`; no subject — no commit."""
    world.project.mkdir(parents=True)
    world.git(world.project, "init", "-q", "-b", "main")
    for number, subject in enumerate(subjects):
        _write(world.project / "code.txt", f"{number}\n")
        world.git(world.project, "add", "code.txt")
        world.git(world.project, "commit", "-q", "-m", subject)


def _published(world: World) -> None:
    """`main` pushed to a bare remote beside the project, `origin/HEAD` naming it: `st-arc start`'s branch point."""
    remote = world.base / "remote.git"
    world.git(world.base, "init", "-q", "--bare", str(remote))
    world.git(world.project, "remote", "add", "origin", str(remote))
    world.git(world.project, "push", "-q", "origin", "main")
    world.git(world.project, "remote", "set-head", "origin", "main")


def given_a_project(tmp_path: Path, engine: Path, *subjects: str) -> World:
    """The project with one commit per subject (``init`` when none is named), published."""
    world = World(tmp_path, engine)
    _a_project(world, *(subjects or ("init",)))
    _published(world)
    return world


def given_a_project_and_a_new_store(tmp_path: Path, engine: Path) -> World:
    world = given_a_project(tmp_path, engine)
    made = when_init_runs(world)
    assert (made["rc"], made["status"]) == (0, "created"), made
    return world


def a_store_made_by_hand(world: World, *, with_a_register: bool) -> None:
    """A store with one commit and its git data beside the project — `.gitignore` (every line of init's: nothing for
    init to complete), `notes.md`, a `context.md` of its own (a starter path, not the starter's bytes: an overwrite shows), and
    with a register its own (the starter's and one comment line more, so it loads and an overwrite shows)."""
    data = world.base / "data" / "by-hand.git"
    data.parent.mkdir(parents=True)
    world.store.mkdir(parents=True)
    world.git(world.store, "init", "-q", "-b", "main", f"--separate-git-dir={data}", str(world.store))
    _write(world.store / ".gitignore", IGNORE)
    _write(world.store / "notes.md", "mine\n")
    _write(world.store / "context.md", "my own context\n")
    if with_a_register:
        _write(world.registry(), _text_of(THE_STARTER, "handoff/registry.yaml") + "# my own register\n")
    world.git(world.store, "add", "--all")
    world.git(world.store, "commit", "-q", "-m", "by hand")


def given_an_interrupted_creation(tmp_path: Path, engine: Path) -> World:
    """A project whose `init` stopped at the store's first commit — git had no identity to commit with: the store
    is unborn, its files written and staged, the clone's pointer unset."""
    world = given_a_project(tmp_path, engine)
    failed = when_init_runs(world, env=_without_an_identity(world.env))
    assert (failed["rc"], failed["status"]) == (1, "failed"), failed
    return world


def given_a_project_with_no_commit(tmp_path: Path, engine: Path) -> World:
    world = World(tmp_path, engine)
    _a_project(world)
    return world


def a_commit_whose_subject_is_not_utf8(world: World) -> None:
    """A commit `café` in a project whose git prints its log in Latin-1 (`i18n.logOutputEncoding`): the subject
    reaches `st-resume` as the byte E9, which is no UTF-8. (git turns a Latin-1 MESSAGE into UTF-8 when it
    commits it, so the byte has to come from the output side.)"""
    world.git(world.project, "commit", "-q", "--allow-empty", "-m", "café")
    world.git(world.project, "config", "i18n.logOutputEncoding", "ISO-8859-1")


def a_schema_1_context(world: World) -> Context:
    """What `st-resume` hands each step in-repo under schema 1 — as `tests/test_resume_steps.py` builds it."""
    return Context(world.project, {}, date="2026-12-16")


def its_dirty_file(world: World) -> None:
    _write(world.project / "code.txt", "a change, not committed\n")


def its_history_lost(world: World) -> None:
    """The store's git data goes away — moved aside, never deleted."""
    pointer = (world.store / ".git").read_text(encoding="utf-8").strip()
    data = Path(pointer[len("gitdir: "):])
    data.rename(data.with_name("lost.git"))


def its_context_md_edited_and_hidden_by_its_gitignore(world: World) -> None:
    """An interrupted creation's `context.md` out of the index, edited, and hidden by a line the user added to the
    store's `.gitignore`: git's status lists it nowhere."""
    world.git(world.store, "rm", "-q", "--cached", "context.md")
    _appended(world.store / "context.md", "an edit of the user's\n")
    _appended(world.store / ".gitignore", "context.md\n")


def its_context_md_an_empty_folder(world: World) -> None:
    """An interrupted creation's `context.md` out of the index and moved out, an empty folder at its name: git's
    status lists neither."""
    world.git(world.store, "rm", "-q", "--cached", "context.md")
    (world.store / "context.md").rename(world.base / "context.md.moved")
    (world.store / "context.md").mkdir()


def an_engine_whose_starter(tmp_path: Path, *, adds: str = None, lacks: str = None) -> Path:
    """A launcher folder for `st-tracking` over a COPY of the package whose starter folder holds one more file
    (``adds``) or one fewer (``lacks``, moved out of the copy)."""
    src = tmp_path / "engine" / "src"
    shutil.copytree(THE_STARTER.parent.parent, src / "sessiontracking",
                    ignore=shutil.ignore_patterns("__pycache__"))
    starter = src / "sessiontracking" / "assets" / "starter"
    if adds:
        _write(starter / adds, "not the starter's\n")
    if lacks:
        (starter / lacks).rename(tmp_path / "engine" / "moved-out")
    launcher = tmp_path / "engine" / "bin" / "st-tracking"
    _write(launcher, f"#!/bin/sh\nexec env PYTHONPATH={shlex.quote(str(src))} {shlex.quote(sys.executable)} "
                     f"-m sessiontracking.store.cli \"$@\"\n")
    launcher.chmod(0o755)
    return launcher.parent


# ---- the verbs -------------------------------------------------------------------------------------------------

def when_init_runs(world: World, *flags: str, env: dict = None) -> dict:
    return world.answer("st-tracking", "init", "--external", str(world.store), *flags, env=env)


def when_the_summary_is_printed(world: World, *args: str) -> str:
    done = world.run("st-resume", *args)
    assert done.returncode == 0, f"st-resume {args} (rc {done.returncode}): {done.stdout!r} {done.stderr!r}"
    return done.stdout


def when_a_region_is_fetched(world: World, role: str, *args: str) -> str:
    return when_the_summary_is_printed(world, "--region", role, *args)


def when_an_arc_is_started(world: World, name: str, key: str, env: dict = None) -> dict:
    return world.answer("st-arc", "start", name, "--key", key, env=env)


def when_handed_off(world: World, payload: str, arc: str = NO_ARC, env: dict = None) -> dict:
    """Staged, then promoted: the promote's answer (or the stage's, when it refused)."""
    path = world.base / "payloads" / "pending.md"
    _write(path, payload)
    staged = world.answer("st-handoff", "--payload", str(path), *(["--arc", arc] if arc else []), env=env)
    return world.answer("st-handoff", "--id", staged["handle"], env=env) if staged.get("handle") else staged


def a_payload(title: str, blocks: dict, *, checkoffs: str = "", outside: bool = False) -> str:
    """A schema-2 payload writing ``blocks`` (role → its block's header line tail and text)."""
    front = f"checkoffs: [{checkoffs}]\n" if checkoffs else ""
    nxt = "### next\n- go on\n\n" if outside else ""
    sections = "".join(f"## role: {role}{head}\n{text}\n" for role, (head, text) in blocks.items())
    return (f"---\nsession_title: {title}\n{front}---\n## role: log-entry\n\n### summary\n{title}.\n\n"
            f"### what_was_done\n- worked\n\n{nxt}{sections}")


def based(world: World, role: str, *args: str) -> str:
    """`` base: <hash>`` of the role's region now — the tail of a payload block's header."""
    return " " + when_a_region_is_fetched(world, role, *args).splitlines()[0]


def the_first_arc_handoff(world: World) -> str:
    """Alpha's first payload: two shared regions and two of the arc's, a task filed in each task file."""
    return a_payload("First", {
        "current-status": (based(world, "current-status"), "The project is set up\n"),
        "arc-status": (based(world, "arc-status", "--arc", ALPHA), "alpha is begun\n"),
        "arc-next": (based(world, "arc-next", "--arc", ALPHA), "- the next step\n"),
        "tasks-append": ("", "- [ ] ZA-1 a shared task\n"),
        "arc-tasks-append": ("", "- [ ] ZA-2 an arc task\n"),
    })


# ---- what is there -----------------------------------------------------------------------------------------------

def masked(summary: str) -> str:
    """A summary with its date and commit ids masked."""
    dated = re.sub(r"\d{4}-\d{2}-\d{2}", "<DATE>", summary)
    return re.sub(r"(?m)^[0-9a-f]{7,40} ", "<SHA> ", dated)


def the_store_as_it_is(world: World) -> dict:
    """Every entry under the store and its bytes (a folder: ``None``), git's status, and HEAD — ``None`` when it
    names no commit."""
    files = {p.relative_to(world.store).as_posix(): _what_the_entry_holds(p) for p in sorted(world.store.rglob("*"))}
    head = world.run("git", "rev-parse", "-q", "--verify", "HEAD", cwd=world.store)
    status = world.run("git", "status", "--porcelain", "--untracked-files=all", cwd=world.store)
    return {"files": files, "status": status.stdout, "head": head.stdout.strip() or None}


def _what_the_entry_holds(path: Path):
    """A file's bytes; a link's target, as text; a folder: ``None``."""
    if path.is_symlink():
        return os.readlink(path)
    return None if path.is_dir() else path.read_bytes()


def committed(world: World) -> list:
    return sorted(world.git(world.store, "ls-tree", "-r", "--name-only", "HEAD").splitlines())


def then_the_store_is_clean(world: World) -> None:
    assert world.git(world.store, "status", "--porcelain", "--untracked-files=all") == ""


def _but_the_pointer_file(files: dict) -> dict:
    return {name: data for name, data in files.items() if name != ".git"}


def then_init_seeded_nothing(world: World, answer: dict, before: dict, sentence: str) -> None:
    """init succeeded, seeded nothing and said ``sentence``; the store lists what it did and every file but its
    pointer file holds the same bytes; git's status is clean AFTER (before a fresh history git cannot read the store,
    so its status then says nothing); an ADOPTED store's HEAD has not moved."""
    after = the_store_as_it_is(world)
    assert (answer["rc"], answer.get("seeded"), answer.get("next")) == (
        0, [], sentence.format(registry=world.registry())), answer
    assert list(after["files"]) == list(before["files"])
    assert _but_the_pointer_file(after["files"]) == _but_the_pointer_file(before["files"])
    assert after["status"] == ""
    assert answer["status"] != "adopted" or after["head"] == before["head"], answer


def then_init_refused_naming(world: World, answer: dict, name: str, before: dict) -> None:
    """Refused in the refusal's own words, naming ``name``; every entry's bytes, git's status and HEAD as they were;
    the pointer unset."""
    assert (answer["rc"], answer["status"]) == (1, "folder_error"), answer
    assert HOLDS_MORE in answer["reason"] and name in answer["reason"], answer
    assert the_store_as_it_is(world) == before
    assert world.pointer() is None


def _starter_bytes_in(folder: Path) -> dict:
    return {name: (folder / name).read_bytes() if (folder / name).is_file() else None for name in STARTER}


def then_the_creation_was_finished(world: World, answer: dict) -> None:
    """A re-run after a first commit that failed: the store adopted, the starter seeded as the package holds it,
    committed with the .gitignore, the store clean and the clone pointed at it."""
    assert (answer["rc"], answer.get("status"), answer.get("seeded"), answer.get("next")) == (
        0, "adopted", STARTER, STARTS_WITH), answer
    assert committed(world) == SEEDED_TREE
    assert _starter_bytes_in(world.store) == _starter_bytes_in(THE_STARTER)
    then_the_store_is_clean(world)
    assert world.pointer() == str(world.store)


def then_the_summary_holds(summary: str, *texts: str) -> None:
    missing = [text for text in texts if text not in summary]
    assert not missing, f"not in the summary: {missing}\n{summary}"


# ==== the starter satisfies its own register (a state → verdict family; no git) ==================================

@pytest.mark.parametrize("claim", sorted(CLAIMS))
def test_the_starter_as_shipped_satisfies_its_own_claims(claim):
    """The package's starter, as it ships."""
    assert what_fails(claim, THE_STARTER) == ""


@pytest.mark.parametrize("claim, name, old, new", ALTERATIONS)
def test_a_starter_altered_against_a_claim_fails_it(tmp_path, claim, name, old, new):
    """The control: each claim can fail."""
    assert what_fails(claim, a_starter_altered(tmp_path, name, old, new)) != ""


# ==== a new store works at once (stories) ========================================================================

def test_a_new_store_prints_its_summary_and_an_empty_region_at_once(tmp_path, st_engine):
    """Right after init, with nothing else done."""
    world = given_a_project_and_a_new_store(tmp_path, st_engine)

    assert masked(when_the_summary_is_printed(world)) == FRESH_SUMMARY
    then_the_store_is_clean(world)

    assert when_a_region_is_fetched(world, "user-prefs") == EMPTY_BASE
    then_the_store_is_clean(world)


def test_an_arc_starts_and_its_first_handoff_writes_both_kinds_of_region_and_a_task_in_each_file(tmp_path, st_engine):
    """`st-arc start`, a handoff on the arc, and the arc's summary — on the starter alone."""
    world = given_a_project_and_a_new_store(tmp_path, st_engine)

    assert when_an_arc_is_started(world, ALPHA, ZA)["status"] == "committed"
    then_the_store_is_clean(world)

    handed = when_handed_off(world, the_first_arc_handoff(world), arc=ALPHA)
    assert handed["status"] == "committed", handed
    then_the_store_is_clean(world)

    then_the_summary_holds(when_the_summary_is_printed(world, ALPHA),
                           "== Status (shared) ==\nThe project is set up\n", "== Status (this arc) ==\nalpha is begun\n",
                           "1 open task(s) in this arc\n", "1 open task(s) in the shared list (tasks.md)\n")
    then_the_store_is_clean(world)


def test_a_handoff_outside_any_arc_files_a_task_and_the_next_one_ticks_it(tmp_path, st_engine):
    """The starter's shared task file takes a task and gives it back ticked, with no arc."""
    world = given_a_project_and_a_new_store(tmp_path, st_engine)

    filed = when_handed_off(world, a_payload("Filed", {"tasks-append": ("", "- [ ] T-1 one task\n")}, outside=True))
    assert filed["status"] == "committed", filed
    then_the_store_is_clean(world)

    ticked = when_handed_off(world, a_payload("Ticked", {}, checkoffs="T-1", outside=True))
    assert ticked["status"] == "committed", ticked
    then_the_store_is_clean(world)

    assert "- [x] T-1 one task\n" in _text_of(world.store, "tasks.md")
    then_the_summary_holds(when_the_summary_is_printed(world), "0 open task(s) in the shared list (tasks.md)\n")


def test_under_a_global_ignore_of_md_and_yaml_files_init_an_arc_and_a_handoff_all_commit(tmp_path, st_engine):
    """A user whose global excludes file hides `*.md` and `*.yaml`: the store's own `.gitignore` takes them back, so
    each command commits, and the store is clean after each."""
    world = given_a_project(tmp_path, st_engine)
    ignoring = _with_a_global_ignore_of_md_and_yaml(world.env, world.home)

    made = when_init_runs(world, env=ignoring)
    assert (made["rc"], made["status"], made.get("seeded")) == (0, "created", STARTER), made
    then_the_store_is_clean(world)

    assert when_an_arc_is_started(world, ALPHA, ZA, env=ignoring)["status"] == "committed"
    then_the_store_is_clean(world)

    handed = when_handed_off(world, the_first_arc_handoff(world), arc=ALPHA, env=ignoring)
    assert handed["status"] == "committed", handed
    then_the_store_is_clean(world)


# ==== never into a store init adopts, never under --fresh-history (a state → verdict family) =====================

@pytest.mark.parametrize("history_lost, with_a_register", [
    pytest.param(False, True, id="adopted-with-a-register"),
    pytest.param(False, False, id="adopted-without-one"),
    pytest.param(True, True, id="fresh-history-with-a-register"),
    pytest.param(True, False, id="fresh-history-without-one"),
])
def test_init_seeds_nothing_into_a_store_it_adopts_or_gives_a_fresh_history(tmp_path, st_engine, history_lost,
                                                                            with_a_register):
    """What such a store holds is the user's, a register or none; init says which."""
    world = given_a_project(tmp_path, st_engine)
    a_store_made_by_hand(world, with_a_register=with_a_register)
    if history_lost:
        its_history_lost(world)
    before = the_store_as_it_is(world)

    answer = when_init_runs(world, *(["--fresh-history"] if history_lost else []))

    then_init_seeded_nothing(world, answer, before, HOLDS_A_REGISTER if with_a_register else HOLDS_NO_REGISTER)


# ==== an interrupted creation (stories) ============================================================================

def test_an_interrupted_creation_is_finished_by_the_same_command(tmp_path, st_engine):
    """The unborn store holds only init's own files: the re-run commits them (4.3)."""
    world = given_an_interrupted_creation(tmp_path, st_engine)

    answer = when_init_runs(world)

    then_the_creation_was_finished(world, answer)


def test_a_starter_file_an_interrupted_creation_lacks_is_written(tmp_path, st_engine):
    """A starter file gone from the unborn store is written again, with the package's bytes."""
    world = given_an_interrupted_creation(tmp_path, st_engine)
    (world.store / "tasks.md").rename(world.base / "tasks.md.moved")

    answer = when_init_runs(world)

    then_the_creation_was_finished(world, answer)


def _appended(path: Path, text: str) -> None:
    """Append text to a file, creating it if it doesn't exist."""
    path.parent.mkdir(parents=True, exist_ok=True)
    current_content = path.read_bytes() if path.exists() else b""
    path.write_bytes(current_content + text.encode("utf-8"))


@pytest.mark.parametrize(
    "name, text",
    [
        ("context.md", "an edit of the user's\n"),
        ("notes.md", "a file of the user's\n"),
    ],
    ids=["an-edited-starter-file", "a-foreign-file"],
)
def test_an_unborn_store_holding_more_than_inits_own_files_is_refused_and_left_as_it_was(
    tmp_path, st_engine, name, text
):
    """An edit of a starter file, or a file of the user's, in an interrupted creation."""
    world = given_an_interrupted_creation(tmp_path, st_engine)
    _appended(world.store / name, text)
    before = the_store_as_it_is(world)

    answer = when_init_runs(world)

    then_init_refused_naming(world, answer, name, before)


def test_a_starter_path_that_cannot_be_read_is_refused_and_left_as_it_was(tmp_path, st_engine):
    """Structural one-off: `context.md` a dangling link — a starter path that exists and cannot be read is not the
    starter's own."""
    world = given_an_interrupted_creation(tmp_path, st_engine)
    (world.store / "context.md").rename(world.base / "context.md.moved")
    (world.store / "context.md").symlink_to(world.base / "nowhere.md")
    before = the_store_as_it_is(world)

    answer = when_init_runs(world)

    then_init_refused_naming(world, answer, "context.md", before)


@pytest.mark.parametrize("hidden_from_git", [
    pytest.param(its_context_md_edited_and_hidden_by_its_gitignore, id="an-edited-file-its-gitignore-hides"),
    pytest.param(its_context_md_an_empty_folder, id="an-empty-folder"),
])
def test_a_starter_path_git_does_not_list_is_refused_all_the_same(tmp_path, st_engine, hidden_from_git):
    """An interrupted creation whose `context.md` git's status does not list: init asks every starter path by its
    bytes, so it is refused as an edited file is."""
    world = given_an_interrupted_creation(tmp_path, st_engine)
    hidden_from_git(world)
    before = the_store_as_it_is(world)
    assert "context.md" not in before["status"], before["status"]

    answer = when_init_runs(world)

    then_init_refused_naming(world, answer, "context.md", before)


# ==== the package's starter folder (structural one-offs on a COPY of the package) =================================

def test_a_stray_file_in_the_starter_folder_is_not_seeded(tmp_path, st_engine):
    """Structural one-off on a copy of the package: the list says which files are the starter's, not the folder."""
    world = given_a_project(tmp_path, an_engine_whose_starter(tmp_path, adds="notes.md"))

    made = when_init_runs(world)

    assert (made["rc"], made["status"], made.get("seeded")) == (0, "created", STARTER), made
    assert committed(world) == SEEDED_TREE
    assert not (world.store / "notes.md").exists()


def test_a_starter_file_the_package_lacks_stops_init_before_anything_changes(tmp_path, st_engine):
    """Structural one-off on a copy of the package: the defect is named, and nothing is made."""
    world = given_a_project(tmp_path, an_engine_whose_starter(tmp_path, lacks="tasks.md"))

    made = when_init_runs(world)

    assert (made["rc"], made["status"]) == (1, "internal_tool_bug"), made
    assert LACKS_A_FILE in made["reason"] and "tasks.md" in made["reason"]
    assert not world.store.exists()
    assert not world.data.exists()
    assert world.pointer() is None


# ==== T-183: the git steps of st-resume run with no shell (a project path holding a space) =======================

def test_under_an_external_store_a_project_path_with_a_space_shows_its_commits_and_its_dirty_file(tmp_path,
                                                                                                 st_engine):
    """The starter's git_log and git_status steps, through the real `st-resume`."""
    world = given_a_project(tmp_path, st_engine, "first commit", "second commit")
    assert when_init_runs(world)["status"] == "created"
    its_dirty_file(world)

    summary = masked(when_the_summary_is_printed(world))

    then_the_summary_holds(summary, "== Recent commits ==\n<SHA> second commit\n<SHA> first commit\n",
                           "== Uncommitted changes ==\n M code.txt\n")


def test_under_schema_1_in_repo_the_git_steps_run_with_no_shell(tmp_path, st_engine):
    """In-process, on the context schema 1 hands each step."""
    world = given_a_project(tmp_path, st_engine, "first commit", "second commit")
    its_dirty_file(world)
    context = a_schema_1_context(world)

    assert [masked(line) for line in render(Step(kind="git_log", count=5), context)] == \
        ["<SHA> second commit", "<SHA> first commit"]
    assert render(Step(kind="git_status"), context) == [" M code.txt"]


def test_a_project_with_no_commit_still_prints_the_fallback(tmp_path, st_engine):
    """git fails there; the step's fallback speaks."""
    world = given_a_project_with_no_commit(tmp_path, st_engine)

    assert render(Step(kind="git_log", fallback="(no commit)"), a_schema_1_context(world)) == ["(no commit)"]


def test_a_subject_that_is_not_utf8_is_shown_with_a_replacement_character(tmp_path, st_engine):
    """Decoding stays UTF-8 with replacement: one odd byte never takes the summary down."""
    world = given_a_project(tmp_path, st_engine)
    a_commit_whose_subject_is_not_utf8(world)

    assert [masked(line) for line in render(Step(kind="git_log", count=1), a_schema_1_context(world))] == \
        ["<SHA> caf�"]


def test_the_git_steps_hand_git_an_argument_list_and_no_shell(tmp_path, st_engine, monkeypatch):
    """Structural one-off: what the two steps hand `subprocess.run` — a list, and no shell (4.5). A quoted shell
    string prints the same on POSIX, so only the call itself can tell."""
    world = given_a_project(tmp_path, st_engine, "first commit")
    context, real, seen = a_schema_1_context(world), subprocess.run, []

    def spy(*args, **kwargs):
        seen.append((type(args[0]).__name__, kwargs.get("shell", False)))
        return real(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", spy)
    render(Step(kind="git_log", count=5), context)
    render(Step(kind="git_status"), context)

    assert seen == [("list", False), ("list", False)]


def test_a_git_that_cannot_be_started_gives_the_steps_fallback(tmp_path, st_engine, monkeypatch):
    """No git on PATH: `run_git` gives "" and the step's fallback speaks — never a traceback."""
    world = given_a_project(tmp_path, st_engine, "first commit")
    monkeypatch.setenv("PATH", str(tmp_path / "no-git-here"))

    assert render(Step(kind="git_log", fallback="(no git)"), a_schema_1_context(world)) == ["(no git)"]


def test_the_package_data_rule_covers_every_starter_file():
    """Structural one-off, read and not built: every pattern of `[tool.setuptools.package-data]` globbed in the
    package's folder takes in each starter file. It does not prove what a wheel holds."""
    package = THE_STARTER.parent.parent
    text = (package.parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    stanza = re.search(r'(?m)^\[tool\.setuptools\.package-data\]\nsessiontracking = \[(.*)\]$', text)
    patterns = re.findall(r'"([^"]+)"', stanza.group(1)) if stanza else []
    covered = {path.relative_to(package).as_posix() for pattern in patterns for path in package.glob(pattern)}

    assert {f"assets/starter/{name}" for name in STARTER} <= covered, patterns
