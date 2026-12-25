"""How `handoff/gitio.py` reads the names `git status --porcelain` prints, and which of the paths asked it takes them
for (T-232, ground A: D7 M18 and M34, X-M35, X-M36).

Unit-sized on purpose. Since the uncommitted-files sentence prints git's own names (step 4.2, C4), `paths_listed` is
read by the commands for EMPTINESS alone, so none of them shows how it matches a path: only the function can be asked.
Pure functions, no sequence — the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`) collapses to
builder nouns and one verdict line per test; no git runs.
"""

import pytest

from sessiontracking.handoff import gitio

#: A name git put in double quotes, its bytes escaped: (the porcelain line, the name on disk).
QUOTED = [
    pytest.param('?? "caf\\303\\251.md"', "café.md", id="a-letter-outside-ascii"),
    pytest.param('?? "a \\"b\\".md"', 'a "b".md', id="a-double-quote"),
    pytest.param('?? "tab\\there.md"', "tab\there.md", id="a-tab"),
]


@pytest.mark.parametrize("line, name", QUOTED)
def test_a_name_git_quoted_is_read_as_the_disk_spells_it(line, name):
    """M18: the quotes are taken off AND the escapes inside them undone."""
    assert gitio.porcelain_names([line]) == [name]


def test_a_change_git_listed_is_never_named_as_none(tmp_path):
    """M34: git listed a change, and no path asked matches its name — then git's name is the answer: an empty one
    would read as "nothing is uncommitted", and the stage would go through."""
    assert gitio.paths_listed([tmp_path / "asked.md"], ["?? other.md"], tmp_path) == [tmp_path / "other.md"]


#: A name and the path asked, one inside the other: (the path asked, the porcelain line).
ONE_INSIDE_THE_OTHER = [
    pytest.param("sessions", "?? sessions/stray.md", id="a-file-below-the-folder-asked"),
    pytest.param("sessions/entry.md", "?? sessions/", id="a-folder-git-lists-whole-above-the-file-asked"),
]


@pytest.mark.parametrize("asked, line", ONE_INSIDE_THE_OTHER)
def test_a_name_inside_a_path_asked_or_around_it_is_that_paths(tmp_path, asked, line):
    """X-M35: git names a change by its file, or by a new folder whole; the answer is the path that was ASKED."""
    assert gitio.paths_listed([tmp_path / asked, tmp_path / "context.md"], [line], tmp_path) == [tmp_path / asked]


@pytest.mark.parametrize("ignores_letter_case, found", [(True, "context.md"), (False, "CONTEXT.md")],
                         ids=["one-file-whatever-its-case", "two-files"])
def test_a_name_in_another_case_is_the_path_asked_only_where_the_disk_says_so(tmp_path, monkeypatch,
                                                                              ignores_letter_case, found):
    """X-M36: git spells a name as its index does. Where the disk ignores letter case that is the path asked; where it
    does not, it is another file, answered under git's own name. The disk's answer is stood in for: it has tests of
    its own (`test_paths_git_is_handed.py`), and most disks this runs on give one of the two alone."""
    monkeypatch.setattr(gitio, "ignores_letter_case", lambda top: ignores_letter_case)
    assert gitio.paths_listed([tmp_path / "context.md"], [" M CONTEXT.md"], tmp_path) == [tmp_path / found]
