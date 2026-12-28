# test_roots.py — the tracking-root resolver (session-arcs step 0.4; ARC-D3, ARC-D9, AB-D10).
#
# Pins what the design DECIDED — the lookup order, the `--local` git config scope, the pointer read
# identically from a linked worktree, the register-v1 guard (AB-D10) — and the value policy (AB-D11):
# empty means not set, `~` is expanded, a relative value is refused. Each with a case where it fires.

import io
import json
import os
import subprocess
from pathlib import Path

import pytest

from sessiontracking.register import Register
from sessiontracking.roots import (
    ENV_VAR, GIT_CONFIG_KEY, RootError, Roots, check_default_root, check_v1_register_fits,
    read_git_config_root, register_root, resolve_roots,
)

REGISTRY = Path(__file__).parent.parent / "files" / "registry.yaml"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def _repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-q", "-b", "master")
    _git(path, "-c", "user.name=t", "-c", "user.email=t@e", "commit", "-q", "--allow-empty", "-m", "init")
    return path


def _never(project):
    raise AssertionError("git config was read although the environment decided")


# ---- lookup order (ARC-D9) ------------------------------------------------------------

def test_default_is_the_in_repo_claude_folder(tmp_path):
    roots = resolve_roots(tmp_path, environ={}, git_config=lambda project: None)
    assert roots == Roots(tmp_path, tmp_path / ".claude")
    assert roots.is_default


def test_environment_wins_over_git_config(tmp_path):
    env_root, config_root = tmp_path / "from-env", tmp_path / "from-config"
    roots = resolve_roots(tmp_path, environ={ENV_VAR: str(env_root)},
                          git_config=lambda project: str(config_root))
    assert roots.tracking == env_root


def test_git_config_is_not_read_when_the_environment_decides(tmp_path):
    roots = resolve_roots(tmp_path, environ={ENV_VAR: str(tmp_path / "x")}, git_config=_never)
    assert roots.tracking == tmp_path / "x"


def test_git_config_is_used_when_the_environment_is_unset(tmp_path):
    roots = resolve_roots(tmp_path, environ={}, git_config=lambda project: str(tmp_path / "cfg"))
    assert roots.tracking == tmp_path / "cfg"


def test_an_absolute_path_with_spaces_is_kept_intact(tmp_path):
    target = tmp_path / "OneDrive - Corp" / "agent tracking"
    roots = resolve_roots(tmp_path, environ={}, git_config=lambda project: str(target))
    assert roots.tracking == target


# ---- the git config pointer (ARC-D9: `--local`, shared by worktrees) ----------------------

def test_reads_the_clones_local_value(tmp_path):
    repo = _repo(tmp_path / "repo")
    _git(repo, "config", "--local", GIT_CONFIG_KEY, "/srv/tracking/repo")
    assert read_git_config_root(repo) == "/srv/tracking/repo"


