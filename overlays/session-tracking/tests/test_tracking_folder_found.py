"""Which in-repo folder a checkout tracks in when no setting names one (T-171; AB-D26, AB-D33).

With neither `$SESSION_TRACKING_ROOT` nor `git config sessiontracking.root` naming a root, the tracking root is
`<checkout>/.tracking/` when `.tracking/handoff/registry.yaml` is a file, else `<checkout>/.claude/`. A setting still
wins over both folders; an empty one still falls through. What the slice adds around the lookup, family by family:

- **which folder wins** — the measured table B1-B16 as a state -> verdict family over `resolve_roots` and `Roots`
  (builder nouns, ONE verdict, `the_lookup_answered`), and one checkout holding ONLY `.tracking/` through the real
  commands: every one reads there, and a handoff writes nowhere else;
- **AB-D26's reason** — `st-arc start --worktree` from such a checkout, then a handoff and `st-resume <arc>` in the
  new work tree with nothing configured: a story, `given_ / when_ / then_`;
- **a branch point** — `start --from` a commit that keeps the other folder: two stories;
- **two registers** — the one line (`TWO_REGISTERS`), whole and exactly once, at each place that says the conflicted
  copies' warnings, before them; and its controls: one folder only, a setting naming either folder, and the commands
  that stay silent, whose two streams equal those of the same world with the second register moved aside;
- **one register under two names, a register named explicitly** — neither is two registers: no line, and AB-D10's
  refusal then names the file that was named (AB-D33 (6));
- **a folder that cannot be opened** — `.tracking/` is refused by every command that resolves a root, in one sentence
  (AB-D33 (5)); a `.claude/` so beside a found `.tracking/` is passed over;
- **init** — `st-tracking init --external` refuses a checkout that tracks in-repo in either folder, and takes one
  whose `.claude/` holds no register;
- **the refusals** — AB-D10's in both its forms, and `--worktree`'s under a setting, each sentence whole;
- **the config messages** — resume's two (T-161) name the register loaded and the resume.yaml read;
- **what does not move** — a checkout with no `.tracking/`, a root a setting names and an external store answer as
  they did before the slice: the literals were taken from the engine before it (`ec56028`);
- **the cost** — the git processes of three commands under `.tracking/` equal those of the `.claude/` twin, argument
  for argument once the folder's name is mapped, and the twin's equal the literal list taken before the slice.

**Executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test**: the families above
are state -> verdict unless they say otherwise; the vocabulary is this file's own (the mutation tool copies one test
file plus `conftest.py`), and every world is built in the test's body, so a helper FAILS and never ERRORS. The
sentences are spelled here, never imported: they are what an agent reads. Arc keys are `ZA` / `ZZ`.

**The engine runs from a copy of `src/` on the disk of pytest's temporary folder** (`engine`), as in
tests/test_conflicted_copies.py: a command spends its time importing the package.

Not here (T-171's brief, 4.9): an arc on a branch that keeps its files under the OTHER folder, a run staged before a
switch changed the folder, a `.tracking/` that is a symlink out of the project, the promote's raw failure when git
ignores the folder, who writes `.tracking/.gitignore`.
"""

import contextlib
import dataclasses
import errno
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import pytest

import sessiontracking
from sessiontracking.arc import ArcMeta, dump_arc
from sessiontracking.register.schema import Register
from sessiontracking.roots import RootError, resolve_roots

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: names of folders, settings and states -------------------------------------------------

TRACKING, CLAUDE = ".tracking", ".claude"
#: The two settings that can name a root, as a builder takes them.
GIT_CONFIG, ENVIRONMENT = "git config", "the environment"
FROM_GIT_CONFIG, FROM_ENV = "git config sessiontracking.root", "$SESSION_TRACKING_ROOT"
ALPHA, MAIN, OTHER = "alpha", "main", "other"
NO_ARC = None

REGISTRY = """\
version: 2
roles:
  status: {scope: shared, file: context.md, locator: {type: ref_block, key: status}, write_mode: replace}
  backlog: {scope: shared, file: tasks.md, locator: {type: ref_block, key: backlog}, write_mode: append}
  done: {scope: shared, file: tasks.md, locator: {type: checklist, scope: file}, write_mode: checkoff}
  arc-status: {scope: arc, file: "arcs/{arc}/context.md", locator: {type: ref_block, key: status}, write_mode: replace}
  arc-backlog: {scope: arc, file: "arcs/{arc}/tasks.md", locator: {type: ref_block, key: backlog}, write_mode: append}
  arc-done: {scope: arc, file: "arcs/{arc}/tasks.md", locator: {type: checklist, scope: file}, write_mode: checkoff}
"""
#: Schema 1: its `file:` paths spell `.claude/` and hang off the project, wherever the register lies.
REGISTRY_V1 = """\
version: 1
roles:
  status: {file: .claude/context.md, locator: {type: ref_block, key: status}, write_mode: replace}
"""
#: A register with shared roles only: no `scope: arc` role.
REGISTRY_WITHOUT_ARC_ROLES = "".join(line + "\n" for line in REGISTRY.splitlines() if "scope: arc" not in line)
RESUME = "version: 1\nsteps:\n  - {kind: region, role: status}\n"
#: resume.yaml naming a role no register here defines.
RESUME_NAMING_NO_SUCH_ROLE = "version: 1\nsteps:\n  - {kind: region, role: nosuch}\n"
#: resume.yaml naming `.claude/`'s register as the one to load.
RESUME_NAMING_CLAUDES_REGISTER = RESUME + "registry: .claude/handoff/registry.yaml\n"
#: resume.yaml whose `log_next` names no role — under an arc it says where an arc's Next is kept.
RESUME_WITH_A_BARE_LOG_NEXT = "version: 1\nsteps:\n  - {kind: log_next}\n"
#: What every folder's `.gitignore` holds: its run directories and its temporary files.
IGNORED = "local/\n*.st-tmp\n"
#: What a folder's shared status says — and so, which folder a summary read.
STATUS_IN = "status kept in "

#: A folder a checkout holds: its name and its register's schema.
TRACKING_S2, TRACKING_S1, CLAUDE_S2, CLAUDE_S1 = (TRACKING, 2), (TRACKING, 1), (CLAUDE, 2), (CLAUDE, 1)

# The sentences, as an agent reads them.
TWO_REGISTERS = ("this checkout holds two registers: .tracking/handoff/registry.yaml is used; "
                 ".claude/handoff/registry.yaml and the tracking files beside it are not read")
ALPHA_HEADER = "arc 'alpha' (ZA): open, bound to branch 'alpha' — this checkout is on it."
A_NEW_ARC = ("gamma", "--key", "ZZ")

#: How a full commit hash is masked in a logged git process.
A_HASH = re.compile(r"\b[0-9a-f]{40}\b")


@pytest.fixture(scope="session")
def engine(st_engine, tmp_path_factory) -> Path:
    """The launchers of `st_engine`, over a copy of the package they run (see the module doc)."""
    package = Path(sessiontracking.__file__).parent
    copied, launchers = tmp_path_factory.mktemp("src"), tmp_path_factory.mktemp("engine")
    shutil.copytree(package, copied / package.name, ignore=shutil.ignore_patterns("__pycache__"))
    for launcher in st_engine.iterdir():
        text = launcher.read_text(encoding="utf-8")
        assert str(package.parent) in text, f"{launcher} runs another package: {text}"
        (launchers / launcher.name).write_text(text.replace(str(package.parent), str(copied)), encoding="utf-8")
        (launchers / launcher.name).chmod(0o755)
    return launchers


# ---- the world: wiring every verb below hides ----------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t", HOME=str(home), LOCALAPPDATA=str(home))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _block(prefix: str, key: str, text: str) -> str:
    return f"<!-- {prefix}:{key} -->\n{text}\n<!-- /{prefix}:{key} -->\n"


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def folder_files(folder: str, schema: int) -> dict:
    """A tracking folder's files, by their path below it. Schema 2: the register, resume.yaml, the shared status and
    tasks, a session outside any arc, and arc `alpha` (ZA), open on branch `alpha`. Schema 1: the register, resume.yaml
    and the status it names. Each status says which folder holds it (`STATUS_IN`)."""
    files = {"handoff/registry.yaml": REGISTRY_V1 if schema == 1 else REGISTRY, "resume.yaml": RESUME,
             ".gitignore": IGNORED, "context.md": _block("ref", "status", STATUS_IN + folder)}
    if schema == 1:
        return files
    record = ArcMeta(key="ZA", status="open", branch=ALPHA, created=date(2026, 12, 1))
    files.update({"tasks.md": _block("ref", "backlog", "- [ ] T-1 shared"), "sessions/LATEST": "001-first\n",
                  "sessions/001-first.md": AN_ENTRY.format(handle="s1"), f"arcs/{ALPHA}/arc.yaml": dump_arc(record),
                  f"arcs/{ALPHA}/context.md": _block("arc", "status", f"alpha's status in {folder}"),
                  f"arcs/{ALPHA}/tasks.md": _block("arc", "backlog", "- [ ] ZA-1 alpha's task"),
                  f"arcs/{ALPHA}/sessions/001-first.md": AN_ENTRY.format(handle="ZA#1")})
    return files


@dataclass
class Answer:
    """What one command printed and how it ended."""
    rc: int
    out: str
    err: str

    @property
    def result(self) -> dict:
        try:
            return json.loads(self.out)
        except ValueError:
            raise AssertionError(f"not JSON (rc {self.rc}): {self.out!r} {self.err!r}")


@dataclass
class World:
    """A project on branch ``alpha`` (``main``, ``alpha`` and ``other`` at one commit) holding the folders a builder
    put in it, committed; its home and, when one is made, its external store live beside it."""
    base: Path
    project: Path
    env: dict
    store: Path = None
    git_log: Path = None
    payloads: list = field(default_factory=list)

    def run(self, *command: str, cwd: Path = None) -> Answer:
        done = subprocess.run(list(command), cwd=cwd or self.project, env=self.env, capture_output=True,
                              encoding="utf-8")
        return Answer(done.returncode, done.stdout, done.stderr)

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.rc == 0, f"git {args}: {done.err}"
        return done.out.strip()

    def payload(self, text: str) -> Path:
        """A new payload file holding ``text`` — a stage consumes the file it is given."""
        path = self.base / f"payload-{len(self.payloads)}.md"
        path.write_text(text, encoding="utf-8")
        self.payloads.append(path)
        return path


# ---- given ---------------------------------------------------------------------------------------------

def given_a_checkout(tmp_path: Path, engine: Path, *holding: tuple, on: str = ALPHA, top: str = "proj") -> World:
    """A project holding each folder of ``holding`` — ``(name, schema)`` — committed with all its files, then the
    branches ``alpha`` and ``other`` at that commit, and the project switched to ``on``. Nothing names a root."""
    project = tmp_path / "work" / top
    project.mkdir(parents=True)
    (tmp_path / "home").mkdir(exist_ok=True)
    world = World(tmp_path, project, _env(engine, tmp_path / "home"))
    world.git("init", "-q", "-b", MAIN)
    _write(project / "code.txt", "0\n")
    for folder, schema in holding:
        for rel, text in folder_files(folder, schema).items():
            _write(project / folder / rel, text)
    world.git("add", "code.txt", *(folder for folder, _ in holding))
    world.git("commit", "-q", "-m", "the project and its tracking folders")
    for branch in (ALPHA, OTHER):
        world.git("branch", branch)
    world.git("switch", "-q", on)
    return world


