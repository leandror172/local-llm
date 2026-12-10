"""A new arc's key and name, checked before anything is written (session-arcs step 1.8, slice A;
ARC-D13, AB-D22).

`st-arc start` / `adopt` refuse a key that

1. another arc already holds — read from every `arc.yaml` under the layout's arcs folder on every
   local branch and every remote-tracking ref AS THEY ARE (nothing is fetched), and in the working
   tree. A closed arc still holds its key: retirement is the folder staying (ARC-D13). The arc's
   FOLDER name must be new too, also where case alone differs;
2. already occurs as a `KEY-<digit>` prefix in tracked text — one `git grep`, filtered by the
   locator's own boundary rule (`key_prefix_pattern`);
3. is reserved — the register's `task_key`, and the no-arc handle letter `s` in either case.

and a key of the wrong FORMAT (`arc.validate_key`). With the 2-6 character format a one-letter key
is refused by format first, so rule 3 can fire through `check_new_arc` only for a longer `task_key`
(AB-D22): its test uses `OPS`, and a control shows the FORMAT rule refusing `T`.

The reader is also what `st-arc list` prints from: one record per arc folder and `arc.yaml` content,
naming every ref (and the working tree) that carries it.

Every refusal is asserted by its OWN sentence. One repository serves the module (each mutation
row reruns this whole file): branches `main`, `feat/closed`, `feat/moved`; a remote-tracking ref
whose local branch is gone; a branch pushed to the remote AFTER the last fetch, which must NOT be
seen; an untracked arc in the working tree. Self-contained on purpose — the mutation tool copies
one test file plus conftest.py.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from sessiontracking.arc import ArcMeta
from sessiontracking.arcs.keys import (
    WORKING_TREE, ArcNameInUseRefusal, KeyInTrackedTextRefusal, KeyInUseRefusal, MalformedArcNameRefusal,
    MalformedKeyRefusal, NewArcRefusal, ReservedKeyRefusal, UnreadableArcRefusal, check_new_arc,
    refuse_reserved_key, scan_arcs, tracked_key_prefixes,
)
from sessiontracking.handoff.gitio import SubprocessGit, parse_cat_file_batch
from sessiontracking.register import Register
from sessiontracking.roots import Roots

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git not available")

TRACKING = ".tracking"
ARCS = f"{TRACKING}/arcs"
REGISTER = Register({}, version=2, task_key="OPS")
DEFAULT_REGISTER = Register({}, version=2)

# The refusals' own sentences.
KEY_TAKEN = "a key is never reused, a closed arc's included"
NAME_TAKEN = "the folder is an arc's only name"
UNREADABLE = "it cannot be shown NOT to hold key"
NOT_FETCHED = "nothing was fetched"
IN_TEXT = "would mint ids those lines already spell"
RESERVED_TASK_KEY = "it is the register's task_key, the key of every task id filed outside an arc"
RESERVED_HANDLE = "`s` is the handle letter of sessions outside any arc"
BAD_FORMAT = "must be uppercase ASCII letters and digits, 2-6 characters"
BAD_NAME = "must be one folder name"


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          encoding="utf-8").stdout.strip()


def _init(repo: Path) -> None:
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)


def _arc_yaml(key: str, *, status: str = "open", branch: str = "feat/x", title: str = "") -> str:
    extra = f"title: {title}\n" if title else ""
    return f"key: {key}\n{extra}status: {status}\nbranch: {branch}\ncreated: 2026-12-07\n"


def _put(repo: Path, path: str, text) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(text, bytes):
        target.write_bytes(text)
    else:
        target.write_text(text, encoding="utf-8")


def _commit(repo: Path, message: str, *paths: str) -> None:
    _git(repo, "add", "--", *paths)
    _git(repo, "commit", "-q", "-m", message)


# The Phase 1 exit example (ARC-D13): `GPT` is refused because tracked text says "GPT-5"; `GPX` passes.
MODELS = ("# Models\n"
          "We compared GPT-5 with a local 14B.\n"
          "GPT-4o was slower.\n"
          "XGPT-5 is not an id of GPT: a letter comes before it.\n"
          "gpt-5 in lower case is not one either.\n"
          "(GPT-5.1) in parentheses.\n"
          "Two on one line: GPT-5 and GPT-6.\n")
EVAL = "First GPT-3 run.\nnothing here\nThen GPT-35 turbo.\nv.GPT-5 is continued by a dot.\nGPT-7 last.\n"
#: Every tracked line the scan must find for GPT, in git grep's order.
GPT_LINES = ["docs/eval.md:1", "docs/eval.md:3", "docs/eval.md:5",
             "docs/models.md:2", "docs/models.md:3", "docs/models.md:6", "docs/models.md:7"]


@pytest.fixture(scope="module")
def repo(tmp_path_factory) -> Path:
    base = tmp_path_factory.mktemp("arc-keys")
    remote, work, other = base / "remote.git", base / "work", base / "other"
    _git(base, "init", "-q", "--bare", str(remote))
    _init(work)
    _git(work, "remote", "add", "origin", str(remote))

    _put(work, f"{ARCS}/oficina/arc.yaml", _arc_yaml("OF", branch="feat/of", title="oficina — context"))
    _put(work, f"{ARCS}/stub/tasks.md", "- [ ] a folder with no arc.yaml\n")
    _put(work, f"{ARCS}/README.md", "A file beside the arc folders is no arc.\n")
    _put(work, "docs/models.md", MODELS)
    _put(work, "docs/eval.md", EVAL)
    _put(work, "bin/blob.dat", b"GPT-5\x00\x01\x02 binary\n")
    _commit(work, "init", ARCS, "docs", "bin")

    _git(work, "checkout", "-q", "-b", "feat/closed")
    _put(work, f"{ARCS}/old/arc.yaml", _arc_yaml("OLD", status="closed", branch="feat/old"))
    _commit(work, "an arc that was closed", ARCS)

    _git(work, "checkout", "-q", "-b", "feat/moved", "main")
    _put(work, f"{ARCS}/oficina/arc.yaml", _arc_yaml("OF", branch="feat/of2", title="oficina — context"))
    _commit(work, "the arc moved to another branch", ARCS)

    _git(work, "checkout", "-q", "-b", "feat/remote", "main")
    _put(work, f"{ARCS}/remote/arc.yaml", _arc_yaml("RM"))
    _commit(work, "an arc that lives on the remote only", ARCS)
    _git(work, "push", "-q", "origin", "main", "feat/remote")
    _git(work, "checkout", "-q", "main")
    _git(work, "branch", "-q", "-D", "feat/remote")       # now only refs/remotes/origin/feat/remote
    _git(work, "fetch", "-q", "origin")                    # the FIXTURE fetches; the code never does
    _git(work, "remote", "set-head", "origin", "main")     # refs/remotes/origin/HEAD, a symbolic ref

    _git(base, "clone", "-q", str(remote), str(other))
    for key, value in (("user.name", "t"), ("user.email", "t@t"), ("commit.gpgsign", "false")):
        _git(other, "config", key, value)
    _git(other, "checkout", "-q", "-b", "feat/unfetched")
    _put(other, f"{ARCS}/unfetched/arc.yaml", _arc_yaml("UF"))
    _commit(other, "pushed after work's last fetch", ARCS)
    _git(other, "push", "-q", "origin", "feat/unfetched")

    _put(work, f"{ARCS}/draft/arc.yaml", _arc_yaml("DR"))  # untracked: the working tree's own arc
    _put(work, "scratch.md", "GPT-5 in an untracked file\n")
    return work


def _scan(repo: Path):
    return scan_arcs(SubprocessGit(repo), repo / ARCS)


def _check(repo: Path, key: str, name: str = "new-arc", register: Register = REGISTER) -> None:
    git = SubprocessGit(repo)
    check_new_arc(key, name, register=register, roots=Roots(repo, repo / TRACKING), project=git, store=git)


def _refused(repo: Path, key: str, name: str = "new-arc", register: Register = REGISTER,
             refusal=NewArcRefusal) -> str:
    with pytest.raises(refusal) as caught:
        _check(repo, key, name, register)
    return str(caught.value)


# ---- the reader: every arc on every ref, as it is ---------------------------------------------------

def test_every_local_branch_remote_tracking_ref_and_the_working_tree_is_read(repo):
    keys = sorted((record.name, record.meta.key) for record in _scan(repo).arcs)
    assert keys == [("draft", "DR"), ("oficina", "OF"), ("oficina", "OF"), ("old", "OLD"), ("remote", "RM")]


def test_the_refs_are_read_in_three_git_processes_however_many_there_are(repo, monkeypatch):
    """Every ref's arcs folder through ONE `cat-file --batch`, every record through another, after
    one `for-each-ref`. Listing the folder once per ref took 1.4 s on a repository with 34 refs — and
    the session summary's open-arc list pays for this reader at every session start (step 2.2)."""
    from sessiontracking.handoff import gitio
    assert len(SubprocessGit(repo).branch_refs()) >= 5
    calls, real = [], subprocess.run
    monkeypatch.setattr(gitio.subprocess, "run", lambda command, *a, **k: calls.append(command[1]) or real(command, *a, **k))

    scan = _scan(repo)

    assert calls == ["for-each-ref", "cat-file", "cat-file"]
    assert {record.name for record in scan.arcs} >= {"oficina", "old", "remote"}


