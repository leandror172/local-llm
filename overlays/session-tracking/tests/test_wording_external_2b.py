"""Item 2b of the wording slice (T-175) — found after the user's ruling of 2026-12-12 and approved the same day (AB-D30).

`st-resume`'s arcs view prints the place a record was seen too: `! broken: its record cannot be read (working
tree): …` (`resume/arcviews.py`). Under an external store that folder is the store's, so the line says `(tracking
store)`, as `st-arc` does since item 2; in-repo it is unchanged.

**A file of its own, so that 2b can be dropped without touching the rest:** this file, mutation rows `WDB1` and `WDB2` (the
only rows that run it) and the one line of `arcviews._unreadable_line` that calls `keys.printed_places` go
together. The mutation tool compares the exact set of red tests of ONE file per row; in `test_wording_external.py`
this test would be red under the rows of item 2, and their sets would have to name it.

The world and the vocabulary are `test_wording_external.py`'s, cut down to what this one story needs (the
vocabulary stays inside each file: the mutation tool copies one test file plus conftest.py). Executable-spec
style: one story, `given_… / when_… / then_…`, in both layouts — the in-repo world is the control.
"""

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

REGISTRY = """\
version: 2
roles:
  current-status:
    scope: shared
    file: context.md
    locator: {type: ref_block, key: current-status}
    write_mode: replace
  arc-status:
    scope: arc
    file: arcs/{arc}/context.md
    locator: {type: ref_block, key: status}
    write_mode: replace
"""
CONTEXT = "# Context\n\n<!-- ref:current-status -->\nshared status\n<!-- /ref:current-status -->\n"
RESUME_YAML = 'version: 1\nsteps:\n  - kind: arcs\n    title: "-- arcs --"\n    fallback: "(no open arc)"\n'
PROJECT = "proj"
MAIN = "main"
#: The two layouts the story runs in: the store outside the project, and the control inside it.
EXTERNAL, IN_REPO = "external", "in-repo"
LAYOUTS = [EXTERNAL, IN_REPO]
#: The arc the story adopts — on a new branch of its own name — and its key; the folder of a record that cannot
#: be read, and what such a record holds.
ALPHA, KEY_A, BROKEN, NOT_A_RECORD = "alpha", "ZA", "broken", "not a mapping\n"
#: The arcs view over arc `alpha` and the record that cannot be read: the user's word for the place under a store
#: (as item 2 words it for `st-arc`), and today's line in-repo.
THE_ARCS_VIEW_OVER_A_BROKEN_RECORD = {
    EXTERNAL: ["-- arcs --", "ZA alpha — open, `alpha`",
               "! broken: its record cannot be read (tracking store): document is not a mapping"],
    IN_REPO: ["-- arcs --", "ZA alpha — open, `alpha`",
              "! broken: its record cannot be read (working tree): document is not a mapping"],
}


# ---- the real home is watched, never cleaned (as tests/test_tracking_init.py) -----------------------

_REAL_DATA = Path(os.path.expanduser("~")) / ".local" / "share" / "session-tracking"


def _listing(path: Path):
    return sorted(p.name for p in path.iterdir()) if path.is_dir() else None


@pytest.fixture(autouse=True)
def _the_real_home_is_untouched():
    before = (_REAL_DATA.exists(), _listing(_REAL_DATA))
    yield
    after = (_REAL_DATA.exists(), _listing(_REAL_DATA))
    assert after == before, f"a run wrote into the REAL {_REAL_DATA} — inspect it; nothing was removed"


@pytest.fixture
def engine(st_engine) -> Path:
    return st_engine


# ---- the world: wiring every verb below hides --------------------------------------------------------