def given_the_root_named_by(world: World, setting: str, folder: Path) -> None:
    """``folder`` named as the tracking root by ``setting`` (`GIT_CONFIG`, `ENVIRONMENT`), as an absolute path."""
    if setting == GIT_CONFIG:
        world.git("config", "--local", "sessiontracking.root", str(folder))
    else:
        world.env["SESSION_TRACKING_ROOT"] = str(folder)


def given_an_external_store(world: World) -> Path:
    """A store outside the project — its git data elsewhere — holding a schema-2 folder's files, committed, and the
    clone's pointer naming it."""
    store = world.base / "One Drive" / "proj"
    store.mkdir(parents=True)
    world.git("init", "-q", "-b", MAIN, f"--separate-git-dir={world.base / 'store.git'}", cwd=store)
    for rel, text in folder_files("the store", 2).items():
        _write(store / rel, text)
    world.git("add", "-A", cwd=store)
    world.git("commit", "-q", "-m", "tracking files", cwd=store)
    given_the_root_named_by(world, GIT_CONFIG, store)
    world.store = store
    return store


def given_a_folder_moved_aside(world: World, folder: str) -> None:
    """``folder`` renamed inside the world, beside the project: it is no longer in the checkout."""
    (world.project / folder).rename(world.base / f"moved-aside{folder}")


def given_the_folder_holds(world: World, folder: str, rel: str, text: str) -> None:
    """``rel`` below ``folder`` replaced by ``text`` — not committed."""
    _write(world.project / folder / rel, text)


def given_a_branch_holding_only(world: World, branch: str, folder: tuple) -> None:
    """A new branch ``branch`` from `main` whose tree holds ``folder`` — ``(name, schema)`` — and no other tracking
    folder; the checkout is back where it was."""
    came_from = world.git("symbolic-ref", "--short", "HEAD")
    world.git("switch", "-q", "-c", branch, MAIN)
    world.git("rm", "-r", "-q", "--ignore-unmatch", "--", TRACKING, CLAUDE)
    for rel, text in folder_files(*folder).items():
        _write(world.project / folder[0] / rel, text)
    world.git("add", folder[0])
    world.git("commit", "-q", "-m", f"only {folder[0]}")
    world.git("switch", "-q", came_from)


def given_claude_holds_its_settings_alone(world: World) -> None:
    """A `.claude/settings.json`, committed on every branch — and no register beside it."""
    _write(world.project / CLAUDE / "settings.json", "{}\n")
    _commit_on_every_branch(world, f"{CLAUDE}/settings.json")


def given_a_link_committed(world: World, link: str, target: str) -> None:
    """A symbolic link ``link`` in the project, naming ``target``, committed on every branch."""
    (world.project / link).parent.mkdir(parents=True, exist_ok=True)
    (world.project / link).symlink_to(target)
    _commit_on_every_branch(world, link)


def _commit_on_every_branch(world: World, path: str) -> None:
    """``path`` committed on the branch the project is on, and the two other branches moved to that commit."""
    world.git("add", path)
    world.git("commit", "-q", "-m", f"{path} too")
    here = world.git("symbolic-ref", "--short", "HEAD")
    for branch in {MAIN, ALPHA, OTHER} - {here}:
        world.git("branch", "-f", branch, "HEAD")


@contextlib.contextmanager
def shut(folder: Path):
    """``folder`` without any permission while the block runs, its mode put back after it. Where that keeps nobody
    out — a disk with no modes, the root user — the test is skipped."""
    mode = folder.stat().st_mode
    folder.chmod(0)
    try:
        if _can_be_listed(folder):
            pytest.skip(f"a mode keeps nobody out of {folder}")
        yield
    finally:
        folder.chmod(mode)


def _can_be_listed(folder: Path) -> bool:
    try:
        os.listdir(folder)
    except PermissionError:
        return False
    return True


def given_the_remotes_default_branch_is(world: World, branch: str) -> None:
    world.git("update-ref", f"refs/remotes/origin/{branch}", "HEAD")
    world.git("symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{branch}")


def given_git_logs_every_process(world: World) -> None:
    """A `git` first on the world's PATH that writes one line per process — the folder it runs in, then its arguments
    — to the world's log, then runs the real one."""
    shim, world.git_log = world.base / "logging-bin" / "git", world.base / "git-processes.log"
    _write(shim, f'#!/bin/sh\nprintf \'%s | %s\\n\' "$(pwd -P)" "$*" >> \'{world.git_log}\'\n'
                 f'exec \'{shutil.which("git")}\' "$@"\n')
    shim.chmod(0o755)
    _write(world.git_log, "")
    world.env["PATH"] = f"{shim.parent}{os.pathsep}{world.env['PATH']}"


# ---- the worlds where nothing may move: builder nouns --------------------------------------------------------

def a_checkout_with_claude(tmp_path: Path, engine: Path) -> World:
    """`.claude/` holding schema 2, nothing configured, no `.tracking/`."""
    return given_a_checkout(tmp_path, engine, CLAUDE_S2)


def a_v11_checkout(tmp_path: Path, engine: Path) -> World:
    """`.claude/` holding schema 1 — a repository as the five are today — on `main`."""
    return given_a_checkout(tmp_path, engine, CLAUDE_S1, on=MAIN)


def a_checkout_whose_git_config_names_claude(tmp_path: Path, engine: Path) -> World:
    """Both folders: were the setting lost, the lookup would take the other one."""
    world = given_a_checkout(tmp_path, engine, CLAUDE_S2, TRACKING_S2)
    given_the_root_named_by(world, GIT_CONFIG, world.project / CLAUDE)
    return world


def a_checkout_whose_git_config_names_tracking(tmp_path: Path, engine: Path) -> World:
    """Both folders: were the setting lost, the summary would open with the line (`TWO_REGISTERS`)."""
    world = given_a_checkout(tmp_path, engine, TRACKING_S2, CLAUDE_S2)
    given_the_root_named_by(world, GIT_CONFIG, world.project / TRACKING)
    return world


def a_checkout_with_an_external_store(tmp_path: Path, engine: Path) -> World:
    world = given_a_checkout(tmp_path, engine)
    given_an_external_store(world)
    return world


#: What `st-arc list` prints where the refs hold the arcs — one record of `alpha`, seen on every branch.
LIST_IN_REPO = ("KEY  NAME   TITLE  STATUS  BRANCH  LOCAL  SEEN\n"
                "ZA   alpha  alpha  open    alpha   yes    working tree, refs/heads/alpha, refs/heads/main, refs/heads/other\n"
                "(refs are read as they are; nothing was fetched.)\n")
LIST_EXTERNAL = ("KEY  NAME   TITLE  STATUS  BRANCH  LOCAL  SEEN\n"
                 "ZA   alpha  alpha  open    alpha   yes    tracking store\n"
                 "(No branch of the project holds tracking files under an external tracking root: none was read.)\n")
NO_HANDOFF_YET = ("st-harvest: arc 'alpha' records no handoff yet (no last_handoff_head); using the newest handoff commit "
                  "by subject instead\nhandoff-harvest: no 'chore(session-handoff): session ' commit found; falling back "
                  "to last 20 commits\n")
NO_ROTATION_UNDER_SCHEMA_2 = (
    "st-rotate: this repository's register is schema 2: every session is written as a file of its own, so there is no "
    "session log to rotate — and rotating a log left from before the migration would archive entries nothing writes "
    "any more\n")
ARCS_NEED_SCHEMA_2 = ('{"status": "error", "reason": "arcs need register schema 2; this repository\'s register is '
                      'schema 1, which has no tracking arcs. Move the register to schema 2 first."}\n')
FIRST_COMMIT = "the project and its tracking folders\n"
STATUS_BASE = "base: 7c9ebf00226c5e5f\n"
#: Each command where nothing may move, as the engine before the slice answered it (`ec56028`, measured):
#: ``(world, argv, exit code, stdout, stderr)``.
AS_BEFORE = {
    "claude-summary": (a_checkout_with_claude, ("st-resume",), 0, "status kept in .claude\n", ""),
    "claude-arc-summary": (a_checkout_with_claude, ("st-resume", ALPHA), 0,
                           f"{ALPHA_HEADER}\nstatus kept in .claude\n", ""),
    "claude-region": (a_checkout_with_claude, ("st-resume", "--region", "status"), 0,
                      STATUS_BASE + "status kept in .claude\n", ""),
    "claude-list": (a_checkout_with_claude, ("st-arc", "list"), 0, LIST_IN_REPO, ""),
    "claude-harvest": (a_checkout_with_claude, ("st-harvest", "--arc", ALPHA), 0, FIRST_COMMIT, NO_HANDOFF_YET),
    "claude-rotate": (a_checkout_with_claude, ("st-rotate", "--dry-run"), 2, "", NO_ROTATION_UNDER_SCHEMA_2),
    "v11-summary": (a_v11_checkout, ("st-resume",), 0, "status kept in .claude\n", ""),
    "v11-region": (a_v11_checkout, ("st-resume", "--region", "status"), 0, STATUS_BASE + "status kept in .claude\n",
                   ""),
    "v11-list": (a_v11_checkout, ("st-arc", "list"), 2, ARCS_NEED_SCHEMA_2, ""),
    "v11-rotate": (a_v11_checkout, ("st-rotate", "--dry-run"), 0,
                   "session-log.md has 0 session entries (threshold: 1) — no rotation needed.\n", ""),
    "v11-harvest": (a_v11_checkout, ("st-harvest",), 0, FIRST_COMMIT,
                    NO_HANDOFF_YET.split("\n", 1)[1]),
    "setting-claude-summary": (a_checkout_whose_git_config_names_claude, ("st-resume",), 0,
                               "status kept in .claude\n", ""),
    "setting-tracking-summary": (a_checkout_whose_git_config_names_tracking, ("st-resume",), 0,
                                 "status kept in .tracking\n", ""),
    "setting-tracking-list": (a_checkout_whose_git_config_names_tracking, ("st-arc", "list"), 0, LIST_IN_REPO, ""),
    "external-summary": (a_checkout_with_an_external_store, ("st-resume",), 0, "status kept in the store\n", ""),
    "external-arc-summary": (a_checkout_with_an_external_store, ("st-resume", ALPHA), 0,
                             f"{ALPHA_HEADER}\nstatus kept in the store\n", ""),
    "external-list": (a_checkout_with_an_external_store, ("st-arc", "list"), 0, LIST_EXTERNAL, ""),
}


# ---- when ----------------------------------------------------------------------------------------------

NO_ARC_PAYLOAD = "---\nsession_title: Second\n---\n## role: log-entry\n\n### summary\nDone.\n\n### what_was_done\n" \
                 "- worked\n\n### next\n- more\n"
ARC_PAYLOAD = "---\nsession_title: Second\n---\n## role: log-entry\n\n### summary\nDone.\n\n### what_was_done\n" \
              "- worked\n"
AMEND_PAYLOAD = "---\n---\n## role: backlog\n\n- [ ] ZA-7 filed\n"