def test_one_arc_yaml_on_many_refs_is_one_record_naming_each_ref(repo):
    """`origin/HEAD` points at `origin/main`: a symbolic ref is not a place of its own. `feat/remote`
    branched from `main`, so it carries main's `oficina` too."""
    records = {record.meta.branch: record for record in _scan(repo).arcs if record.name == "oficina"}
    assert records["feat/of"].where == (WORKING_TREE, "refs/heads/feat/closed", "refs/heads/main",
                                        "refs/remotes/origin/feat/remote", "refs/remotes/origin/main")
    assert records["feat/of2"].where == ("refs/heads/feat/moved",)


def test_a_ref_only_on_the_unfetched_remote_is_not_seen(repo):
    """`feat/unfetched` was pushed to the remote after this checkout's last fetch. The scan reads the
    refs this checkout HAS and never fetches, so arc `unfetched` (key UF) is invisible to it — and UF
    passes every check. The fixture made `origin/feat/remote` by fetching; the code under test did not."""
    scan = _scan(repo)
    assert "unfetched" not in {record.name for record in scan.arcs} | {folder.name for folder in scan.folders}
    assert not any("unfetched" in ref for ref in _git(repo, "for-each-ref", "--format=%(refname)").split())
    _check(repo, "UF", "unfetched")


