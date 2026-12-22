"""The two shipped scripts are thin POSIX wrappers over `st-rotate` / `st-harvest` (session-arcs
step 0.7, ARC-D17).

The goldens (``test_{rotate,harvest}_golden.py``) already run every characterized case through the
wrappers. This file pins what only a wrapper can get wrong, plus the divergences from the bash that
0.7 makes reachable:

- the project root comes from the SCRIPT'S location (``.claude/tools/`` -> two levels up), never
  the caller's directory — as the bash did;
- rotate passes its arguments through; harvest IGNORES them, as the bash did;
- without an engine on PATH, each says how to install it and exits 127;
- ``--keep`` input the bash crashed on, or acted on meaninglessly (a negative or empty ``N``), is
  refused before anything is touched — the contract ``rotation.main`` has had since 0.2, reachable
  from a command line for the first time; the done-line prints the integer it parsed (``01`` -> 1);
- ``st-rotate`` refuses a non-default tracking root (it runs schema 1 only), like every ``st-*``
  command (AB-D10).

The engine is the ``st_engine`` fixture (``conftest.py``): launchers over THIS tree's src/, first
on PATH — never the developer's installed tool.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

FILES = Path(__file__).resolve().parent.parent / "files"
ROTATE = FILES / "rotate-session-log.sh"
HARVEST = FILES / "handoff-harvest.sh"

LOG = (
    b"# Session Log\n\n---\n\n"
    b"## 2026-06-02 - Session 2: second\nnewer body\n\n"
    b"## 2026-06-01 - Session 1: first\nolder body\n"
)


def _install(root: Path, script: Path) -> Path:
    """Place ``script`` where the overlay installs it: ``<root>/.claude/tools/``."""
    target = root / ".claude" / "tools" / script.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(script, target)
    target.chmod(0o755)
    return target


def _run(script: Path, *args: str, engine: Path = None, cwd: Path = None, env: dict = None):
    # Default cwd: the repository's PARENT (``<root>/.claude/tools/x.sh`` -> ``<root>/..``) — never
    # pytest's cwd, which is a real repository: a wrapper that wrongly used $PWD would rotate it.
    cwd = cwd if cwd is not None else script.parents[3]
    environ = dict(env if env is not None else os.environ)
    if engine is not None:
        environ["PATH"] = f"{engine}{os.pathsep}{environ['PATH']}"
    return subprocess.run([str(script), *args], cwd=cwd, env=environ, capture_output=True,
                          encoding="utf-8")


def _tree(claude: Path) -> dict:
    return {p.relative_to(claude).as_posix(): p.read_bytes()
            for p in sorted(claude.rglob("*")) if p.is_file() and "tools" not in p.parts}


def _log_repo(path: Path) -> Path:
    (path / ".claude").mkdir(parents=True)
    (path / ".claude" / "session-log.md").write_bytes(LOG)
    # a TRACKED project (step 4.2, AB-D37 (5), ruled 2026-12-17): st-rotate refuses one that holds no register
    (path / ".claude" / "handoff").mkdir()
    shutil.copy(FILES / "registry.yaml", path / ".claude" / "handoff" / "registry.yaml")
    return path


# ---- rotate -------------------------------------------------------------------------------------

def test_the_rotate_wrapper_rotates_its_own_repository_from_any_directory(tmp_path, st_engine):
    root = _log_repo(tmp_path / "repo")
    elsewhere = _log_repo(tmp_path / "elsewhere")   # the caller's directory: a decoy log
    script = _install(root, ROTATE)

    result = _run(script, engine=st_engine, cwd=elsewhere)

    assert result.returncode == 0, result.stderr
    assert (root / ".claude" / "archive" / "session-log-2026-06-01-s1-first.md").exists()
    assert (elsewhere / ".claude" / "session-log.md").read_bytes() == LOG
    assert not (elsewhere / ".claude" / "archive").exists()


def test_the_rotate_wrapper_passes_its_arguments_through(tmp_path, st_engine):
    root = _log_repo(tmp_path / "repo")

    result = _run(_install(root, ROTATE), "--dry-run", engine=st_engine)

    assert result.returncode == 0, result.stderr
    assert result.stdout.endswith("[dry-run] No changes made.\n")
    assert (root / ".claude" / "session-log.md").read_bytes() == LOG


@pytest.mark.parametrize("args", [
    ["--keep", "-1"],         # bash: archived every entry, rc 0 — the divergence the plan names
    ["--keep", ""],           # bash: read as 0, archived every entry, rc 0
    ["--keep"],               # bash: "$2: unbound variable"
    ["--keep", "abc"],        # bash: "abc: unbound variable", after creating archive/
    ["--keep", "--dry-run"],  # bash: "dry: unbound variable", after creating archive/
], ids=["negative", "empty", "missing", "not-a-number", "a-flag"])
def test_an_invalid_keep_is_refused_before_anything_is_touched(tmp_path, st_engine, args):
    root = _log_repo(tmp_path / "repo")
    before = _tree(root / ".claude")

    result = _run(_install(root, ROTATE), *args, engine=st_engine)

    assert (result.returncode, result.stdout, result.stderr) == (1, "", "--keep needs an integer\n")
    assert _tree(root / ".claude") == before
    assert not (root / ".claude" / "archive").exists()


def test_the_done_line_prints_the_integer_it_parsed(tmp_path, st_engine):
    """The bash echoed the raw string ("now has 01 entries"); the port prints the integer."""
    root = _log_repo(tmp_path / "repo")

    result = _run(_install(root, ROTATE), "--keep", "01", engine=st_engine)

    assert result.stdout.splitlines()[-1] == "Done. Archived 1 entries. session-log.md now has 1 entries."


def test_st_rotate_refuses_a_non_default_root(tmp_path, st_engine):
    root = _log_repo(tmp_path / "repo")
    before = _tree(root / ".claude")
    env = dict(os.environ, SESSION_TRACKING_ROOT=str(tmp_path / "OneDrive - Corp" / "tracking"))

    result = _run(_install(root, ROTATE), engine=st_engine, env=env)

    assert result.returncode == 2 and result.stdout == ""
    assert "schema 1" in result.stderr and "SESSION_TRACKING_ROOT" in result.stderr
    assert _tree(root / ".claude") == before and not (root / ".claude" / "archive").exists()


# ---- harvest ------------------------------------------------------------------------------------

def _git_env() -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
               GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t")
    return env


def _git_repo(path: Path, subjects) -> Path:
    path.mkdir(parents=True)
    env = _git_env()
    subprocess.run(["git", "init", "-q"], cwd=path, env=env, check=True)
    for subject in subjects:
        subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", subject], cwd=path, env=env,
                       check=True)
    # a TRACKED project (step 4.2, AB-D37 (5)): st-harvest refuses one that holds no register; untracked by git
    (path / ".claude" / "handoff").mkdir(parents=True)
    shutil.copy(FILES / "registry.yaml", path / ".claude" / "handoff" / "registry.yaml")
    return path


SUBJECTS = ["init", "chore(session-handoff): session 1 — x", "feat: a", "fix: b"]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_the_harvest_wrapper_harvests_its_own_repository_from_any_directory(tmp_path, st_engine):
    root = _git_repo(tmp_path / "repo", SUBJECTS)
    elsewhere = _git_repo(tmp_path / "elsewhere", ["decoy one", "decoy two"])

    result = _run(_install(root, HARVEST), engine=st_engine, cwd=elsewhere, env=_git_env())

    assert (result.returncode, result.stdout, result.stderr) == (0, "fix: b\nfeat: a\n", "")


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_the_harvest_wrapper_ignores_arguments_as_the_bash_did(tmp_path, st_engine):
    root = _git_repo(tmp_path / "repo", SUBJECTS)

    result = _run(_install(root, HARVEST), "--bogus", "x", engine=st_engine, env=_git_env())

    assert (result.returncode, result.stdout, result.stderr) == (0, "fix: b\nfeat: a\n", "")


# ---- both ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("script", [ROTATE, HARVEST], ids=["rotate", "harvest"])
def test_without_an_engine_the_wrapper_says_how_to_install_it(tmp_path, script):
    """Negative control for the PATH lookup: no `st-*` anywhere on PATH."""
    root = _log_repo(tmp_path / "repo")
    env = dict(os.environ, PATH=os.pathsep.join(["/usr/bin", "/bin"]))

    result = _run(_install(root, script), env=env)

    assert result.returncode == 127 and result.stdout == ""
    assert "uv tool install --editable" in result.stderr
    assert (root / ".claude" / "session-log.md").read_bytes() == LOG