def when_a_handoff_is_staged(world: World, arc=NO_ARC, *, amend: bool = False, cwd: Path = None,
                             named: tuple = ()) -> Answer:
    """`st-handoff --payload` for ``arc`` (`NO_ARC`: outside any); ``amend``: an arc's amend that files a task;
    ``named``: the `--registry` flag, when the register is named."""
    text = AMEND_PAYLOAD if amend else (ARC_PAYLOAD if arc else NO_ARC_PAYLOAD)
    flags = [*(["--arc", arc] if arc else []), *(["--amend"] if amend else []), *named]
    return world.run("st-handoff", "--payload", str(world.payload(text)), *flags, cwd=cwd)


def when_the_run_is_promoted(world: World, staged: Answer, *, cwd: Path = None, named: tuple = ()) -> Answer:
    return world.run("st-handoff", "--id", staged.result["handle"], *named, cwd=cwd)


def when_st_arc(world: World, *args: str, cwd: Path = None) -> Answer:
    return world.run("st-arc", *args, cwd=cwd)


def when_st_resume(world: World, *args: str, cwd: Path = None) -> Answer:
    return world.run("st-resume", *args, cwd=cwd)


def when_st_harvest(world: World, *args: str) -> Answer:
    return world.run("st-harvest", *args)


def when_st_rotate(world: World) -> Answer:
    return world.run("st-rotate", "--dry-run")


def when_init_points_the_clone_away(world: World, cwd: Path = None) -> Answer:
    """`st-tracking init --external` naming a new folder beside the project."""
    return world.run("st-tracking", "init", "--external", str(world.base / "new-store"), cwd=cwd)


def the_git_processes_of(world: World, command) -> list:
    """The git processes ``command`` (a callable on the world) started, as the logging `git` wrote them: the world's
    folder written `<world>`, every full hash `<sha>`. The log is emptied first; a command that failed cost nothing
    worth comparing."""
    _write(world.git_log, "")
    answer = command(world)
    assert answer.rc == 0, answer
    text = world.git_log.read_text(encoding="utf-8").replace(str(world.base.resolve()), "<world>")
    return A_HASH.sub("<sha>", text).splitlines()


# ---- what is there -------------------------------------------------------------------------------------

def _files_below(folder: Path) -> dict:
    """Every file below ``folder`` by its path, with its bytes — the ignored ones included."""
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob("*")) if path.is_file()}


def what_the_folder_holds(world: World, folder: str) -> dict:
    """``folder``'s files, bytes and all (its ignored `local/` included), and what git says of it."""
    status = world.git("status", "--porcelain", "--ignored", "--untracked-files=all", "--", folder)
    return {"files": _files_below(world.project / folder), "git status": status}


# ---- which folder wins: what lies on disk, for `resolve_roots` in this process ----------------------------------

#: What a folder holds, as the lookup sees it.
A_REGISTER, A_SCHEMA_1_REGISTER, NO_REGISTER = "a register", "a schema-1 register", "no register"
A_REGISTER_THAT_DOES_NOT_PARSE, A_FOLDER_WHERE_THE_REGISTER_GOES = "a register that does not parse", "a folder there"
A_LINK_TO_NOTHING, A_LOOP_WHERE_IT_GOES = "a dangling link there", "a symlink loop there"
A_LINK_TO_CLAUDES, A_DEVICE_WHERE_IT_GOES = "a link there to the other folder's", "a device there"
A_FILE_NAMED_SO, A_LINK_TO_ITSELF = "no folder but a file", "no folder but a symlink loop"
LINKED_TO = {A_LINK_TO_NOTHING: "gone.yaml", A_LOOP_WHERE_IT_GOES: "registry.yaml",
             A_LINK_TO_CLAUDES: "../../.claude/handoff/registry.yaml", A_DEVICE_WHERE_IT_GOES: os.devnull}
NO_SETTING = None
ON_DISK = {A_REGISTER: REGISTRY, A_SCHEMA_1_REGISTER: REGISTRY_V1, A_REGISTER_THAT_DOES_NOT_PARSE: "version: [2\n"}


def a_project_holding(tmp_path: Path, **folders: str) -> Path:
    """A project folder (no git) whose in-repo folders hold what ``folders`` says — ``tracking=``, ``claude=`` —
    each one of `A_REGISTER`, `A_SCHEMA_1_REGISTER`, `A_REGISTER_THAT_DOES_NOT_PARSE`, `NO_REGISTER` (the folder
    alone), `A_FOLDER_WHERE_THE_REGISTER_GOES`, one of `LINKED_TO`'s, or — in the folder's own place —
    `A_FILE_NAMED_SO` or `A_LINK_TO_ITSELF`."""
    project = tmp_path / "proj"
    project.mkdir()
    for name, holds in folders.items():
        _put_on_disk(project / f".{name}", holds)
    return project


def _put_on_disk(folder: Path, holds: str) -> None:
    """``folder`` made as ``holds`` says (see `a_project_holding`)."""
    register = folder / "handoff" / "registry.yaml"
    if holds == A_FILE_NAMED_SO:
        _write(folder, "not a folder\n")
    elif holds == A_LINK_TO_ITSELF:
        folder.symlink_to(folder.name)
    elif holds == A_FOLDER_WHERE_THE_REGISTER_GOES:
        register.mkdir(parents=True)
    else:
        register.parent.mkdir(parents=True)
        _put_the_register(register, holds)


def _put_the_register(register: Path, holds: str) -> None:
    if holds in LINKED_TO:
        register.symlink_to(LINKED_TO[holds])
    elif holds != NO_REGISTER:
        _write(register, ON_DISK[holds])


def the_roots_found(project: Path, setting) -> object:
    """``resolve_roots`` for ``project`` with ``setting`` — ``None``, or ``(GIT_CONFIG | ENVIRONMENT, value)`` where
    the value is a path below the project's parent folder, or `""` — and no other setting."""
    kind, value = setting or (None, None)
    spelled = None if value is None else (value if value == "" else str(project.parent / value))
    environ = {"SESSION_TRACKING_ROOT": spelled} if kind == ENVIRONMENT else {}
    return resolve_roots(project, environ=environ, git_config=lambda _: spelled if kind == GIT_CONFIG else None)


#: B1-B16 of the measurement (T-171 step 0), as the lookup alone sees them: ``(what each folder holds, the setting,
#: the root's folder below the project's parent, its source, the register that lies unread — or None)``. B15 (a
#: folder in another letter case) and B16 (a folder git ignores) are not the lookup's: it asks the disk for one file.
WHICH_FOLDER_WINS = {
    "B1-claude-schema-1": (dict(claude=A_SCHEMA_1_REGISTER), NO_SETTING, "proj/.claude", None, None),
    "B2-claude": (dict(claude=A_REGISTER), NO_SETTING, "proj/.claude", None, None),
    "B3-tracking": (dict(tracking=A_REGISTER), NO_SETTING, "proj/.tracking", None, None),
    "B4-tracking-and-claude-schema-1": (dict(tracking=A_REGISTER, claude=A_SCHEMA_1_REGISTER), NO_SETTING,
                                        "proj/.tracking", None, "proj/.claude/handoff/registry.yaml"),
    "B5-both": (dict(tracking=A_REGISTER, claude=A_REGISTER), NO_SETTING, "proj/.tracking", None,
                "proj/.claude/handoff/registry.yaml"),
    "B6-tracking-schema-1": (dict(tracking=A_SCHEMA_1_REGISTER), NO_SETTING, "proj/.tracking", None, None),
    "B7-both-schema-1": (dict(tracking=A_SCHEMA_1_REGISTER, claude=A_SCHEMA_1_REGISTER), NO_SETTING,
                         "proj/.tracking", None, "proj/.claude/handoff/registry.yaml"),
    "B8-a-tracking-folder-without-one": (dict(tracking=NO_REGISTER, claude=A_REGISTER), NO_SETTING, "proj/.claude",
                                         None, None),
    "B9-nothing": ({}, NO_SETTING, "proj/.claude", None, None),
    "B10-one-that-does-not-parse": (dict(tracking=A_REGISTER_THAT_DOES_NOT_PARSE, claude=A_REGISTER), NO_SETTING,
                                    "proj/.tracking", None, "proj/.claude/handoff/registry.yaml"),
    "B11-a-folder-where-it-goes": (dict(tracking=A_FOLDER_WHERE_THE_REGISTER_GOES, claude=A_REGISTER), NO_SETTING,
                                   "proj/.claude", None, None),
    "B12-git-config-names-claude": (dict(tracking=A_REGISTER, claude=A_REGISTER), (GIT_CONFIG, "proj/.claude"),
                                    "proj/.claude", FROM_GIT_CONFIG, None),
    "B13-git-config-names-tracking": (dict(tracking=A_REGISTER, claude=A_REGISTER), (GIT_CONFIG, "proj/.tracking"),
                                      "proj/.tracking", FROM_GIT_CONFIG, None),
    "B13-the-environment-names-tracking": (dict(tracking=A_REGISTER, claude=A_REGISTER),
                                           (ENVIRONMENT, "proj/.tracking"), "proj/.tracking", FROM_ENV, None),
    "B14-git-config-names-a-store": (dict(tracking=A_REGISTER), (GIT_CONFIG, "store"), "store", FROM_GIT_CONFIG,
                                     None),
    "an-empty-environment-falls-through": (dict(tracking=A_REGISTER, claude=A_REGISTER), (ENVIRONMENT, ""),
                                           "proj/.tracking", None, "proj/.claude/handoff/registry.yaml"),
    "an-empty-git-config-falls-through": (dict(tracking=A_REGISTER, claude=A_REGISTER), (GIT_CONFIG, ""),
                                          "proj/.tracking", None, "proj/.claude/handoff/registry.yaml"),
    "a-claude-without-a-register-beside-it": (dict(tracking=A_REGISTER, claude=NO_REGISTER), NO_SETTING,
                                              "proj/.tracking", None, None),
    "a-folder-where-claudes-register-goes": (dict(tracking=A_REGISTER, claude=A_FOLDER_WHERE_THE_REGISTER_GOES),
                                             NO_SETTING, "proj/.tracking", None, None),
    "a-symlink-loop-where-claudes-register-goes": (dict(tracking=A_REGISTER, claude=A_LOOP_WHERE_IT_GOES),
                                                   NO_SETTING, "proj/.tracking", None, None),
    "a-dangling-link-where-it-goes": (dict(tracking=A_LINK_TO_NOTHING, claude=A_REGISTER), NO_SETTING,
                                      "proj/.claude", None, None),
    "a-device-where-it-goes": (dict(tracking=A_DEVICE_WHERE_IT_GOES, claude=A_REGISTER), NO_SETTING,
                               "proj/.claude", None, None),
    "trackings-register-a-link-to-claudes": (dict(tracking=A_LINK_TO_CLAUDES, claude=A_REGISTER), NO_SETTING,
                                             "proj/.tracking", None, None),
    "a-tracking-that-is-a-file": (dict(tracking=A_FILE_NAMED_SO, claude=A_REGISTER), NO_SETTING, "proj/.claude",
                                  None, None),
    "a-tracking-that-is-a-symlink-loop": (dict(tracking=A_LINK_TO_ITSELF, claude=A_REGISTER), NO_SETTING,
                                          "proj/.claude", None, None),
}