def test_a_remote_tracking_ref_is_read_without_its_local_branch(repo):
    (remote,) = [record for record in _scan(repo).arcs if record.name == "remote"]
    assert remote.where == ("refs/remotes/origin/feat/remote",)


def test_the_working_tree_arcs_folder_is_read_too(repo):
    (draft,) = [record for record in _scan(repo).arcs if record.name == "draft"]
    assert draft.where == (WORKING_TREE,) and draft.meta == ArcMeta(
        key="DR", status="open", branch="feat/x", created=draft.meta.created)


def test_an_arc_seen_on_a_ref_and_in_the_working_tree_names_both_working_tree_first(repo):
    """`main` is checked out: its `oficina` is on disk as committed, and no `old` is."""
    (oficina,) = [record for record in _scan(repo).arcs if record.meta.branch == "feat/of"]
    assert oficina.where[0] == WORKING_TREE
    (old,) = [record for record in _scan(repo).arcs if record.name == "old"]
    assert old.where == ("refs/heads/feat/closed",)


def test_a_folder_without_arc_yaml_is_a_folder_in_use_that_holds_no_key(repo):
    scan = _scan(repo)
    assert "stub" in {folder.name for folder in scan.folders}
    assert "stub" not in {record.name for record in scan.arcs} and scan.unreadable == ()


def test_every_folder_names_where_it_was_seen(repo):
    folders = {folder.name: folder.where for folder in _scan(repo).folders}
    assert folders["remote"] == ("refs/remotes/origin/feat/remote",)
    assert folders["draft"] == (WORKING_TREE,)
    assert set(folders) == {"draft", "old", "oficina", "remote", "stub"}


# ---- rule 1: another arc's key, and a folder name in use --------------------------------------------

@pytest.mark.parametrize("key, arc", [("OF", "oficina"), ("OLD", "old"), ("RM", "remote"), ("DR", "draft")],
                         ids=["open-arc", "closed-arc", "remote-tracking-only", "working-tree-only"])
def test_a_key_another_arc_holds_is_refused(repo, key, arc):
    reason = _refused(repo, key, refusal=KeyInUseRefusal)
    assert f"key '{key}' is already the key of arc '{arc}'" in reason and KEY_TAKEN in reason
    assert NOT_FETCHED in reason


def test_the_refusal_names_where_the_key_was_seen(repo):
    reason = _refused(repo, "RM", refusal=KeyInUseRefusal)
    assert "origin/feat/remote" in reason


