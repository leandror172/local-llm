"""`store/layout.py` — where an external store's parts are, and what a folder is (session-arcs step 3.1;
ARC-D9, ARC-D16, AB-D25).

Pure functions, called with the platform passed in (`os_name`, `environ`, `home`) — never the real
home, never a monkeypatched `os.name` (that breaks `Path()` itself). One test runs real git: the
common dir a LINKED worktree reports, which is the fact `repo_name` relies on.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from sessiontracking.store.layout import (
    DATA_FOLDER, Folder, FolderKind, GitdirFile, classify_folder, data_home, default_git_data,
    missing_git_data, read_gitdir_file, repo_name,
)

POSIX, WINDOWS = "posix", "nt"


# ---- the default git-data path ----------------------------------------------------------------------

def test_on_posix_the_git_data_goes_under_local_share(tmp_path):
    home = tmp_path / "home"
    assert default_git_data("proj", os_name=POSIX, environ={}, home=home) == \
        home / ".local" / "share" / "session-tracking" / "proj.git"


def test_on_posix_localappdata_is_ignored(tmp_path):
    home = tmp_path / "home"
    environ = {"LOCALAPPDATA": str(tmp_path / "LocalAppData")}
    assert data_home(os_name=POSIX, environ=environ, home=home) == home / ".local" / "share"


def test_on_windows_the_git_data_goes_under_localappdata(tmp_path):
    local = tmp_path / "Users" / "me" / "AppData" / "Local"
    assert default_git_data("proj", os_name=WINDOWS, environ={"LOCALAPPDATA": str(local)},
                            home=tmp_path / "home") == local / "session-tracking" / "proj.git"


@pytest.mark.parametrize("environ", [{}, {"LOCALAPPDATA": ""}, {"LOCALAPPDATA": "   "}],
                         ids=["unset", "empty", "whitespace"])
def test_on_windows_without_localappdata_it_falls_back_to_appdata_local_in_the_home(tmp_path, environ):
    home = tmp_path / "home"
    assert data_home(os_name=WINDOWS, environ=environ, home=home) == home / "AppData" / "Local"


def test_the_data_folder_is_named_after_the_package():
    assert DATA_FOLDER == "session-tracking"


# ---- <repo>: the main work tree's folder name --------------------------------------------------------

@pytest.mark.parametrize("common_dir, name", [
    ("/work/proj/.git", "proj"),
    ("/work/OneDrive - Corp/my proj/.git", "my proj"),
    ("/srv/proj.git", "proj"),
    ("/srv/store", "store"),
    ("/work/super/.git/modules/foo", "foo"),
    ("/srv/app.v2", "app.v2"),
    ("/srv/app.v2.git", "app.v2"),
], ids=["clone", "spaces", "bare-dot-git", "bare-plain", "submodule", "dotted-name", "dotted-bare"])
def test_the_repo_name_is_read_off_the_common_dir(common_dir, name):
    assert repo_name(Path(common_dir)) == name


@pytest.mark.skipif(shutil.which("git") is None, reason="git not available")
def test_a_linked_worktree_reports_the_main_checkouts_common_dir_so_the_name_is_the_same(tmp_path):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t",
               GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

    def git(cwd, *args):
        return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, encoding="utf-8",
                              check=True).stdout.strip()

    git(tmp_path, "init", "-q", "-b", "main", "proj")
    git(tmp_path / "proj", "commit", "-q", "--allow-empty", "-m", "init")
    git(tmp_path / "proj", "worktree", "add", "-q", str(tmp_path / "proj-feature"), "-b", "feature")
    from_main = (tmp_path / "proj" / git(tmp_path / "proj", "rev-parse", "--git-common-dir")).resolve()
    from_linked = (tmp_path / "proj-feature" /
                   git(tmp_path / "proj-feature", "rev-parse", "--git-common-dir")).resolve()

    assert from_main == from_linked
    assert repo_name(from_linked) == "proj"


# ---- the pointer file -------------------------------------------------------------------------------

def _dot_git(folder: Path, data: bytes) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    dot_git = folder / ".git"
    dot_git.write_bytes(data)
    return dot_git


def test_a_gitdir_file_is_read_as_its_line_and_its_target(tmp_path):
    data = tmp_path / "data" / "proj.git"
    dot_git = _dot_git(tmp_path / "F", f"gitdir: {data}\n".encode())
    assert read_gitdir_file(dot_git) == GitdirFile(line=f"gitdir: {data}", target=data)


def test_a_relative_gitdir_is_joined_to_the_folder_holding_the_file(tmp_path):
    dot_git = _dot_git(tmp_path / "F", b"gitdir: ../data/proj.git\n")
    assert read_gitdir_file(dot_git) == GitdirFile(line="gitdir: ../data/proj.git",
                                                   target=tmp_path / "F" / ".." / "data" / "proj.git")


def test_a_crlf_line_ending_is_not_part_of_the_target(tmp_path):
    data = tmp_path / "data" / "proj.git"
    dot_git = _dot_git(tmp_path / "F", f"gitdir: {data}\r\n".encode())
    assert read_gitdir_file(dot_git).target == data


def test_a_target_with_spaces_is_kept_intact(tmp_path):
    data = tmp_path / "AppData Local" / "my proj.git"
    dot_git = _dot_git(tmp_path / "OneDrive - Corp", f"gitdir: {data}\n".encode())
    assert read_gitdir_file(dot_git).target == data


def test_a_directory_is_no_pointer_file(tmp_path):
    (tmp_path / "F" / ".git").mkdir(parents=True)
    assert read_gitdir_file(tmp_path / "F" / ".git") is None


def test_an_absent_file_is_no_pointer_file(tmp_path):
    assert read_gitdir_file(tmp_path / "F" / ".git") is None


@pytest.mark.parametrize("data", [
    b"", b"\n", b"not a pointer\n", b"gitdir:\n", b"gitdir: \n", b"gitdir: /a\ngitdir: /b\n",
    b"\xff\xfe\x00g", b"GITDIR: /a\n",
], ids=["empty", "blank-line", "prose", "no-target", "blank-target", "two-lines", "not-utf8", "capitals"])
def test_anything_else_is_no_pointer_file_and_never_raises(tmp_path, data):
    assert read_gitdir_file(_dot_git(tmp_path / "F", data)) is None


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="no symlinks")
def test_a_symlink_to_a_pointer_file_is_not_one(tmp_path):
    real = _dot_git(tmp_path / "elsewhere", f"gitdir: {tmp_path / 'data'}\n".encode())
    (tmp_path / "F").mkdir()
    (tmp_path / "F" / ".git").symlink_to(real)
    assert read_gitdir_file(tmp_path / "F" / ".git") is None


# ---- the git data a pointer names, when it is gone (3.2 imports this) -------------------------------

def _store(tmp_path: Path, *, data_present: bool) -> tuple:
    folder, data = tmp_path / "OneDrive - Corp" / "proj", tmp_path / "local" / "proj.git"
    _dot_git(folder, f"gitdir: {data}\n".encode())
    (folder / "context.md").write_bytes(b"# Context\n")
    if data_present:
        data.mkdir(parents=True)
    return folder, data


def test_missing_git_data_names_the_path_that_is_gone(tmp_path):
    folder, data = _store(tmp_path, data_present=False)
    assert missing_git_data(folder) == data


def test_missing_git_data_is_none_when_the_data_is_there(tmp_path):
    folder, _ = _store(tmp_path, data_present=True)
    assert missing_git_data(folder) is None


def test_missing_git_data_is_none_for_a_folder_that_is_no_store(tmp_path):
    (tmp_path / "plain").mkdir()
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    assert missing_git_data(tmp_path / "plain") is None
    assert missing_git_data(tmp_path / "repo") is None
    assert missing_git_data(tmp_path / "absent") is None


# ---- what a folder is -------------------------------------------------------------------------------

def test_an_absent_folder(tmp_path):
    assert classify_folder(tmp_path / "F") == Folder(tmp_path / "F", FolderKind.ABSENT)


def test_an_empty_folder(tmp_path):
    (tmp_path / "F").mkdir()
    assert classify_folder(tmp_path / "F") == Folder(tmp_path / "F", FolderKind.EMPTY)


def test_a_file_is_not_a_folder(tmp_path):
    (tmp_path / "F").write_bytes(b"x")
    assert classify_folder(tmp_path / "F").kind is FolderKind.NOT_A_FOLDER


def test_a_folder_holding_its_git_data_is_a_repository(tmp_path):
    (tmp_path / "F" / ".git").mkdir(parents=True)
    assert classify_folder(tmp_path / "F").kind is FolderKind.REPOSITORY


def test_a_store_whose_data_is_there(tmp_path):
    folder, data = _store(tmp_path, data_present=True)
    found = classify_folder(folder)
    assert (found.kind, found.pointer) == (FolderKind.STORE, GitdirFile(f"gitdir: {data}", data))


def test_a_store_whose_data_is_gone(tmp_path):
    folder, data = _store(tmp_path, data_present=False)
    found = classify_folder(folder)
    assert (found.kind, found.pointer) == (FolderKind.STORE_DATA_GONE, GitdirFile(f"gitdir: {data}", data))


def test_a_dot_git_file_that_is_no_pointer(tmp_path):
    _dot_git(tmp_path / "F", b"not a pointer\n")
    assert classify_folder(tmp_path / "F").kind is FolderKind.UNREADABLE_POINTER


def test_a_non_empty_folder_with_no_dot_git_is_foreign_and_lists_what_it_holds(tmp_path):
    folder = tmp_path / "F"
    (folder / "sub").mkdir(parents=True)
    (folder / "b.txt").write_bytes(b"b")
    (folder / "a.txt").write_bytes(b"a")
    assert classify_folder(folder) == Folder(folder, FolderKind.FOREIGN, entries=("a.txt", "b.txt", "sub"))