# ---- a checkout holding only `.tracking/`, through the commands ---------------------------------------------------

def a_checkout_with_tracking(tmp_path: Path, engine: Path) -> World:
    """`.tracking/` holding schema 2, nothing configured, no `.claude/`."""
    return given_a_checkout(tmp_path, engine, TRACKING_S2)


def a_checkout_with_both(tmp_path: Path, engine: Path, *, on: str = ALPHA) -> World:
    """`.tracking/` and `.claude/`, each holding schema 2, nothing configured: `.tracking/` is read."""
    return given_a_checkout(tmp_path, engine, TRACKING_S2, CLAUDE_S2, on=on)


#: Each reader in a checkout holding `.tracking/` alone: ``(argv, exit code, stdout, stderr)``.
READ_IN_TRACKING = {
    "summary": (("st-resume",), 0, "status kept in .tracking\n", ""),
    "an-arcs-summary": (("st-resume", ALPHA), 0, f"{ALPHA_HEADER}\nstatus kept in .tracking\n", ""),
    "region": (("st-resume", "--region", "status"), 0, "base: f5a741332b4e1731\nstatus kept in .tracking\n", ""),
    "list": (("st-arc", "list"), 0, LIST_IN_REPO, ""),
    "harvest-for-an-arc": (("st-harvest", "--arc", ALPHA), 0, FIRST_COMMIT, NO_HANDOFF_YET),
    "rotate": (("st-rotate", "--dry-run"), 2, "", NO_ROTATION_UNDER_SCHEMA_2),
}

#: The git processes three commands start in a `.claude/` checkout, as the engine before the slice started them
#: (measured on `ec56028`) on a disk that tells letter case apart — on one that ignores it, `st-arc list` and a stage
#: also list the index (`ls-files -z`, T-194), so the test skips there: the folder each runs in, then its arguments.
#: Reversed on purpose at step 4.2 (contract 1, T-227 (a)): a stage asks the clean check of the files its payload
#: writes — ONE `git status` for all of them, its last line; one per path would be a line per path.
GIT_AS_BEFORE = {
    "summary": ("<world>/work/proj | rev-parse --show-toplevel",
                "<world>/work/proj | config --local --get sessiontracking.root"),
    "list": ("<world>/work/proj | rev-parse --show-toplevel",
             "<world>/work/proj | config --local --get sessiontracking.root",
             "<world>/work/proj | for-each-ref --format=%(refname)%00%(symref) refs/heads refs/remotes",
             "<world>/work/proj | cat-file --batch",
             "<world>/work/proj | cat-file --batch",
             "<world>/work/proj | for-each-ref --format=%(refname)%00%(symref) refs/heads refs/remotes"),
    "an-arcs-stage": ("<world>/work/proj | rev-parse --show-toplevel",
                      "<world>/work/proj | config --local --get sessiontracking.root",
                      "<world>/work/proj | symbolic-ref --quiet --short HEAD",
                      "<world>/work/proj | for-each-ref --format=%(refname)%00%(symref) refs/heads refs/remotes",
                      "<world>/work/proj | cat-file --batch",
                      "<world>/work/proj | status --porcelain -- .claude/arcs/alpha/sessions .claude/arcs/alpha/arc.yaml"),
}


def _ignores_letter_case(folder: Path) -> bool:
    """Whether ``folder``'s disk takes a name in another letter case for the same file (asked of a new file there)."""
    probe = folder / "case-probe"
    probe.write_bytes(b"")
    return (folder / "CASE-PROBE").exists()


#: The same three, as a callable on the world.
COSTED = {"summary": lambda world: when_st_resume(world), "list": lambda world: when_st_arc(world, "list"),
          "an-arcs-stage": lambda world: when_a_handoff_is_staged(world, ALPHA)}


# ---- the places the line is said, and the commands that stay silent -------------------------------------------

def _staged_and_promoted(world: World, arc, *, amend: bool = False) -> list:
    staged = when_a_handoff_is_staged(world, arc, amend=amend)
    return [staged, when_the_run_is_promoted(world, staged)]


#: Each place a command says its warnings (AB-D33 (1)): ``(the branch it runs on, what is run — the answers whose JSON
#: carries the warnings)``.
WHERE_WARNINGS_ARE_SAID = {
    "a-handoff-outside-any-arc": (MAIN, lambda world: _staged_and_promoted(world, NO_ARC)),
    "an-arcs-handoff": (ALPHA, lambda world: _staged_and_promoted(world, ALPHA)),
    "an-arcs-amend": (ALPHA, lambda world: _staged_and_promoted(world, ALPHA, amend=True)),
    "start": (ALPHA, lambda world: [when_st_arc(world, "start", *A_NEW_ARC, "--from", MAIN)]),
    "start-in-a-worktree": (ALPHA, lambda world: [when_st_arc(world, "start", *A_NEW_ARC, "--from", MAIN,
                                                              "--worktree")]),
    "adopt": (OTHER, lambda world: [when_st_arc(world, "adopt", *A_NEW_ARC)]),
    "bind": (OTHER, lambda world: [when_st_arc(world, "bind", ALPHA)]),
    "bind-unchanged": (ALPHA, lambda world: [when_st_arc(world, "bind", ALPHA)]),
    "close": (ALPHA, lambda world: [when_st_arc(world, "close", ALPHA)]),
}
#: A branch whose tree holds `.tracking/` alone, beside branches that hold both folders.
WITH_ONE_FOLDER = "one"
#: ``(the branch `start` is run on, its branch point, the warnings it says)``.
START_SPEAKS_OF = {"both-from-a-point-with-one": (ALPHA, WITH_ONE_FOLDER, [TWO_REGISTERS]),
                   "one-from-a-point-with-both": (WITH_ONE_FOLDER, MAIN, [])}
#: The commands that say nothing of a second register, by the user's ruling: ``(argv)`` each, read-only.
THE_SILENT_ONES = {
    "list": ("st-arc", "list"),
    "region": ("st-resume", "--region", "status"),
    "an-arcs-region": ("st-resume", "--region", "arc-status", "--arc", ALPHA),
    "harvest-for-an-arc": ("st-harvest", "--arc", ALPHA),
    "harvest": ("st-harvest",),
}


# Where ONE register is read — the controls of the line: no second register, or a setting that names the root.

def one_register_in_tracking(tmp_path: Path, engine: Path) -> World:
    return a_checkout_with_tracking(tmp_path, engine)


def one_register_in_claude(tmp_path: Path, engine: Path) -> World:
    return a_checkout_with_claude(tmp_path, engine)


def both_with_the_environment_naming_tracking(tmp_path: Path, engine: Path) -> World:
    world = a_checkout_with_both(tmp_path, engine)
    given_the_root_named_by(world, ENVIRONMENT, world.project / TRACKING)
    return world


def both_with_git_config_naming_claude(tmp_path: Path, engine: Path) -> World:
    world = a_checkout_with_both(tmp_path, engine)
    given_the_root_named_by(world, GIT_CONFIG, world.project / CLAUDE)
    return world


def tracking_beside_a_claude_of_settings(tmp_path: Path, engine: Path) -> World:
    """`.claude/` holds the harness's own settings and no register: a repository once its tracking has moved."""
    world = a_checkout_with_tracking(tmp_path, engine)
    given_claude_holds_its_settings_alone(world)
    return world


def tracking_a_link_to_claude(tmp_path: Path, engine: Path) -> World:
    """`.tracking` is a symbolic link to `.claude`, committed: one register under two names."""
    world = a_checkout_with_claude(tmp_path, engine)
    given_a_link_committed(world, TRACKING, CLAUDE)
    return world


def claudes_register_a_link_to_trackings(tmp_path: Path, engine: Path) -> World:
    """`.claude/handoff/registry.yaml` is a symbolic link to `.tracking/`'s, committed: one register, two names."""
    world = a_checkout_with_tracking(tmp_path, engine)
    given_a_link_committed(world, f"{CLAUDE}/handoff/registry.yaml", f"../../{TRACKING}/handoff/registry.yaml")
    return world


ONE_REGISTER_READ = [one_register_in_tracking, one_register_in_claude, both_with_the_environment_naming_tracking,
                     both_with_git_config_naming_claude, tracking_beside_a_claude_of_settings,
                     tracking_a_link_to_claude, claudes_register_a_link_to_trackings]


def every_place_on_alpha(world: World) -> list:
    """The summary, an arc's handoff staged and promoted, a bind that changes nothing, then the close."""
    return [when_st_resume(world, ALPHA), *_staged_and_promoted(world, ALPHA), when_st_arc(world, "bind", ALPHA),
            when_st_arc(world, "close", ALPHA)]


#: A sync tool's copy of the no-arc sessions' `LATEST`: an arc's handoff and summary, `start` and `adopt` go on
#: beside it and warn of it.
#: An entry as the engine reads one: a file of an entry's name that is none would stop the next handoff (T-282).
AN_ENTRY = ("---\nhandle: {handle}\ntitle: First\nwritten: 2026-01-01T00:00:00+00:00\nsummary: |-\n  the first\n---\n")
COPY_OF_LATEST = "sessions/LATEST-LAPTOP"
WHAT_TO_DO = ("A sync tool keeps both versions of a file it cannot merge, and this command cannot tell which is "
              "right. Ask the user which version is right, put it in the owned file and commit that, then move the "
              "copy out of the folder — or commit the copy itself, when it is a file of the user's own.")
THE_COPY_WARNING = ("1 conflicted copy of tracking files this command does not stop for, but a handoff that uses them "
                    "will: {world}/work/proj/.tracking/sessions/LATEST-LAPTOP is a copy of "
                    "{world}/work/proj/.tracking/sessions/LATEST (the sessions outside any arc). " + WHAT_TO_DO)
THE_DEFAULT_BRANCH_WARNING = (
    "'other' is the remote's default branch: every handoff here that names no arc is refused until arc 'gamma' "
    "closes or is bound to another branch (`st-arc bind gamma` there).")


def given_a_copy_of_latest_in(world: World, folder: str) -> None:
    """A sync tool's copy of ``folder``'s `sessions/LATEST`, untracked."""
    _write(world.project / folder / COPY_OF_LATEST, "001-first\n")


def given_the_register_moved_aside(world: World, folder: str) -> None:
    """``folder``'s register renamed out of the checkout, inside the world — the rest of the folder stays."""
    (world.project / folder / "handoff" / "registry.yaml").rename(world.base / "registry-moved-aside.yaml")


def the_copy_warning(world: World) -> str:
    return THE_COPY_WARNING.replace("{world}", str(world.base))


#: Where the line meets the other warnings: ``(the branch, what is run, the other warnings — of the world — in their
#: order)``, in a checkout holding both registers, a copy of `.tracking/`'s `sessions/LATEST` and `origin/HEAD` at
#: `other`.
BEFORE_THE_OTHER_WARNINGS = {
    "adopt": (OTHER, lambda world: [when_st_arc(world, "adopt", *A_NEW_ARC)],
              lambda world: (THE_DEFAULT_BRANCH_WARNING, the_copy_warning(world))),
    "start": (ALPHA, lambda world: [when_st_arc(world, "start", *A_NEW_ARC, "--from", MAIN)],
              lambda world: (the_copy_warning(world),)),
    "an-arcs-handoff": (ALPHA, lambda world: _staged_and_promoted(world, ALPHA),
                        lambda world: (the_copy_warning(world),)),
}