@pytest.mark.parametrize("name, taken", [("oficina", "oficina"), ("Oficina", "oficina"), ("stub", "stub"),
                                         ("remote", "remote"), ("DRAFT", "draft")],
                         ids=["same", "case-alone", "no-arc-yaml", "remote-tracking-only", "working-tree-only"])
def test_an_arc_folder_name_in_use_is_refused(repo, name, taken):
    reason = _refused(repo, "NEW", name, refusal=ArcNameInUseRefusal)
    assert f"arc name '{name}' is already taken by the arc folder '{taken}'" in reason and NAME_TAKEN in reason


# ---- rule 2: a KEY-<digit> prefix in tracked text — the Phase 1 exit example -------------------------

def test_gpt_is_refused_because_tracked_text_says_gpt_5(repo):
    reason = _refused(repo, "GPT", refusal=KeyInTrackedTextRefusal)
    assert IN_TEXT in reason
    assert "key 'GPT' already occurs as a `GPT-<number>` prefix on 7 tracked lines" in reason
    assert ", ".join(GPT_LINES[:5]) + ", and 2 more" in reason


def test_gpx_in_the_same_repository_passes_every_check(repo):
    _check(repo, "GPX", "gpx-arc")


def test_the_scan_counts_tracked_text_only_with_the_locators_boundary(repo):
    """Not counted: `XGPT-5` / `v.GPT-5` (continued on the left), `gpt-5`, the binary file, the
    untracked `scratch.md`. Counted: `GPT-4o`, `(GPT-5.1)`, `GPT-35` — each starts an id GPT would mint."""
    found = [f"{hit.path}:{hit.line}" for hit in tracked_key_prefixes(SubprocessGit(repo), "GPT")]
    assert found == GPT_LINES


def test_a_key_in_no_tracked_text_finds_nothing(repo):
    assert tracked_key_prefixes(SubprocessGit(repo), "GPX") == []


def test_up_to_five_lines_are_shown_and_none_is_called_more(tmp_path):
    work = tmp_path / "work"
    _init(work)
    _put(work, "a.md", "ZZ-1\nZZ-2\n")  # ZZ: no arc will take it, so this file may spell its ids
    _commit(work, "two", "a.md")
    reason = _refused(work, "ZZ", refusal=KeyInTrackedTextRefusal)
    assert "on 2 tracked lines: a.md:1, a.md:2 —" in reason and "more" not in reason


# ---- rule 3: reserved keys --------------------------------------------------------------------------

def test_the_registers_task_key_is_reserved(repo):
    """`OPS` appears in no tracked text and no arc: only the reserved rule can refuse it."""
    reason = _refused(repo, "OPS", refusal=ReservedKeyRefusal)
    assert f"key 'OPS' is reserved: {RESERVED_TASK_KEY}" in reason


def test_the_same_key_passes_under_a_register_with_another_task_key(repo):
    _check(repo, "OPS", register=DEFAULT_REGISTER)


def test_a_one_letter_task_key_is_refused_by_format_not_as_reserved(repo):
    """The control AB-D22 asks for: `T` is the default task_key, but the format rule refuses it first."""
    reason = _refused(repo, "T", register=DEFAULT_REGISTER, refusal=MalformedKeyRefusal)
    assert BAD_FORMAT in reason and "reserved" not in reason


@pytest.mark.parametrize("key", ["s", "S"], ids=["lower", "upper"])
def test_the_no_arc_handle_letter_is_reserved_in_either_case(key):
    """Unreachable through `check_new_arc` (format refuses one letter first), so asked directly."""
    with pytest.raises(ReservedKeyRefusal) as caught:
        refuse_reserved_key(key, DEFAULT_REGISTER)
    assert f"key '{key}' is reserved: {RESERVED_HANDLE}" in str(caught.value)


def test_a_key_that_is_neither_is_not_reserved():
    refuse_reserved_key("SS", REGISTER)


# ---- format -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("key", ["gpt", "G", "GPT-5", "1AB", "ABCDEFG", ""],
                         ids=["lowercase", "one-letter", "hyphen", "digit-first", "seven", "empty"])
def test_a_malformed_key_is_refused_before_anything_is_read(tmp_path, key):
    """`tmp_path` is no repository: a check that ran git first would fail otherwise."""
    git = SubprocessGit(tmp_path)
    with pytest.raises(MalformedKeyRefusal) as caught:
        check_new_arc(key, "new-arc", register=REGISTER, roots=Roots(tmp_path, tmp_path), project=git, store=git)
    assert BAD_FORMAT in str(caught.value) and "choose another key" in str(caught.value)


