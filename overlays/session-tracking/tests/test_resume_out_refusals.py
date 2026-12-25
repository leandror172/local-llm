"""`st-resume --out`: what it refuses, what a refusal leaves behind, and the file name it gives an arc typed in another
letter case (session-arcs step 4.2; AB-D37 (2) and (5)) — the decisions no other test of `--out` sees (T-262).

**In the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test.** No test here
varies a sequence, so no `given_ / when_ / then_`:

- the refusals — a state → verdict family: a builder noun for the project, ONE verdict, `refuses`;
- the file of an arc typed in another letter case — a structural one-off, imperative on purpose. It needs a disk that
  ignores letter case: the first of `$ST_TEST_CASE_INSENSITIVE_DIRS` (folders split as PATH is) or, when that is not
  set, of pytest's own folder and `/mnt/i/workspaces/tmp`; without one it SKIPS. It removes the one folder it made.

Every command runs through the real launchers (`conftest.st_engine`) with HOME inside `tmp_path`. Every world is built in
the test's body; a helper FAILS, it never ERRORS; the vocabulary lives here (the mutation tool copies one test file plus
conftest.py).
"""

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pytest

import sessiontracking

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

# ---- the vocabulary: constants -------------------------------------------------------------------------------------

THE_STARTER = Path(sessiontracking.__file__).resolve().parent / "assets" / "starter"
STARTER = ["handoff/registry.yaml", "resume.yaml", "context.md", "tasks.md"]
IGNORE = "!*.md\n!*.yaml\nlocal/\n*.st-tmp\n"
#: A resume.yaml that asks nothing of a register.
ONE_LINE_OF_TEXT = 'version: 1\nsteps:\n  - kind: text\n    lines: ["a line"]\n'
#: The arc's folder, and the same name as someone types it.
ALPHA, ALPHA_AS_TYPED = "Alpha", "ALPHA"
NO_SUCH_ARC = "nosuch"
CANDIDATES_VAR = "ST_TEST_CASE_INSENSITIVE_DIRS"
DRVFS_SCRATCH = Path("/mnt/i/workspaces/tmp")

# The refusals, each by its own words.
OUT_WITH_REGION = "--out writes the summary to a file and --region prints one region: give one of them\n"
NOT_TRACKED = "{project} is not tracked: it holds no register ("
NOT_AN_ARC = f"arc '{NO_SUCH_ARC}' is not in this checkout, "
NOT_WRITTEN = "the summary could not be written to {file}: {why}\n"


# ---- the vocabulary: a project, and the commands in it ---------------------------------------------------------------

@dataclass(frozen=True)
class Project:
    """A git repository, `my project` (a space in its path), and the environment its commands run in."""
    top: Path
    env: dict

    @property
    def local(self) -> Path:
        return self.top / ".tracking" / "local"

    def run(self, *argv: str) -> subprocess.CompletedProcess:
        return subprocess.run(list(argv), cwd=self.top, env=self.env, capture_output=True, encoding="utf-8")

    def must(self, *argv: str) -> None:
        done = self.run(*argv)
        assert done.returncode == 0, f"{' '.join(argv)} failed: {done.stdout} {done.stderr}"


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


def an_untracked_project(tmp_path: Path, engine: Path, base: Path = None) -> Project:
    """A repository with one commit on `main` and no tracking root, in ``base`` (``tmp_path``'s own when not given)."""
    home = tmp_path / "home"
    home.mkdir()
    project = Project((base or tmp_path) / "my project", _env(engine, home))
    project.top.mkdir()
    _write(project.top / "code.txt", "0\n")
    project.must("git", "init", "-q", "-b", "main")
    project.must("git", "add", "code.txt")
    project.must("git", "commit", "-q", "-m", "init")
    return project


def a_tracked_project(tmp_path: Path, engine: Path, base: Path = None) -> Project:
    """The same, the starter's files committed in `.tracking/`; no `local/` in it yet."""
    project = an_untracked_project(tmp_path, engine, base)
    _write(project.top / ".tracking" / ".gitignore", IGNORE)
    for name in STARTER:
        _write(project.top / ".tracking" / name, (THE_STARTER / name).read_text(encoding="utf-8"))
    project.must("git", "add", ".tracking")
    project.must("git", "commit", "-q", "-m", "tracking files (the starter)")
    return project