#: The summary where both registers lie: ``(its argv, a copy planted, the lines it prints)``.
SUMMARY_WITH_THE_LINE = {
    "no-arc": ((), False, ("! " + TWO_REGISTERS, "status kept in .tracking")),
    "an-arc": ((ALPHA,), False, ("! " + TWO_REGISTERS, ALPHA_HEADER, "status kept in .tracking")),
    "an-arc-beside-a-copy": ((ALPHA,), True, ("! " + TWO_REGISTERS, "! " + THE_COPY_WARNING, ALPHA_HEADER,
                                               "status kept in .tracking")),
}


def what_the_silent_ones_say(world: World) -> list:
    """``(world, answer)`` of each command of `THE_SILENT_ONES`, then of an `--abort` of an arc's staged run."""
    said = [(world, world.run(*argv)) for argv in THE_SILENT_ONES.values()]
    staged = when_a_handoff_is_staged(world, ALPHA)
    return [*said, (world, world.run("st-handoff", "--abort", staged.result["handle"]))]


# ---- the sentences that say where -------------------------------------------------------------------------------

def _as_json_error(sentence: str) -> str:
    return json.dumps({"status": "error", "reason": sentence}) + "\n"


def found_refusal(why: str) -> str:
    """AB-D10's refusal of a schema-1 register in a `.tracking/` the lookup found, the world's folder `{world}`."""
    return (f"the tracking root is {{world}}/work/proj/.tracking, found because it holds a register "
            f"({{world}}/work/proj/.tracking/handoff/registry.yaml), but {why}, whose file: paths are fixed at "
            f"{{world}}/work/proj/.claude — the handoff would write to both places. Move that register to schema 2, "
            f"whose paths hang off the tracking root, or move it out of .tracking/ if it is not this repository's.")


def settings_refusal(why: str) -> str:
    """The same refusal where a setting names `.tracking/` — as the engine before the slice said it, byte for byte."""
    return (f"the tracking root resolves to {{world}}/work/proj/.tracking, but {why}, whose file: paths are fixed at "
            f"{{world}}/work/proj/.claude — the handoff would write to both places. Unset $SESSION_TRACKING_ROOT and "
            f"`git config --local --unset sessiontracking.root`, or move this repository's register to schema 2, "
            f"whose paths hang off the tracking root.")


def named_registers_refusal(_why: str) -> str:
    """The same refusal where the schema-1 register is another one than the found root's, given by name (AB-D33 (6))."""
    return ("the tracking root is {world}/work/proj/.tracking, found because it holds a register "
            "({world}/work/proj/.tracking/handoff/registry.yaml), but the register named, "
            "{world}/work/proj/.claude/handoff/registry.yaml, is schema 1, whose file: paths are fixed at "
            "{world}/work/proj/.claude — the handoff would write to both places. Name a schema-2 register, or none: the "
            "checkout's own is then used.")


#: `.claude/`'s register, named on the command line; and the found root's OWN, named in another spelling.
NAMING_CLAUDES = ("--registry", f"{CLAUDE}/handoff/registry.yaml")
NAMING_THE_ROOTS_OWN = ("--registry", f"{CLAUDE}/../{TRACKING}/handoff/registry.yaml")
#: The commands that take a register by name and can refuse one: ``(argv, what each answers for a sentence)``.
REFUSE_A_NAMED_REGISTER = {
    "st-resume": (("st-resume",), lambda said: (2, "", f"st-resume: {said(SCHEMA_1)}\n")),
    "st-resume-region": (("st-resume", "--region", "status"),
                         lambda said: (2, "", f"st-resume: {said(SCHEMA_1)}\n")),
    "st-handoff": (("st-handoff", "--abort", "no-such-handle"), lambda said: (2, _as_json_error(said(SCHEMA_1)), "")),
}


CANNOT_BE_TOLD = ("whether {world}/work/proj/.tracking holds a register cannot be told (Permission denied): make the "
                  "folder readable, or name the tracking root with a setting")
#: Every command that resolves a root with no setting, and how it refuses: ``(argv, exit code, stdout, stderr)``.
REFUSED_WHERE_IT_CANNOT_BE_TOLD = {
    "summary": (("st-resume",), 2, "", f"st-resume: {CANNOT_BE_TOLD}\n"),
    "region": (("st-resume", "--region", "status"), 2, "", f"st-resume: {CANNOT_BE_TOLD}\n"),
    "list": (("st-arc", "list"), 2, _as_json_error(CANNOT_BE_TOLD), ""),
    "handoff": (("st-handoff", "--abort", "no-such-handle"), 2, _as_json_error(CANNOT_BE_TOLD), ""),
    "rotate": (("st-rotate", "--dry-run"), 2, "", f"st-rotate: {CANNOT_BE_TOLD}\n"),
    "harvest-for-an-arc": (("st-harvest", "--arc", ALPHA), 2, "", f"st-harvest: {CANNOT_BE_TOLD}\n"),
    "init": (("st-tracking", "init", "--external", "{world}/new-store"), 2, _as_json_error(CANNOT_BE_TOLD), ""),
}
#: Which folder of `.tracking/` cannot be opened.
SHUT = {"the-folder": TRACKING, "its-handoff-folder": f"{TRACKING}/handoff"}


SCHEMA_1 = "this repository's register is schema 1"
ROTATION_SCHEMA_1 = "st-rotate runs register schema 1 only"


#: AB-D10's refusal as each command says it: ``(argv, exit code, stdout, stderr)`` for a sentence.
REFUSED_BY = {
    "st-resume": (("st-resume",), lambda said: (2, "", f"st-resume: {said(SCHEMA_1)}\n")),
    "st-rotate": (("st-rotate", "--dry-run"), lambda said: (2, "", f"st-rotate: {said(ROTATION_SCHEMA_1)}\n")),
    "st-handoff": (("st-handoff", "--abort", "no-such-handle"), lambda said: (2, _as_json_error(said(SCHEMA_1)), "")),
}
#: How the root holding a schema-1 register was taken, and the refusal's words for it: a setting's (as before the
#: slice) or the lookup's.
HOW_THE_ROOT_WAS_TAKEN = {"git-config": (GIT_CONFIG, settings_refusal), "environment": (ENVIRONMENT, settings_refusal),
                          "found": (NO_SETTING, found_refusal)}
SHARED_ROOT_REFUSAL = (
    "the tracking root is set by git config sessiontracking.root — one absolute path, and every worktree of this "
    "clone shares it, so the new worktree's arc would be written into this checkout's folder. --worktree needs an "
    "in-repo root that no setting names, so that each worktree finds its own .tracking/ or .claude/, or an external "
    "tracking store (`st-tracking init --external <path>`), which every worktree shares by design.")


def tracks_in_repo(folder: str) -> str:
    """`init`'s refusal of a checkout that tracks in ``folder``, the world's folder `{world}`."""
    return (f"this clone tracks in-repo: {{world}}/work/proj/{folder}/handoff/registry.yaml exists. A pointer to "
            f"{{world}}/new-store would send every st-* command of this clone to a folder with no register; init "
            f"does not move a repository's tracking.")


#: Where a summary's config comes from (4.6), with what its messages name: ``(the root — a folder of the project, or
#: the external store —, the flags, the register named, the resume.yaml named)``; `{world}` is the world's folder.
EXTERNAL = "an external store"
FROM_FLAGS = ("--registry", "docs/reg.yaml", "--config", "{world}/elsewhere/resume.yaml")
CONFIG_STATES = {
    "under-claude": (CLAUDE, (), ".claude/handoff/registry.yaml", ".claude/resume.yaml"),
    "under-a-found-tracking": (TRACKING, (), ".tracking/handoff/registry.yaml", ".tracking/resume.yaml"),
    "under-an-external-store": (EXTERNAL, (), "{world}/One Drive/proj/handoff/registry.yaml",
                                "{world}/One Drive/proj/resume.yaml"),
    "named-by-flags": (TRACKING, FROM_FLAGS, "docs/reg.yaml", "{world}/elsewhere/resume.yaml"),
    "named-by-resume-yaml": (TRACKING, (), "docs/reg.yaml", ".tracking/resume.yaml"),
}


def given_a_config(tmp_path: Path, engine: Path, state: str, resume_yaml: str, registry: str) -> World:
    """The world of ``state`` (`CONFIG_STATES`) whose resume.yaml holds ``resume_yaml`` and whose register — wherever
    the state says the summary reads it — holds ``registry``; neither committed."""
    root, flags, _, _ = CONFIG_STATES[state]
    world = a_checkout_with_an_external_store(tmp_path, engine) if root == EXTERNAL else given_a_checkout(
        tmp_path, engine, (root, 2))
    folder = world.store if root == EXTERNAL else world.project / root
    named_elsewhere = state in ("named-by-flags", "named-by-resume-yaml")
    pointer = "registry: docs/reg.yaml\n" if state == "named-by-resume-yaml" else ""
    _write(world.project / "docs" / "reg.yaml" if named_elsewhere else folder / "handoff" / "registry.yaml", registry)
    _write(world.base / "elsewhere" / "resume.yaml" if flags else folder / "resume.yaml", resume_yaml + pointer)
    return world


def the_root_of(world: World, state: str) -> str:
    """The tracking root of ``state``'s world, as a message spells it."""
    root = CONFIG_STATES[state][0]
    return str(world.store if root == EXTERNAL else world.project / root)


def no_such_role(register: str, resume_config: str) -> str:
    """resume's message for a step naming a role the register lacks (T-161), naming the two files."""
    return (f"st-resume: resume step names register role 'nosuch', which this repo's register does not define. "
            f"Either add it to {register}:\n  nosuch:\n    scope: shared\n    file: <path-to-the-file-holding-the-block>\n"
            f"    locator: {{type: ref_block, key: nosuch}}\n    write_mode: nomodel\n    used_by: [read]\n"
            f"...or drop the step from {resume_config} if this repo has no such block.\n")


def no_arc_scoped_role(register: str, sessions: str) -> str:
    """An arc's summary whose `log_next` names no role, under a register with no arc-scoped role (T-161)."""
    return (f"{ALPHA_HEADER}\n## 2026-01-01 - ZA#1: First\n(arc 'alpha' keeps its Next in its context file, and this "
            f"log_next step names no role to read it from: add `role:` naming the arc-scoped role that holds it — this "
            f"register has no arc-scoped role: add one to {register})\n")


#: resume's two config messages (T-161): ``(resume.yaml, the register, the arguments, what it answers — from the
#: register named, the resume.yaml named and the tracking root)``.
CONFIG_MESSAGES = {
    "a-role-no-register-defines": (RESUME_NAMING_NO_SUCH_ROLE, REGISTRY, (),
                                   lambda register, resume_config, root: (2, "", no_such_role(register, resume_config))),
    "no-arc-scoped-role": (RESUME_WITH_A_BARE_LOG_NEXT, REGISTRY_WITHOUT_ARC_ROLES, (ALPHA,),
                           lambda register, resume_config, root: (0, no_arc_scoped_role(register, root), "")),
}