@pytest.mark.parametrize("name", ["../x", "a/b", "", "{arc}"], ids=["parent", "nested", "empty", "template"])
def test_a_name_that_is_not_one_folder_is_refused(tmp_path, name):
    git = SubprocessGit(tmp_path)
    with pytest.raises(MalformedArcNameRefusal) as caught:
        check_new_arc("NEW", name, register=REGISTER, roots=Roots(tmp_path, tmp_path), project=git, store=git)
    assert BAD_NAME in str(caught.value)


# ---- an arc.yaml that cannot be read ----------------------------------------------------------------

@pytest.fixture()
def broken(tmp_path) -> Path:
    """A repository whose branch `feat/broken` holds an arc.yaml that is not YAML, whose branch
    `feat/latin1` holds one that is not UTF-8, and whose branch `feat/tree` holds one that is a
    folder. `main` holds an arc folder whose name has a space, with no arc.yaml: git answers
    `<request> missing` for it, and the request has a space too."""
    work = tmp_path / "work"
    _init(work)
    _put(work, "README.md", "x\n")
    _put(work, f"{ARCS}/my arc/tasks.md", "- [ ] no arc.yaml here\n")
    _commit(work, "init", "README.md", ARCS)
    _git(work, "checkout", "-q", "-b", "feat/broken")
    _put(work, f"{ARCS}/broken/arc.yaml", "key: [OF\nstatus: open\n")
    _commit(work, "broken", ARCS)
    _git(work, "checkout", "-q", "-b", "feat/latin1", "main")
    _put(work, f"{ARCS}/latin/arc.yaml", "key: LA\ntitle: caf\xe9\n".encode("latin-1"))
    _commit(work, "latin-1", ARCS)
    _git(work, "checkout", "-q", "-b", "feat/tree", "main")
    _put(work, f"{ARCS}/dir/arc.yaml/inside.txt", "a folder named arc.yaml\n")
    _commit(work, "a folder named arc.yaml", ARCS)
    _git(work, "checkout", "-q", "main")
    return work


def test_an_unreadable_arc_yaml_is_reported_by_the_reader_not_raised(broken):
    """`st-arc list` prints from the same reader: one broken file must not hide every other arc."""
    scan = _scan(broken)
    unreadable = {(item.name, item.file, item.where) for item in scan.unreadable}
    assert unreadable == {("broken", f"{ARCS}/broken/arc.yaml", ("refs/heads/feat/broken",)),
                          ("latin", f"{ARCS}/latin/arc.yaml", ("refs/heads/feat/latin1",)),
                          ("dir", f"{ARCS}/dir/arc.yaml", ("refs/heads/feat/tree",))}
    assert scan.arcs == ()


def test_an_unreadable_arc_yaml_on_any_ref_refuses_naming_the_ref_and_the_file(broken):
    reason = _refused(broken, "NEW", refusal=UnreadableArcRefusal)
    assert f"{ARCS}/broken/arc.yaml (refs/heads/feat/broken) cannot be read" in reason
    assert UNREADABLE in reason and NOT_FETCHED in reason


def test_a_file_that_is_not_utf_8_is_unreadable_too(broken):
    (latin,) = [item for item in _scan(broken).unreadable if item.name == "latin"]
    assert "UTF-8" in latin.reason


def test_an_arc_yaml_that_is_a_folder_is_unreadable(broken):
    (folder,) = [item for item in _scan(broken).unreadable if item.name == "dir"]
    assert folder.reason == "it is a tree, not a file"


def test_a_folder_name_with_a_space_and_no_arc_yaml_is_a_folder_in_use(broken):
    folders = {folder.name: folder.where for folder in _scan(broken).folders}
    assert folders["my arc"] == (WORKING_TREE, "refs/heads/feat/broken", "refs/heads/feat/latin1",
                                 "refs/heads/feat/tree", "refs/heads/main")


def test_an_unreadable_arc_yaml_in_the_working_tree_names_the_working_tree(tmp_path):
    work = tmp_path / "work"
    _init(work)
    _put(work, "README.md", "x\n")
    _commit(work, "init", "README.md")
    _put(work, f"{ARCS}/draft/arc.yaml", "status: open\n")  # no key
    reason = _refused(work, "NEW", refusal=UnreadableArcRefusal)
    assert f"({WORKING_TREE}) cannot be read" in reason and "missing required fields" in reason