def test_a_value_in_global_config_is_ignored(tmp_path, monkeypatch):
    """`--local` on purpose: a global value would point EVERY repository at one folder."""
    global_config = tmp_path / "gitconfig"
    global_config.write_text(f"[sessiontracking]\n\troot = /everyone/shares/this\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))
    repo = _repo(tmp_path / "repo")
    assert _git(repo, "config", "--get", GIT_CONFIG_KEY).strip() == "/everyone/shares/this"  # it IS visible
    assert read_git_config_root(repo) is None


def test_a_linked_worktree_reads_the_same_value(tmp_path):
    repo = _repo(tmp_path / "repo")
    _git(repo, "config", "--local", GIT_CONFIG_KEY, "/srv/tracking/repo")
    _git(repo, "worktree", "add", "-q", str(tmp_path / "wt"))
    assert read_git_config_root(tmp_path / "wt") == "/srv/tracking/repo"


def test_outside_a_repository_there_is_no_value(tmp_path):
    assert read_git_config_root(tmp_path) is None


# ---- the register-v1 guard (AB-D10) ---------------------------------------------------------

V1 = Register({"a": {"file": ".claude/x.md"}}, version=1)
V2 = Register({"a": {"scope": "shared", "file": "x.md"}}, version=2)


@pytest.mark.parametrize("spelling", [".claude", "./.claude", ".claude/", "sub/../.claude"])
def test_v1_guard_accepts_the_default_however_it_is_spelled(tmp_path, spelling):
    check_v1_register_fits(Roots(tmp_path, tmp_path / spelling), V1)


def test_v1_guard_refuses_any_other_root_and_names_both_paths(tmp_path):
    with pytest.raises(RootError) as caught:
        check_v1_register_fits(Roots(tmp_path, tmp_path / ".tracking"), V1)
    assert str(tmp_path / ".tracking") in str(caught.value)
    assert str(tmp_path / ".claude") in str(caught.value)


@pytest.mark.parametrize("tracking", [".claude", ".tracking", "../elsewhere"])
def test_v1_guard_lets_a_schema_2_register_live_at_any_root(tmp_path, tracking):
    """Schema 2 joins every path to the tracking root, so no root can split a handoff's writes."""
    check_v1_register_fits(Roots(tmp_path, tmp_path / tracking), V2)


def test_v1_guard_needs_the_register_itself_not_a_copy_of_its_roles(tmp_path):
    """`dict(register)` loses `.version`. Guessing schema 1 would refuse a v2 repo; guessing schema 2
    would wave a v1 repo through — so a plain dict fails loudly instead, for want of `.version` and nothing read
    after it (T-171: the refusal's words read `.loaded_from`, which a plain dict lacks too)."""
    with pytest.raises(AttributeError, match="'version'"):
        check_v1_register_fits(Roots(tmp_path, tmp_path / ".tracking"), dict(V2))


@pytest.mark.parametrize("register, base", [(V1, "project"), (V2, "tracking")], ids=["schema-1", "schema-2"])
def test_a_registers_files_are_joined_to_the_root_its_schema_names(tmp_path, register, base):
    roots = Roots(tmp_path / "project", tmp_path / "tracking")
    assert register_root(roots, register) == getattr(roots, base)


def test_a_command_with_no_register_refuses_any_other_root(tmp_path):
    """`st-rotate` runs schema 1 only: rotation has no schema-2 form (step 1.6 refuses it there)."""
    check_default_root(Roots(tmp_path, tmp_path / ".claude"))
    with pytest.raises(RootError) as caught:
        check_default_root(Roots(tmp_path, tmp_path / ".tracking"))
    assert str(tmp_path / ".tracking") in str(caught.value)


def test_st_handoff_refuses_a_non_default_root_before_doing_anything(tmp_path, monkeypatch, capsys):
    """End to end through the CLI. The negative control is the same call WITHOUT the variable:
    it gets past the guard and fails later, for an unrelated reason (no such pending run)."""
    from sessiontracking.handoff import cli

    repo = _repo(tmp_path / "repo")
    argv = ["--repo-root", str(repo), "--registry", str(REGISTRY), "--abort", "no-such-handle"]

    assert cli.main(argv) == 1
    assert "no pending run" in json.loads(capsys.readouterr().out)["reason"]

    monkeypatch.setenv(ENV_VAR, str(tmp_path / "elsewhere"))
    assert cli.main(argv) == 2
    assert "schema 1" in json.loads(capsys.readouterr().out)["reason"]
    assert not (tmp_path / "elsewhere").exists()


def test_st_handoff_refuses_a_schema_1_register_found_at_a_non_default_root(tmp_path, monkeypatch, capsys):
    """No --registry: the handoff finds its register AT the configured root — a tracking folder
    moved and pointed at, the case AB-D10 is about. (With no register there it stops earlier, at
    'File not found'.) The control is the same folder as the default root."""
    from sessiontracking.handoff import cli

    repo = _repo(tmp_path / "repo")
    (repo / ".claude" / "handoff").mkdir(parents=True)
    (repo / ".claude" / "handoff" / "registry.yaml").write_bytes(REGISTRY.read_bytes())
    argv = ["--repo-root", str(repo), "--abort", "no-such-handle"]

    assert cli.main(argv) == 1
    assert "no pending run" in json.loads(capsys.readouterr().out)["reason"]

    moved = tmp_path / "moved"
    (repo / ".claude").rename(moved)
    monkeypatch.setenv(ENV_VAR, str(moved))
    assert cli.main(argv) == 2
    reason = json.loads(capsys.readouterr().out)["reason"]
    assert "schema 1" in reason and str(moved) in reason


# ---- the layout every caller shares ---------------------------------------------------------

def test_tracking_paths_hang_off_the_tracking_root(tmp_path):
    roots = Roots(tmp_path / "project", tmp_path / "store")
    assert roots.registry == tmp_path / "store" / "handoff" / "registry.yaml"
    assert roots.resume_config == tmp_path / "store" / "resume.yaml"
    assert roots.session_log == tmp_path / "store" / "session-log.md"
    assert roots.archive == tmp_path / "store" / "archive"
    assert roots.handoff_runs == tmp_path / "store" / "local" / "handoff-runs"
    assert not roots.is_default


# ---- the value policy (AB-D11) ---------------------------------------------------------------

@pytest.mark.parametrize("empty", ["", "   ", "\t\n"])
def test_an_empty_value_means_not_set_and_falls_through(tmp_path, empty):
    roots = resolve_roots(tmp_path, environ={ENV_VAR: empty}, git_config=lambda project: str(tmp_path / "cfg"))
    assert roots.tracking == tmp_path / "cfg"
    assert resolve_roots(tmp_path, environ={}, git_config=lambda project: empty).is_default


def test_a_leading_tilde_is_expanded(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    roots = resolve_roots(tmp_path, environ={}, git_config=lambda project: "~/OneDrive - Corp/repo")
    assert roots.tracking == tmp_path / "home" / "OneDrive - Corp" / "repo"


@pytest.mark.parametrize("relative", [".tracking", "../shared"])
def test_a_relative_value_is_refused_and_named(tmp_path, relative):
    with pytest.raises(RootError) as caught:
        resolve_roots(tmp_path, environ={ENV_VAR: relative}, git_config=_never)
    assert repr(relative) in str(caught.value) and ENV_VAR in str(caught.value)


def test_an_unexpandable_tilde_is_refused_not_a_crash(tmp_path):
    """FOUND BY THIS SUITE: pathlib raises RuntimeError for an unknown ~user, which reached the CLI
    as a traceback."""
    with pytest.raises(RootError, match="cannot expand"):
        resolve_roots(tmp_path, environ={ENV_VAR: "~nonexistent-user-xyz/x"}, git_config=_never)


def test_a_relative_git_config_value_names_git_config(tmp_path):
    with pytest.raises(RootError, match="git config sessiontracking.root"):
        resolve_roots(tmp_path, environ={}, git_config=lambda project: "rel")


def test_st_handoff_reports_a_relative_value_without_a_traceback(tmp_path, monkeypatch, capsys):
    from sessiontracking.handoff import cli

    repo = _repo(tmp_path / "repo")
    monkeypatch.setenv(ENV_VAR, "relative/dir")
    assert cli.main(["--repo-root", str(repo), "--registry", str(REGISTRY), "--abort", "x"]) == 2
    assert "relative path" in json.loads(capsys.readouterr().out)["reason"]


def test_st_resume_refuses_a_non_default_root_and_prints_nothing(tmp_path, monkeypatch, capsys):
    """The negative control first: without the variable the same call renders its step."""
    from sessiontracking.resume import cli

    repo = _repo(tmp_path / "repo")
    config = tmp_path / "resume.yaml"
    config.write_text("version: 1\nsteps:\n  - kind: text\n    lines: [RESUME-MARKER]\n")
    argv = ["--repo-root", str(repo), "--registry", str(REGISTRY), "--config", str(config)]

    assert cli.main(argv) == 0
    assert "RESUME-MARKER" in capsys.readouterr().out

    for value, says in [(str(tmp_path / "elsewhere"), "schema 1"), ("relative", "relative path")]:
        monkeypatch.setenv(ENV_VAR, value)
        assert cli.main(argv) == 2
        captured = capsys.readouterr()
        assert "RESUME-MARKER" not in captured.out and says in captured.err