def the_flags_of(world: World, state: str) -> list:
    """``state``'s flags (`CONFIG_STATES`), the world's folder filled in."""
    return [flag.replace("{world}", str(world.base)) for flag in CONFIG_STATES[state][1]]


# ---- then: the verdicts ----------------------------------------------------------------------------------

def it_answered(world: World, answer: Answer, rc: int, out: str, err: str) -> None:
    """The exit code, stdout and stderr, each WHOLE, as ``rc``, ``out`` and ``err`` spell them — the world's folder
    written `{world}` (filled by replacement: the literals hold JSON braces)."""
    filled_out = out.replace("{world}", str(world.base))
    filled_err = err.replace("{world}", str(world.base))
    assert (answer.rc, answer.out, answer.err) == (rc, filled_out, filled_err), answer


#: A `Register` no file was loaded for: it counts as the root's own.
THE_ROOTS_OWN_REGISTER = Register({}, version=2)


def the_lookup_answered(roots, project: Path, folder: str, source, unread) -> None:
    """``resolve_roots``' answer: the root's folder and the setting that named it (``None``: found by looking),
    whether it is the default root (`.claude` alone is), and the register that lies unread — each path written
    below the project's parent folder, as `WHICH_FOLDER_WINS` writes them. The unread register is asked inside: the
    engine before the slice has no such question, and its absence fails this verdict, not the file's collection."""
    from sessiontracking.roots import unread_register

    actual = (roots.tracking, roots.source, roots.is_default, unread_register(roots, THE_ROOTS_OWN_REGISTER))
    expected_unread = None if unread is None else project.parent / unread
    expected = (project.parent / folder, source, folder == "proj/.claude", expected_unread)
    assert actual == expected, f"Unexpected roots: {roots}"


def _said_the_line_once(answer: Answer, others: tuple, on_stderr: bool) -> None:
    """One answer: exit 0, its JSON warnings the line then ``others``, the line once in stdout — and on stderr, as
    `! <line>`, once when ``on_stderr`` and never otherwise."""
    said_on_stderr = int(on_stderr)
    assert (answer.rc, answer.result["warnings"], answer.out.count(TWO_REGISTERS),
            answer.err.splitlines().count("! " + TWO_REGISTERS), answer.err.count(TWO_REGISTERS)) == (
        0, [TWO_REGISTERS, *others], 1, said_on_stderr, said_on_stderr), answer


def it_said_the_line_once_first(answers: list, *others: str, on_stderr: bool = False) -> None:
    """Each of ``answers`` — one place's commands — says `TWO_REGISTERS` whole, exactly once and FIRST, before
    ``others`` (its other warnings, in order); a place that ran nothing proves nothing."""
    assert answers, "No answers provided to check."
    for answer in answers:
        _said_the_line_once(answer, others, on_stderr)


def _json_warnings(answer: Answer):
    """The JSON ``warnings`` of ``answer`` — or ``None`` when its stdout is no JSON object holding them (a summary
    is text). Never raises."""
    try:
        data = json.loads(answer.out)
    except ValueError:
        return None
    return data.get("warnings") if isinstance(data, dict) else None


def it_said_no_line(answers: list) -> None:
    """The control of the line: each of ``answers`` ended with exit 0, says `TWO_REGISTERS` nowhere, and — when it
    answers in JSON — lists no warning at all."""
    assert answers, "answers must not be empty"
    for answer in answers:
        assert (answer.rc, TWO_REGISTERS in answer.out + answer.err, _json_warnings(answer) or []) == (
            0, False, []), answer


def _pointer_is_set(world: World) -> bool:
    """Whether the clone's `git config --local sessiontracking.root` is set (git exits 1 for an unset key)."""
    return world.run("git", "config", "--local", "--get", "sessiontracking.root").rc == 0


def it_refused_to_point_the_clone_away(world: World, answer: Answer, folder: str) -> None:
    """`init --external` refused, in its sentence WHOLE, because the checkout tracks in ``folder``; the clone's
    pointer is not set and the store was not made."""
    expected_message = tracks_in_repo(folder).replace("{world}", str(world.base))
    assert (answer.rc, answer.result.get("status"), answer.result.get("reason"), _pointer_is_set(world),
            (world.base / "new-store").exists()) == (1, "pointer_error", expected_message, False, False), answer


def _paths_committed_at_head(world: World) -> list:
    """The paths of the commit at the project's HEAD."""
    return world.git("show", "--name-only", "--format=", "HEAD").splitlines()


def _all_below(paths: list, folder: str) -> bool:
    """Whether ``paths`` holds at least one path and every one lies below ``folder``."""
    return bool(paths) and all(path.startswith(folder + "/") for path in paths)


def it_wrote_only_below(world: World, folder: str, promoted: Answer) -> None:
    """The handoff ``promoted`` committed wrote below ``folder`` alone: its run directory is that folder's `local/`,
    every path of its commit lies below it, and no `.claude/` was made."""
    committed_paths = _paths_committed_at_head(world)
    assert (promoted.rc, promoted.result["status"],
            Path(promoted.result["run_dir"]).is_relative_to(world.project / folder / "local"),
            _all_below(committed_paths, folder), (world.project / CLAUDE).exists()) == (
        0, "committed", True, True, False), (committed_paths, promoted)


#: A run's handle, as a stage names it.
RUN_HANDLE = re.compile(r"handoff-\d{8}-\d{6}-[0-9a-f]{6}")


def _as_said(world: World, answer: Answer) -> tuple:
    """``answer`` as two worlds can compare it: the world's folder written `<world>`, every run handle `<handle>`."""
    def masked(text: str) -> str:
        return RUN_HANDLE.sub("<handle>", text.replace(str(world.base), "<world>"))
    return answer.rc, masked(answer.out), masked(answer.err)


def _says_the_line(answer: Answer) -> bool:
    return TWO_REGISTERS in answer.out + answer.err


def it_said_what_it_says_without_the_unread_register(said: list, said_without: list) -> None:
    """The commands that stay silent: each ``(world, answer)`` of ``said`` — a checkout holding both registers —
    equals its twin in ``said_without``, the same world with the second register moved aside, and none says the
    line."""
    assert said and len(said) == len(said_without), (said, said_without)
    assert [_as_said(*pair) for pair in said] == [_as_said(*pair) for pair in said_without]
    assert not any(_says_the_line(answer) for _, answer in said), said


def _mapped_to_claude(processes: list) -> list:
    """``processes`` with the folder's name `.tracking` written `.claude`, line by line."""
    return [process.replace(".tracking", ".claude") for process in processes]


def it_started_the_git_processes_of_its_twin(in_tracking: list, in_claude: list, as_before: tuple) -> None:
    """The lookup costs nothing: once `.tracking` is mapped to `.claude`, the processes a command started in a
    `.tracking/` checkout equal those of its `.claude/` twin, argument for argument and in order — and those equal
    ``as_before``, the list the engine before the slice started (an empty literal proves nothing)."""
    assert as_before, "as_before must not be empty"
    mapped, expected = _mapped_to_claude(in_tracking), list(as_before)
    assert (mapped, in_claude) == (expected, expected), (mapped, in_claude, expected)


# ---- what does not move (4.8) ------------------------------------------------------------------------------

@pytest.mark.parametrize("a_world, argv, rc, out, err", [pytest.param(*case, id=name) for name, case in AS_BEFORE.items()])
def test_where_no_tracking_folder_is_found_each_command_answers_as_before(tmp_path, engine, a_world, argv, rc, out, err):
    """A checkout with no `.tracking/` (schema 1 or 2), a root a setting names, and an external store answer each
    command as the engine before the slice did — stdout, stderr and exit code, byte for byte."""
    world = a_world(tmp_path, engine)

    answer = world.run(*argv)

    it_answered(world, answer, rc, out, err)


# ---- which folder wins ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("folders, setting, folder, source, unread",
                         [pytest.param(*case, id=name) for name, case in WHICH_FOLDER_WINS.items()])
def test_the_lookup_takes_the_folder_that_holds_a_register(tmp_path, folders, setting, folder, source, unread):
    """The lookup with neither setting naming a root takes `.tracking/` when its register is a file — whatever the
    register holds — else `.claude/`; a setting still wins, an empty one falls through; only a found `.tracking/`
    beside a `.claude/` register leaves one unread. The measured table B1-B16, in this process."""
    project = a_project_holding(tmp_path, **folders)

    roots = the_roots_found(project, setting)

    the_lookup_answered(roots, project, folder, source, unread)


@pytest.mark.parametrize("argv, rc, out, err", [pytest.param(*case, id=name) for name, case in READ_IN_TRACKING.items()])
def test_a_checkout_holding_only_tracking_is_read_there_by_every_reader(tmp_path, engine, argv, rc, out, err):
    """With nothing configured, a checkout holding only `.tracking/` is read there — the summary, an arc's,
    `--region`, `st-arc list`, `st-harvest --arc` — and `st-rotate` refuses its schema 2 as it refuses
    `.claude/`'s."""
    world = a_checkout_with_tracking(tmp_path, engine)

    answer = world.run(*argv)

    it_answered(world, answer, rc, out, err)


def test_a_handoff_from_a_checkout_holding_only_tracking_writes_there_alone(tmp_path, engine):
    """Its run directory, its entry and `sessions/LATEST` are all written below `.tracking/`, and no `.claude/` is
    made."""
    world = given_a_checkout(tmp_path, engine, TRACKING_S2, on=MAIN)

    staged = when_a_handoff_is_staged(world, NO_ARC)
    promoted = when_the_run_is_promoted(world, staged)

    it_wrote_only_below(world, TRACKING, promoted)


# ---- AB-D26's reason: every work tree finds its own folder ------------------------------------------------------

GAMMA_SUMMARY = "arc 'gamma' (ZZ): open, bound to branch 'gamma' — this checkout is on it.\nstatus kept in .tracking\n"


def test_a_worktree_started_from_a_tracking_checkout_hands_off_in_its_own_tracking(tmp_path, engine):
    """The new work tree, with nothing configured, finds its own `.tracking/`: the arc's handoff and its summary are
    there, and the first checkout's folder does not move."""
    world = given_a_checkout(tmp_path, engine, TRACKING_S2)
    before = what_the_folder_holds(world, TRACKING)

    started = when_st_arc(world, "start", *A_NEW_ARC, "--from", MAIN, "--worktree")
    tree = dataclasses.replace(world, project=Path(started.result["worktree"]))
    promoted = when_the_run_is_promoted(tree, when_a_handoff_is_staged(tree, "gamma"))
    summary = when_st_resume(tree, "gamma")

    assert started.result["status"] == "committed", started
    it_wrote_only_below(tree, TRACKING, promoted)
    it_answered(tree, summary, 0, GAMMA_SUMMARY, "")
    assert what_the_folder_holds(world, TRACKING) == before


# ---- a branch point that keeps the other folder ------------------------------------------------------------------

def then_the_arc_was_committed_below(world: World, started: Answer, folder: str) -> None:
    """An in-place `start` from a branch point that keeps its tracking files in ``folder`` — while the checkout it ran
    from keeps them in the other — committed, stands on `gamma`, and its commit lies below ``folder``/arcs/gamma: the
    arc landed in the BRANCH POINT's folder."""
    committed_paths = _paths_committed_at_head(world)
    assert (started.rc, started.result["status"], world.git("symbolic-ref", "--short", "HEAD"),
            _all_below(committed_paths, f"{folder}/arcs/gamma")) == (0, "committed", "gamma", True), (
        started, committed_paths)


