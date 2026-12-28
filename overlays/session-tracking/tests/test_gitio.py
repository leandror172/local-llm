# test_gitio.py

import os
import shutil
import subprocess
import pytest
from pathlib import Path
from sessiontracking.handoff.gitio import StoreError, SubprocessGit


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_log_messages_returns_subject_lines(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    subprocess.run(["git", "init"], cwd=repo_root)
    subprocess.run(["git", "config", "--local", "user.name", "test"], cwd=repo_root)
    subprocess.run(["git", "config", "--local", "user.email", "test@example.com"], cwd=repo_root)

    (repo_root / "file1.txt").write_text("content 1")
    subprocess.run(["git", "add", "file1.txt"], cwd=repo_root)
    subprocess.run(["git", "commit", "-m", "Commit 1"], cwd=repo_root)

    (repo_root / "file2.txt").write_text("content 2")
    subprocess.run(["git", "add", "file2.txt"], cwd=repo_root)
    subprocess.run(["git", "commit", "-m", "Commit 2"], cwd=repo_root)

    git = SubprocessGit(repo_root)
    messages = git.log_messages(2)
    assert messages == ["Commit 2", "Commit 1"]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_log_messages_default_n_returns_up_to_five(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    subprocess.run(["git", "init"], cwd=repo_root)
    subprocess.run(["git", "config", "--local", "user.name", "test"], cwd=repo_root)
    subprocess.run(["git", "config", "--local", "user.email", "test@example.com"], cwd=repo_root)

    for i in range(3):
        (repo_root / f"file{i}.txt").write_text(f"content {i}")
        subprocess.run(["git", "add", f"file{i}.txt"], cwd=repo_root)
        subprocess.run(["git", "commit", "-m", f"Commit {i}"], cwd=repo_root)

    git = SubprocessGit(repo_root)
    messages = git.log_messages()
    assert len(messages) == 3
    assert messages == ["Commit 2", "Commit 1", "Commit 0"]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_log_messages_n_limits_output(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    subprocess.run(["git", "init"], cwd=repo_root)
    subprocess.run(["git", "config", "--local", "user.name", "test"], cwd=repo_root)
    subprocess.run(["git", "config", "--local", "user.email", "test@example.com"], cwd=repo_root)

    for i in range(3):
        (repo_root / f"file{i}.txt").write_text(f"content {i}")
        subprocess.run(["git", "add", f"file{i}.txt"], cwd=repo_root)
        subprocess.run(["git", "commit", "-m", f"Commit {i}"], cwd=repo_root)

    git = SubprocessGit(repo_root)
    messages = git.log_messages(1)
    assert len(messages) == 1
    assert messages == ["Commit 2"]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_log_messages_empty_repo_raises(tmp_path: Path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    subprocess.run(["git", "init"], cwd=repo_root)

    git = SubprocessGit(repo_root)
    with pytest.raises(subprocess.CalledProcessError):
        git.log_messages()


# ---- the store seam (session-arcs step 0.6) -----------------------------------------------------
# The adapter takes ABSOLUTE paths and alone roots them at its own repository, so where git runs is
# independent of where the register's paths resolve (see test_store_seam.py for the layouts).


def _store(tmp_path: Path) -> Path:
    repo = tmp_path / "store"
    (repo / "sub").mkdir(parents=True)
    for args in (["init"], ["config", "user.name", "t"], ["config", "user.email", "t@t"],
                 ["config", "commit.gpgsign", "false"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)
    (repo / "sub" / "f.md").write_text("one\n")
    subprocess.run(["git", "add", "--", "sub/f.md"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    return repo


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_a_change_named_by_absolute_path_is_seen(tmp_path: Path):
    repo = _store(tmp_path)
    git = SubprocessGit(repo)
    assert git.is_clean([repo / "sub" / "f.md"])
    (repo / "sub" / "f.md").write_text("two\n")
    assert not git.is_clean([repo / "sub" / "f.md"])


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_add_and_restore_head_root_their_paths_too(tmp_path: Path):
    repo = _store(tmp_path)
    git = SubprocessGit(repo)
    (repo / "sub" / "f.md").write_text("two\n")
    git.add([repo / "sub" / "f.md"])          # staged, as the handoff stages before it commits
    git.restore_head([repo / "sub" / "f.md"])
    assert (repo / "sub" / "f.md").read_text() == "one\n", "restored from the index, not HEAD"
    (repo / "sub" / "new.md").write_text("new\n")
    git.add([repo / "sub" / "new.md"])
    staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=repo,
                            capture_output=True, encoding="utf-8", check=True).stdout
    assert staged.splitlines() == ["sub/new.md"]


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_a_path_reached_through_a_symlink_is_rooted_at_the_real_store(tmp_path: Path):
    repo = _store(tmp_path)
    link = tmp_path / "link"
    try:
        os.symlink(repo, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this filesystem cannot create a symlink")
    (repo / "sub" / "f.md").write_text("two\n")
    assert not SubprocessGit(repo).is_clean([link / "sub" / "f.md"])   # path via the link
    assert not SubprocessGit(link).is_clean([repo / "sub" / "f.md"])   # store via the link


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_a_path_outside_the_store_is_refused_naming_both(tmp_path: Path):
    repo = _store(tmp_path)
    outside = tmp_path / "elsewhere" / "session-log.md"
    with pytest.raises(StoreError) as caught:
        SubprocessGit(repo).is_clean([outside])
    assert str(outside) in str(caught.value) and str(repo.resolve()) in str(caught.value)


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_a_relative_path_is_refused(tmp_path: Path):
    """A relative path is what let git answer about the wrong file: refused, not guessed at."""
    repo = _store(tmp_path)
    (repo / "sub" / "f.md").write_text("two\n")
    with pytest.raises(StoreError):
        SubprocessGit(repo).is_clean(["sub/f.md"])