def _env(engine: Path, home: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") and k != "SESSION_TRACKING_ROOT"}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               HOME=str(home), LOCALAPPDATA=str(home / "AppData" / "Local"))
    env["PATH"] = f"{engine}{os.pathsep}{env['PATH']}"
    return env


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


@dataclass(frozen=True)
class Printed:
    """What one `st-resume` call printed and how it ended."""
    rc: int
    lines: list
    err: str


class World:
    """A scratch project (`work/proj`, on `main`) and its tracking root — an external store
    (`OneDrive - Corp/agent-tracking/proj`), or with ``in_repo`` a folder INSIDE the project
    (`work/proj/.tracking`), the control."""

    def __init__(self, tmp_path: Path, engine: Path, *, in_repo: bool):
        self.base = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.env = _env(engine, self.home)
        self.project = tmp_path / "work" / PROJECT
        self._new_project()
        if in_repo:
            self.store = self.project / ".tracking"
            self.git("config", "--local", "sessiontracking.root", str(self.store))
            self._seed(self.project, prefix=".tracking/")
        else:
            self.store = tmp_path / "OneDrive - Corp" / "agent-tracking" / PROJECT
            self.committed("st-tracking", "init", "--external", str(self.store))
            self._seed(self.store)

    def run(self, *command: str, cwd: Path = None) -> subprocess.CompletedProcess:
        """``command`` in ``cwd`` (the project), in the world's environment."""
        cwd = Path(cwd or self.project)
        assert cwd.resolve().is_relative_to(self.base.resolve()), cwd   # never a real repository
        return subprocess.run(list(command), cwd=cwd, env=self.env, capture_output=True, encoding="utf-8")

    def git(self, *args: str, cwd: Path = None) -> str:
        done = self.run("git", *args, cwd=cwd)
        assert done.returncode == 0, f"git {' '.join(args)} failed: {done.stderr}"
        return done.stdout.strip()

    def committed(self, *argv: str) -> dict:
        """A JSON command (`st-tracking`, `st-arc`) that must succeed; its answer."""
        done = self.run(*argv)
        try:
            result = json.loads(done.stdout)
        except ValueError:
            raise AssertionError(f"not JSON (rc {done.returncode}): {done.stdout!r} {done.stderr!r}")
        assert done.returncode == 0, result
        return result

    def _new_project(self) -> None:
        self.project.mkdir(parents=True)
        self.git("init", "-q", "-b", MAIN)
        _write(self.project / "code.txt", "0\n")
        self.git("add", "code.txt")
        self.git("commit", "-q", "-m", "init")

    def _seed(self, repo_top: Path, prefix: str = "") -> None:
        """The register, the shared file and the resume.yaml, committed in ``repo_top``."""
        files = {"handoff/registry.yaml": REGISTRY, "context.md": CONTEXT, "resume.yaml": RESUME_YAML}
        for rel, text in files.items():
            _write(self.store / rel, text)
        self.git("add", *(prefix + rel for rel in files), cwd=repo_top)
        self.git("commit", "-q", "-m", "tracking files", cwd=repo_top)


# ---- given / when / then -------------------------------------------------------------------------------

def given_a_project(tmp_path: Path, engine: Path, *, tracking: str) -> World:
    """A project tracking in ``tracking`` — `EXTERNAL` (a store outside it) or `IN_REPO` (the control)."""
    assert tracking in LAYOUTS, tracking
    return World(tmp_path, engine, in_repo=(tracking == IN_REPO))


def given_an_arc_adopted(world: World, name: str = ALPHA, key: str = KEY_A) -> None:
    """A new project branch named as the arc, and `st-arc adopt` on it (it must commit)."""
    world.git("switch", "-q", "-c", name)
    assert world.committed("st-arc", "adopt", name, "--key", key)["status"] == "committed"


def given_a_record_that_cannot_be_read(world: World, name: str = BROKEN) -> None:
    """An `arc.yaml` in the tracking root's arcs folder that is no arc's record (`NOT_A_RECORD`), not committed."""
    _write(world.store / "arcs" / name / "arc.yaml", NOT_A_RECORD)


def when_st_resume(world: World, *args: str) -> Printed:
    done = world.run("st-resume", *args)
    return Printed(done.returncode, done.stdout.splitlines(), done.stderr)


def then_it_printed(printed: Printed, *lines: str) -> None:
    """Exit 0, nothing on stderr, and stdout is EXACTLY ``lines``."""
    assert (printed.rc, printed.err) == (0, ""), printed.err
    assert printed.lines == list(lines)


# ==== the story ===========================================================================================

@pytest.mark.parametrize("layout", LAYOUTS)
def test_the_arcs_view_says_where_a_record_that_cannot_be_read_was_seen(tmp_path, engine, layout):
    """Item 2b, found after the ruling and approved the same day — the view's `!` line names the tracking store
    under a store; in-repo it says "working tree", as today."""
    world = given_a_project(tmp_path, engine, tracking=layout)
    given_an_arc_adopted(world)
    given_a_record_that_cannot_be_read(world)

    summary = when_st_resume(world)

    then_it_printed(summary, *THE_ARCS_VIEW_OVER_A_BROKEN_RECORD[layout])