def _branch_exists(world: World, name: str) -> bool:
    """Whether the project has a branch ``name``."""
    return world.run("git", "rev-parse", "--verify", "--quiet", f"refs/heads/{name}").rc == 0


def then_start_was_refused_and_left_nothing(world: World, refused: Answer, reason: str) -> None:
    """An in-place `start` refused at its branch point in ``reason``, WHOLE, after it had made and switched to its
    branch: no branch `gamma` is left, the checkout is back on `alpha`, and its work tree is clean."""
    assert (refused.rc, refused.result["status"], refused.result["reason"], _branch_exists(world, "gamma"),
            world.git("symbolic-ref", "--short", "HEAD"), world.git("status", "--porcelain")) == (
        1, "branch_error", reason, False, "alpha", ""), refused


SCHEMA_1_AT_THE_BRANCH_POINT = (
    "the branch point's register is schema 1 (old) — an arc lives on its branch, and arcs need register schema 2 "
    "there. Pass --from a commit whose register is schema 2.")


def test_start_from_a_branch_point_that_keeps_tracking_puts_the_arc_in_its_tracking(tmp_path, engine):
    """The new checkout's register is the branch point's, read in the folder the branch point keeps; the checkout it
    ran from kept `.claude/`."""
    world = given_a_checkout(tmp_path, engine, CLAUDE_S2)
    given_a_branch_holding_only(world, "trk", TRACKING_S2)

    started = when_st_arc(world, "start", *A_NEW_ARC, "--from", "trk")

    then_the_arc_was_committed_below(world, started, TRACKING)


def test_start_from_a_tracking_checkout_at_a_schema_1_branch_point_is_refused_and_undone(tmp_path, engine):
    """The branch point keeps a schema-1 register in `.claude/`, which arcs cannot live beside: refused, with no
    branch left and the checkout back where it was."""
    world = given_a_checkout(tmp_path, engine, TRACKING_S2)
    given_a_branch_holding_only(world, "old", CLAUDE_S1)

    refused = when_st_arc(world, "start", *A_NEW_ARC, "--from", "old")

    then_start_was_refused_and_left_nothing(world, refused, SCHEMA_1_AT_THE_BRANCH_POINT)


# ---- two registers: the line, where it is said and where it is not ----------------------------------------------

@pytest.mark.parametrize("on, run, on_stderr",
                         [pytest.param(*case, name == "close", id=name) for name, case in WHERE_WARNINGS_ARE_SAID.items()])
def test_the_line_is_said_once_and_first_at_each_place_a_command_warns(tmp_path, engine, on, run, on_stderr):
    """Where a found `.tracking/` is read and `.claude/` holds a register too, every command that says the
    conflicted copies' warnings says the line there — once, whole, first: a handoff's stage and promote (an amend's
    too), `st-arc start` (in place and in a worktree), `adopt`, `bind` (both its answers) and `close` (in its JSON,
    and on stderr as `! …`)."""
    world = a_checkout_with_both(tmp_path, engine, on=on)

    answers = run(world)

    it_said_the_line_once_first(answers, on_stderr=on_stderr)


@pytest.mark.parametrize("argv, with_a_copy, lines",
                         [pytest.param(*case, id=name) for name, case in SUMMARY_WITH_THE_LINE.items()])
def test_the_summary_opens_with_the_line_before_every_other(tmp_path, engine, argv, with_a_copy, lines):
    """`st-resume`'s summary, with and without an arc, opens with the line as `! …` — before the arc's header, every
    step and the copies' own line."""
    world = a_checkout_with_both(tmp_path, engine)
    if with_a_copy:
        given_a_copy_of_latest_in(world, TRACKING)

    answer = when_st_resume(world, *argv)

    it_answered(world, answer, 0, "".join(line + "\n" for line in lines), "")


@pytest.mark.parametrize("on, run, others",
                         [pytest.param(*case, id=name) for name, case in BEFORE_THE_OTHER_WARNINGS.items()])
def test_the_line_comes_before_the_copies_and_the_default_branch_warnings(tmp_path, engine, on, run, others):
    """The line is the first warning, before a conflicted copy's and before `adopt`'s about the remote's default
    branch, which keep their order after it."""
    world = a_checkout_with_both(tmp_path, engine, on=on)
    given_the_remotes_default_branch_is(world, OTHER)
    given_a_copy_of_latest_in(world, TRACKING)

    answers = run(world)

    it_said_the_line_once_first(answers, *others(world))


def test_a_promoted_handoff_leaves_the_unread_folder_as_it_was(tmp_path, engine):
    """What is not read is not written: every file of `.claude/`, its ignored `local/` and git's status of it are as
    they were."""
    world = a_checkout_with_both(tmp_path, engine, on=MAIN)
    given_the_folder_holds(world, CLAUDE, "local/handoff-runs/handoff-x-pending/input.md",
                           "a run of the other folder\n")
    before = what_the_folder_holds(world, CLAUDE)

    staged, promoted = _staged_and_promoted(world, NO_ARC)

    assert (promoted.rc, promoted.result["status"]) == (0, "committed"), promoted
    assert what_the_folder_holds(world, CLAUDE) == before


@pytest.mark.parametrize("a_world", ONE_REGISTER_READ, ids=lambda builder: builder.__name__)
def test_the_line_is_not_said_where_one_register_is_read(tmp_path, engine, a_world):
    """Where one register is read — one folder only, or a setting naming the root whatever the folders hold — no
    command says the line and no JSON answer warns of anything."""
    world = a_world(tmp_path, engine)

    answers = every_place_on_alpha(world)

    it_said_no_line(answers)


def test_the_commands_that_stay_silent_print_what_they_print_without_the_unread_register(tmp_path, engine):
    """By the user's ruling `st-arc list`, `--region`, `st-harvest` (with and without `--arc`) and `--abort` say
    nothing of a second register: their two streams and exit codes equal those of the same world without it."""
    both = a_checkout_with_both(tmp_path / "both", engine)
    aside = a_checkout_with_both(tmp_path / "aside", engine)
    given_the_register_moved_aside(aside, CLAUDE)

    said = what_the_silent_ones_say(both)
    said_without = what_the_silent_ones_say(aside)

    it_said_what_it_says_without_the_unread_register(said, said_without)


def test_a_register_named_explicitly_silences_the_line(tmp_path, engine):
    """A register given by name — `--registry`, or resume.yaml's `registry:` — is the one that is read, so nothing
    is said of two: not by the summary, nor by a handoff's stage and promote (AB-D33 (6))."""
    world = a_checkout_with_both(tmp_path, engine)

    by_the_flag = when_st_resume(world, *NAMING_CLAUDES)
    staged = when_a_handoff_is_staged(world, ALPHA, named=NAMING_CLAUDES)
    promoted = when_the_run_is_promoted(world, staged, named=NAMING_CLAUDES)
    given_the_folder_holds(world, TRACKING, "resume.yaml", RESUME_NAMING_CLAUDES_REGISTER)
    by_resume_yaml = when_st_resume(world)

    it_said_no_line([by_the_flag, staged, promoted, by_resume_yaml])


def test_the_roots_own_register_named_in_another_spelling_keeps_the_line(tmp_path, engine):
    """Naming the register that is in use anyway, in whatever spelling, changes nothing: the other one still lies
    unread, and a handoff says so at its stage and at its promote."""
    world = a_checkout_with_both(tmp_path, engine)

    staged = when_a_handoff_is_staged(world, ALPHA, named=NAMING_THE_ROOTS_OWN)
    promoted = when_the_run_is_promoted(world, staged, named=NAMING_THE_ROOTS_OWN)

    it_said_the_line_once_first([staged, promoted])


@pytest.mark.parametrize("on, branch_point, warnings",
                         [pytest.param(*case, id=name) for name, case in START_SPEAKS_OF.items()])
def test_start_speaks_of_the_checkout_it_was_run_in(tmp_path, engine, on, branch_point, warnings):
    """`st-arc start` says the line of the checkout it was run in, as its other warnings are: what the branch point
    keeps — where the arc then lands — neither adds the line nor takes it away."""
    world = a_checkout_with_both(tmp_path, engine)
    given_a_branch_holding_only(world, WITH_ONE_FOLDER, TRACKING_S2)
    world.git("switch", "-q", on)

    answer = when_st_arc(world, "start", *A_NEW_ARC, "--from", branch_point)

    assert (answer.rc, answer.result["status"], answer.result["warnings"]) == (0, "committed", warnings), answer


def test_the_line_is_said_in_a_checkout_reached_through_a_symlink(tmp_path, engine):
    """The project named through a symbolic link, from a folder outside it, is the same checkout: the summary still
    opens with the line."""
    world = a_checkout_with_both(tmp_path, engine)
    link = world.base / "link"
    link.symlink_to(world.project.parent)

    answer = when_st_resume(world, "--repo-root", str(link / world.project.name), cwd=world.base)

    it_answered(world, answer, 0, "! " + TWO_REGISTERS + "\nstatus kept in .tracking\n", "")


# ---- a folder that cannot be opened (AB-D33 (5)) -------------------------------------------------------------

@pytest.mark.parametrize("shut_folder", list(SHUT.values()), ids=list(SHUT))
@pytest.mark.parametrize("argv, rc, out, err",
                         [pytest.param(*case, id=name) for name, case in REFUSED_WHERE_IT_CANNOT_BE_TOLD.items()])
def test_a_tracking_folder_that_cannot_be_opened_is_refused_by_every_command(
        tmp_path, engine, shut_folder, argv, rc, out, err):
    """Where it cannot be told whether `.tracking/` holds a register, every command that resolves a root refuses in
    one sentence naming the folder — though `.claude/` would do — and writes nothing anywhere in the world."""
    world = a_checkout_with_both(tmp_path, engine)
    before = _files_below(world.base)

    with shut(world.project / shut_folder):
        answer = world.run(*(arg.replace("{world}", str(world.base)) for arg in argv))

    it_answered(world, answer, rc, out, err)
    assert _files_below(world.base) == before


def test_whatever_keeps_the_register_from_being_told_is_refused_in_the_systems_words(tmp_path, monkeypatch):
    """Not a mode alone: any error but "it is not there" leaves the question open — here the disk's own, which no
    test can make, so `os.stat` is made to give it for that one file (in this process)."""
    project = a_project_holding(tmp_path, tracking=A_REGISTER, claude=A_REGISTER)
    register, asked = project / TRACKING / "handoff" / "registry.yaml", os.stat

    def the_disk_fails_on_it(path, *args, **kwargs):
        if Path(path) == register:
            raise OSError(errno.EIO, os.strerror(errno.EIO), str(path))
        return asked(path, *args, **kwargs)

    monkeypatch.setattr(os, "stat", the_disk_fails_on_it)
    with pytest.raises(RootError, match=re.escape(f"cannot be told ({os.strerror(errno.EIO)})")):
        the_roots_found(project, NO_SETTING)