def test_a_repository_with_no_arcs_folder_anywhere_passes(tmp_path):
    work = tmp_path / "work"
    _init(work)
    _put(work, "README.md", "x\n")
    _commit(work, "init", "README.md")
    assert _scan(work).arcs == () and _scan(work).folders == ()
    _check(work, "NEW")


# ---- the adapter's reading of `git cat-file --batch` (bytes: its sizes count bytes) ------------------

def test_a_batch_answer_is_split_by_byte_size_not_by_characters():
    body = "title: oficina — context\nkey: OF\n".encode("utf-8")  # the em-dash is three bytes
    output = b"a" * 40 + b" blob " + str(len(body)).encode() + b"\n" + body + b"\n"
    assert parse_cat_file_batch(output + output) == [("a" * 40, "blob", body)] * 2


def test_a_missing_or_ambiguous_object_is_none_and_keeps_its_place():
    body = b"x\n"
    found = b"b" * 40 + b" blob 2\n" + body + b"\n"
    output = b"refs/heads/main:arcs/a/arc.yaml missing\n" + found + b"abc ambiguous\n"
    assert parse_cat_file_batch(output) == [None, ("b" * 40, "blob", body), None]


def test_content_that_looks_like_a_header_is_content():
    body = b"c" * 40 + b" blob 3\nxyz\n"  # a whole fake answer inside the object
    output = b"d" * 40 + b" blob " + str(len(body)).encode() + b"\n" + body + b"\n"
    assert parse_cat_file_batch(output) == [("d" * 40, "blob", body)]


def test_a_tree_is_answered_with_its_type():
    output = b"e" * 40 + b" tree 0\n\n"
    assert parse_cat_file_batch(output) == [("e" * 40, "tree", b"")]


def test_no_output_is_no_answers():
    assert parse_cat_file_batch(b"") == []


def test_a_missing_request_whose_path_has_a_space_is_none():
    """An arc folder's name may hold a space; git echoes the request as given."""
    output = b"refs/heads/main:.tracking/arcs/my arc/arc.yaml missing\n"
    assert parse_cat_file_batch(output) == [None]


@pytest.mark.parametrize("output, says", [
    (b"f" * 40 + b" blob 5", "ends inside a header at byte 0"),
    (b"f" * 40 + b" blob 5\nab", "is cut short in the object at byte 48"),
    (b"f" * 40 + b" blob 2\nabc\n", "is cut short in the object at byte 48"),
    (b"f" * 40 + b" blob two\nab\n", "not `<oid> <type> <size>`"),
], ids=["no-newline-after-the-header", "cut-short", "no-newline-after-the-content", "size-not-a-number"])
def test_output_that_is_not_whole_answers_is_refused(output, says):
    with pytest.raises(ValueError) as caught:
        parse_cat_file_batch(output)
    assert says in str(caught.value)


def test_fewer_answers_than_requests_is_refused(monkeypatch, tmp_path):
    from sessiontracking.handoff import gitio
    work = tmp_path / "work"
    _init(work)
    _put(work, "a.md", "x\n")
    _commit(work, "one", "a.md")
    monkeypatch.setattr(gitio, "parse_cat_file_batch", lambda output: [])
    with pytest.raises(ValueError, match="answered 0 of 1 requests"):
        SubprocessGit(work).read_objects(["HEAD:a.md"])


# ---- the layout, and the schema ---------------------------------------------------------------------

def test_the_arcs_folder_is_the_layouts(tmp_path):
    """A register whose `layout.arcs` is `work`: an arc there holds its key."""
    from sessiontracking.register import Layout
    work = tmp_path / "work"
    _init(work)
    _put(work, f"{TRACKING}/work/elsewhere/arc.yaml", _arc_yaml("EW"))
    _commit(work, "an arc under another arcs folder", TRACKING)
    register = Register({}, version=2, layout=Layout(arcs="work"))
    reason = _refused(work, "EW", register=register, refusal=KeyInUseRefusal)
    assert "key 'EW' is already the key of arc 'elsewhere'" in reason


def test_a_schema_1_register_is_refused_as_one(tmp_path):
    from sessiontracking.register import RegistryError
    git = SubprocessGit(tmp_path)
    with pytest.raises(RegistryError, match="arcs need register schema 2; this register is schema 1"):
        check_new_arc("NEW", "new-arc", register=Register({}, version=1), roots=Roots(tmp_path, tmp_path),
                      project=git, store=git)