def _with_the_arc_alpha(project: Project) -> None:
    """`main` pushed to a bare remote beside the project, `origin/HEAD` naming it, and `st-arc start Alpha` from it."""
    remote = str(project.top.parent / "remote.git")
    project.must("git", "init", "-q", "--bare", remote)
    project.must("git", "remote", "add", "origin", remote)
    project.must("git", "push", "-q", "origin", "main")
    project.must("git", "remote", "set-head", "origin", "main")
    project.must("st-arc", "start", ALPHA, "--key", "ZA")


def _a_file_where_local_goes(project: Project) -> None:
    _write(project.local, "not a folder\n")


def _a_folder_where_the_summary_goes(project: Project) -> None:
    (project.local / "resume.md").mkdir(parents=True)


def refuses(project: Project, *argv: str, saying: str) -> None:
    """THE verdict: `st-resume <argv>` exits 2, prints nothing on stdout, and its refusal starts with ``saying``."""
    done, words = project.run("st-resume", *argv), f"st-resume: {saying}"
    assert (done.returncode, done.stdout, done.stderr[:len(words)]) == (2, "", words), done.stderr


# ---- a disk that ignores letter case -----------------------------------------------------------------------------

def _case_candidates(tmp_path: Path) -> list:
    named = os.environ.get(CANDIDATES_VAR)
    if named is not None:
        return [Path(folder) for folder in named.split(os.pathsep) if folder]
    return [tmp_path, DRVFS_SCRATCH]


def _ignores_letter_case(folder: Path) -> bool:
    with tempfile.TemporaryDirectory(prefix="st-ror-probe.", dir=folder) as probe:
        return (folder / Path(probe).name.upper()).exists()


def a_folder_that_ignores_letter_case(tmp_path: Path) -> Path:
    """The first candidate on such a disk, or a SKIP."""
    for candidate in _case_candidates(tmp_path):
        if candidate.is_dir() and _ignores_letter_case(candidate):
            return candidate
    pytest.skip(f"no case-insensitive filesystem among {[str(c) for c in _case_candidates(tmp_path)]} "
                f"(set {CANDIDATES_VAR} to a folder on one): elsewhere {ALPHA_AS_TYPED} names no arc")


# ---- the refusals: a state, and the one verdict -----------------------------------------------------------------------

def test_a_config_named_in_an_untracked_project_does_not_make_it_tracked(tmp_path, st_engine):
    project = an_untracked_project(tmp_path, st_engine)
    _write(tmp_path / "elsewhere.yaml", ONE_LINE_OF_TEXT)
    refuses(project, "--config", str(tmp_path / "elsewhere.yaml"), saying=NOT_TRACKED.format(project=project.top))


def test_out_with_region_is_refused_for_the_two_flags_even_in_an_untracked_project(tmp_path, st_engine):
    project = an_untracked_project(tmp_path, st_engine)
    refuses(project, "--out", "--region", "current-status", saying=OUT_WITH_REGION)


@pytest.mark.parametrize("in_the_way, why", [
    pytest.param(_a_file_where_local_goes, "File exists", id="local-is-a-file"),
    pytest.param(_a_folder_where_the_summary_goes, "Is a directory", id="the-summary-file-is-a-folder"),
])
def test_a_summary_that_cannot_be_written_is_refused_naming_its_file_and_why(tmp_path, st_engine, in_the_way, why):
    project = a_tracked_project(tmp_path, st_engine)
    in_the_way(project)
    refuses(project, "--out", saying=NOT_WRITTEN.format(file=project.local / "resume.md", why=why))


def test_out_for_an_arc_that_is_not_there_is_refused_and_makes_no_local_folder(tmp_path, st_engine):
    project = a_tracked_project(tmp_path, st_engine)
    refuses(project, NO_SUCH_ARC, "--out", saying=NOT_AN_ARC)
    assert not project.local.exists()


# ---- the structural one-off -------------------------------------------------------------------------------------------

def test_the_summary_file_is_named_as_the_arcs_folder_is_spelled_not_as_typed(tmp_path, st_engine):
    """Imperative on purpose: its world is a disk that ignores letter case, where `ALPHA` opens the arc `Alpha`."""
    with tempfile.TemporaryDirectory(prefix="st-ror-case.", dir=a_folder_that_ignores_letter_case(tmp_path)) as base:
        project = a_tracked_project(tmp_path, st_engine, Path(base))
        _with_the_arc_alpha(project)

        done = project.run("st-resume", ALPHA_AS_TYPED, "--out")

        assert done.returncode == 0, done.stderr
        assert [path.name for path in project.local.iterdir()] == [f"resume-{ALPHA}.md"]
        assert done.stdout.split("\n")[0] == str(project.local / f"resume-{ALPHA}.md")