def test_init_adopts_beside_a_tracking_that_cannot_be_opened_where_a_setting_names_the_root(tmp_path, engine):
    """The clone's pointer names a store already, so nothing rests on a stray `.tracking/`: `init` for that store —
    how a run that failed is completed — adopts it."""
    world = a_checkout_with_an_external_store(tmp_path, engine)
    given_the_folder_holds(world, TRACKING, "handoff/registry.yaml", REGISTRY)

    with shut(world.project / TRACKING):
        answer = world.run("st-tracking", "init", "--external", str(world.store))

    assert (answer.rc, answer.result["status"]) == (0, "adopted"), answer


def test_where_a_setting_names_the_root_a_tracking_that_cannot_be_opened_is_not_asked(tmp_path, engine):
    """The control: a setting names `.claude/`, so nothing is looked for, and the summary prints as ever."""
    world = both_with_git_config_naming_claude(tmp_path, engine)

    with shut(world.project / TRACKING):
        answer = when_st_resume(world)

    it_answered(world, answer, 0, "status kept in .claude\n", "")


def test_a_claude_that_cannot_be_opened_is_passed_over_without_a_line(tmp_path, engine):
    """Beside a found `.tracking/`, whether a `.claude/` nobody can open holds a register is a warning's question,
    and a warning stops no command: the summary and a stage answer, and say nothing of it."""
    world = a_checkout_with_tracking(tmp_path, engine)
    given_the_folder_holds(world, CLAUDE, "handoff/registry.yaml", REGISTRY)

    with shut(world.project / CLAUDE):
        summary = when_st_resume(world, ALPHA)
        staged = when_a_handoff_is_staged(world, ALPHA)

    it_said_no_line([summary, staged])


# ---- init -------------------------------------------------------------------------------------------------

#: ``(the folders the checkout holds, the subfolder init runs from — "" for the top —, the folder whose register
#: the refusal names)``.
TRACKS_IN_REPO = {
    "tracking-alone": ((TRACKING_S2,), "", TRACKING),
    "both": ((TRACKING_S2, CLAUDE_S2), "", TRACKING),
    "from-a-subfolder": ((TRACKING_S2,), "docs", TRACKING),
    "claude-alone": ((CLAUDE_S2,), "", CLAUDE),
}


@pytest.mark.parametrize("holding, below, folder", [pytest.param(*case, id=name) for name, case in TRACKS_IN_REPO.items()])
def test_init_refuses_a_checkout_that_tracks_in_either_folder(tmp_path, engine, holding, below, folder):
    """`st-tracking init --external` refuses a clone that tracks in-repo in either folder — naming the register in
    use, `.tracking/`'s when both hold one, from a subfolder too — and sets no pointer and makes no store;
    `.claude/` alone keeps the sentence it had."""
    world = given_a_checkout(tmp_path, engine, *holding)
    cwd = world.project / below
    cwd.mkdir(exist_ok=True)

    answer = when_init_points_the_clone_away(world, cwd=cwd)

    it_refused_to_point_the_clone_away(world, answer, folder)


def test_init_makes_a_store_for_a_clone_whose_claude_holds_no_register(tmp_path, engine):
    """The control of that refusal: a `.claude/` with the harness's settings alone tracks nothing, so the store is
    made and the clone's pointer set."""
    world = given_a_checkout(tmp_path, engine)
    given_claude_holds_its_settings_alone(world)

    answer = when_init_points_the_clone_away(world)

    assert (answer.rc, answer.result["status"], _pointer_is_set(world)) == (0, "created", True), answer


# ---- the refusals -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("setting, sentence", [pytest.param(*case, id=name) for name, case in HOW_THE_ROOT_WAS_TAKEN.items()])
@pytest.mark.parametrize("argv, answers", [pytest.param(*case, id=name) for name, case in REFUSED_BY.items()])
def test_a_schema_1_register_in_tracking_is_refused_in_the_words_of_how_it_was_taken(
        tmp_path, engine, setting, sentence, argv, answers):
    """AB-D10 still refuses a schema-1 register under `.tracking/`. Where a setting named the root the sentence is
    the one before the slice, byte for byte; where the lookup found it, the sentence names the register that made it
    found, says to move it to schema 2 or out of `.tracking/`, and names no setting — for `st-resume`, `st-rotate`
    (its own reason) and `st-handoff`."""
    world = given_a_checkout(tmp_path, engine, TRACKING_S1, on=MAIN)
    if setting:
        given_the_root_named_by(world, setting, world.project / TRACKING)

    answer = world.run(*argv)

    it_answered(world, answer, *answers(sentence))


@pytest.mark.parametrize("setting, sentence", [(NO_SETTING, named_registers_refusal), (GIT_CONFIG, settings_refusal)],
                         ids=["found", "git-config"])
@pytest.mark.parametrize("argv, answers", [pytest.param(*case, id=name) for name, case in REFUSE_A_NAMED_REGISTER.items()])
def test_a_schema_1_register_named_explicitly_is_refused_by_the_file_that_was_named(
        tmp_path, engine, setting, sentence, argv, answers):
    """Under a found `.tracking/` that holds schema 2, a schema-1 register given by name is refused, and it is that
    file the sentence names, not the root's own; under a root a setting names the sentence is the one it always was."""
    world = given_a_checkout(tmp_path, engine, TRACKING_S2, CLAUDE_S1, on=MAIN)
    if setting:
        given_the_root_named_by(world, setting, world.project / TRACKING)

    answer = world.run(*argv, *NAMING_CLAUDES)

    it_answered(world, answer, *answers(sentence))


@pytest.mark.parametrize("argv, answers", [pytest.param(*case, id=name) for name, case in REFUSE_A_NAMED_REGISTER.items()])
def test_the_roots_own_schema_1_register_named_explicitly_is_refused_as_the_roots_own(tmp_path, engine, argv, answers):
    """Naming the register that made `.tracking/` found, by a relative path, names no other: the refusal is the found
    root's, which does not offer "the checkout's own" instead — it is the checkout's own."""
    world = given_a_checkout(tmp_path, engine, TRACKING_S1, on=MAIN)

    answer = world.run(*argv, "--registry", f"{TRACKING}/handoff/registry.yaml")

    it_answered(world, answer, *answers(found_refusal))


@pytest.mark.parametrize("folder", [CLAUDE, TRACKING], ids=["claude", "tracking"])
def test_with_worktree_a_root_a_setting_names_in_the_project_is_refused_in_its_new_last_sentence(
        tmp_path, engine, folder):
    """`start --worktree` under a root a setting names inside the project stays refused, whichever folder it names;
    only the last sentence changed — each worktree finds its own `.tracking/` or `.claude/` where no setting names
    the root."""
    world = given_a_checkout(tmp_path, engine, (folder, 2))
    given_the_root_named_by(world, GIT_CONFIG, world.project / folder)

    answer = when_st_arc(world, "start", *A_NEW_ARC, "--from", MAIN, "--worktree")

    it_answered(world, answer, 2, _as_json_error(SHARED_ROOT_REFUSAL), "")


# ---- the config messages (T-161) ------------------------------------------------------------------------------

@pytest.mark.parametrize("state", list(CONFIG_STATES))
@pytest.mark.parametrize("resume_yaml, registry, args, says",
                         [pytest.param(*case, id=name) for name, case in CONFIG_MESSAGES.items()])
def test_resumes_config_messages_name_the_register_and_resume_yaml_it_read(
        tmp_path, engine, state, resume_yaml, registry, args, says):
    """resume's two config messages name the register that was LOADED and the resume.yaml that was read —
    relative to the project when the file lies in it (so `.claude/`'s words do not move), else absolute — under
    `.claude/`, a found `.tracking/`, an external store, and when `--registry` / `--config` or resume.yaml's
    `registry:` name them."""
    world = given_a_config(tmp_path, engine, state, resume_yaml, registry)
    _, _, register_named, resume_config_named = CONFIG_STATES[state]

    answer = when_st_resume(world, *the_flags_of(world, state), *args)

    it_answered(world, answer, *says(register_named, resume_config_named, the_root_of(world, state)))


def test_a_register_named_from_a_subfolder_is_named_as_the_file_it_is(tmp_path, engine):
    """A relative `--registry` is relative to the folder the command runs in; the message names the file that was
    loaded, from the project's top."""
    world = given_a_config(tmp_path, engine, "named-by-flags", RESUME_NAMING_NO_SUCH_ROLE, REGISTRY)
    resume_config = str(world.base / "elsewhere" / "resume.yaml")

    answer = when_st_resume(world, "--registry", "reg.yaml", "--config", resume_config, cwd=world.project / "docs")

    it_answered(world, answer, 2, "", no_such_role("docs/reg.yaml", resume_config))


# ---- the cost: a rule whose only observable is the list of git processes ---------------------------------------

@pytest.mark.parametrize("command", list(COSTED))
def test_a_tracking_checkout_starts_the_git_processes_of_its_claude_twin(tmp_path, engine, command):
    """The lookup adds no git process: `st-resume`, `st-arc list` and a staged handoff start, in a `.tracking/`
    checkout, the processes of the `.claude/` twin argument for argument once the folder's name is mapped, and the
    twin's are the list taken before the slice. A cost has no other observable: the lists are compared whole."""
    if _ignores_letter_case(tmp_path):
        pytest.skip("the literal is of a disk that tells letter case apart (see GIT_AS_BEFORE)")
    tracking = a_checkout_with_tracking(tmp_path / "tracking", engine)
    claude = a_checkout_with_claude(tmp_path / "claude", engine)
    given_git_logs_every_process(tracking)
    given_git_logs_every_process(claude)

    in_tracking = the_git_processes_of(tracking, COSTED[command])
    in_claude = the_git_processes_of(claude, COSTED[command])

    it_started_the_git_processes_of_its_twin(in_tracking, in_claude, GIT_AS_BEFORE[command])


def test_a_loaded_register_knows_its_file_and_so_does_an_arcs_own(tmp_path):
    """A structural one-off, imperative on purpose: it calls the package in this process. A `Register` carries the file
    `load_register` read, and the one `instantiate` makes of it for an arc carries it too."""
    from sessiontracking.register.registry_io import load_register
    from sessiontracking.register.schema import instantiate
    path = tmp_path / "reg.yaml"
    path.write_text(REGISTRY, encoding="utf-8")

    loaded = load_register(path, schemas=(1, 2))

    assert (loaded.loaded_from, instantiate(loaded, ALPHA).loaded_from) == (path, path)


def test_a_context_built_without_the_files_it_loaded_names_the_default_roots(tmp_path):
    """A structural one-off, imperative on purpose: it calls the package in this process. A `steps.Context` built
    without ``loaded_from`` — as three older test helpers build one — names the default root's two files in a config
    message, as every message did before T-161 was mended."""
    from sessiontracking.resume.config import load_resume_config
    from sessiontracking.resume.steps import Context, StepError, render
    (tmp_path / "resume.yaml").write_text(RESUME_NAMING_NO_SUCH_ROLE, encoding="utf-8")
    config = load_resume_config(tmp_path / "resume.yaml")
    context = Context(tmp_path, {}, date="2026-12-15")

    with pytest.raises(StepError) as refused:
        render(config.steps[0], context)

    said = str(refused.value)
    assert (".claude/handoff/registry.yaml:" in said, "drop the step from .claude/resume.yaml if" in said) == (
        True, True), said
