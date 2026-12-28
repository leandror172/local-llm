"""Tasks in a schema-2 register (session-arcs step 1.7, slice A; AB-D21 (2), (3)).

    task_key: L                # the KEY of every KEY-N id filed outside an arc — default T
    roles:
      ...:
        write_mode: checkoff   # THIS is what makes the role's file a task file — never its name

**The key outside any arc (AB-D21 (2)).** A schema-2 register states it as a top-level `task_key:`;
absent, it is `T`. ARC-D13's key format but one letter is enough (`T`, `L`). Stated with no value, it
is refused, not defaulted. Schema 1 does not read the key at all — a v1 register loads unchanged.

**What a task file is (AB-D21 (3)).** The file of a role whose `write_mode` is `checkoff`: at most one
such role per scope (one shared file, one per arc), its locator a `checklist`. An `append` role
whose file is a task file files new tasks (`is_task_append`). The roles below are named so that no
name says "tasks" where the write mode does not — code that looked a task file up by name fails here.

Every refusal is asserted by its OWN words: another rule may refuse the same input.
Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

from pathlib import Path

import pytest

from sessiontracking.register import (
    DEFAULT_TASK_KEY, Register, RegistryError, TaskFile, every_task_file, instantiate, is_task_append,
    load_register, task_files,
)

BOTH = (1, 2)
SHARED_TASKS = ("  backlog:\n    scope: shared\n    file: tasks.md\n"
                "    locator: {type: ref_block, key: backlog}\n    write_mode: append\n"
                "  shared-done:\n    scope: shared\n    file: tasks.md\n"
                "    locator: {type: checklist, scope: file}\n    write_mode: checkoff\n")
ARC_TASKS = ("  arc-backlog:\n    scope: arc\n    file: arcs/{arc}/tasks.md\n"
             "    locator: {type: ref_block, key: backlog}\n    write_mode: append\n"
             "  arc-done:\n    scope: arc\n    file: arcs/{arc}/tasks.md\n"
             "    locator: {type: checklist, scope: file}\n    write_mode: checkoff\n")
OTHER_ROLES = ("  current-status:\n    scope: shared\n    file: context.md\n"
               "    locator: {type: ref_block, key: current-status}\n    write_mode: replace\n"
               "  arc-status:\n    scope: arc\n    file: arcs/{arc}/context.md\n"
               "    locator: {type: ref_block, key: status}\n    write_mode: replace\n")


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "registry.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def _v2(roles: str = OTHER_ROLES + SHARED_TASKS + ARC_TASKS, *, top: str = "") -> str:
    """A schema-2 register; `top` is written VERBATIM before `roles:` (e.g. a `task_key:` line)."""
    return f"version: 2\n{top}roles:\n{roles}"


def _load(tmp_path, text: str) -> Register:
    return load_register(_write(tmp_path, text), schemas=BOTH)


def _refused(tmp_path, text: str) -> str:
    with pytest.raises(RegistryError) as refusal:
        _load(tmp_path, text)
    return str(refusal.value)


def _files(tasks) -> list:
    return [task.file for task in tasks]


# ---- the key outside any arc ---------------------------------------------------------------------

def test_without_the_key_tasks_outside_an_arc_are_t(tmp_path):
    assert DEFAULT_TASK_KEY == "T"
    assert _load(tmp_path, _v2()).task_key == "T"


@pytest.mark.parametrize("key", ["L", "T", "OPS", "T2", "ABCDEF", "'L'"],
                         ids=["one-letter", "the-default-stated", "letters", "a-digit", "six", "quoted"])
def test_the_register_states_the_key(tmp_path, key):
    assert _load(tmp_path, _v2(top=f"task_key: {key}\n")).task_key == key.strip("'")


TASK_KEY_REFUSAL = "task_key must be an uppercase letter followed by at most five uppercase letters or digits"


@pytest.mark.parametrize("raw", [
    "NO", "ON", "1", "'1T'", "t", "Tk", "T-", "'T-1'", "ABCDEFG", "''", "' T'", "'T '", '"T\\n"',
    "[T]", "{T: 1}", "'Ł'",
], ids=["no-is-bool", "on-is-bool", "a-number", "leading-digit", "lowercase", "mixed-case", "hyphen",
        "an-id-not-a-key", "seven", "empty", "leading-space", "trailing-space", "newline", "list", "mapping",
        "not-ascii"])
def test_a_key_that_is_not_a_task_key_is_refused_and_says_what_to_write(tmp_path, raw):
    message = _refused(tmp_path, _v2(top=f"task_key: {raw}\n"))
    assert TASK_KEY_REFUSAL in message and "quote it" in message


@pytest.mark.parametrize("raw", ["", " ~", " null"], ids=["no-value", "tilde", "null"])
def test_a_key_stated_with_no_value_is_refused_not_defaulted(tmp_path, raw):
    """`task_key:` left empty is a key someone meant to fill; `T` in its place would mint ids under
    the wrong key without a word."""
    message = _refused(tmp_path, _v2(top=f"task_key:{raw}\n"))
    assert TASK_KEY_REFUSAL in message and "NoneType" in message


def test_the_key_refusal_names_the_file(tmp_path):
    path = _write(tmp_path, _v2(top="task_key: t\n"))
    with pytest.raises(RegistryError) as refusal:
        load_register(path, schemas=BOTH)
    assert str(refusal.value).startswith(f"{path}: task_key")


def test_schema_1_does_not_read_the_key(tmp_path):
    """"A v1 register loads unchanged": schema 1 ignores every top-level key but `version:` and
    `roles:` — an unreadable `task_key:` included."""
    text = "version: 1\ntask_key: t-1\nroles:\n  a:\n    file: x.md\n"
    register = _load(tmp_path, text)
    assert register.version == 1 and register.task_key is None and register == {"a": {"file": "x.md"}}


def test_a_register_built_in_code_has_the_default_key_under_schema_2_and_none_under_1():
    assert Register({}, version=2).task_key == "T"
    assert Register({}, version=2, task_key="L").task_key == "L"
    assert Register({}, version=1, task_key="L").task_key is None


def test_one_arcs_register_keeps_the_key(tmp_path):
    """`instantiate` builds a NEW Register; the key must not be shed there as a plain copy sheds it."""
    register = _load(tmp_path, _v2(top="task_key: L\n"))
    assert instantiate(register, "p3").task_key == "L"


# ---- what makes a role's file a task file: write_mode checkoff, with a checklist locator ---------

def test_a_register_with_one_task_file_per_scope_loads(tmp_path):
    _load(tmp_path, _v2())


def test_a_register_with_no_task_file_loads(tmp_path):
    register = _load(tmp_path, _v2(OTHER_ROLES))
    assert task_files(register) == () and every_task_file(register, ["p3"]) == ()


ONE_PER_SCOPE = "a register has at most one task file per scope (one shared, one per arc)"
SECOND_SHARED = ("  more-done:\n    scope: shared\n    file: done.md\n"
                 "    locator: {type: checklist}\n    write_mode: checkoff\n")
SECOND_ARC = ("  more-arc-done:\n    scope: arc\n    file: arcs/{arc}/done.md\n"
              "    locator: {type: checklist}\n    write_mode: checkoff\n")


@pytest.mark.parametrize("extra, scope, names", [
    (SECOND_SHARED, "shared", "'shared-done', 'more-done'"),
    (SECOND_ARC, "arc", "'arc-done', 'more-arc-done'"),
], ids=["shared", "arc"])
def test_a_second_checkoff_role_in_a_scope_is_refused(tmp_path, extra, scope, names):
    message = _refused(tmp_path, _v2(OTHER_ROLES + SHARED_TASKS + ARC_TASKS + extra))
    assert ONE_PER_SCOPE in message and f"{names} are all {scope} roles" in message


def test_two_checkoff_roles_on_one_file_are_still_two(tmp_path):
    """The rule counts ROLES: two checkoff roles in one scope make "the" task file ambiguous even when
    they name the same file."""
    same_file = SECOND_SHARED.replace("done.md", "tasks.md")
    assert ONE_PER_SCOPE in _refused(tmp_path, _v2(OTHER_ROLES + SHARED_TASKS + same_file))


def test_the_one_per_scope_rule_is_per_scope(tmp_path):
    """The negative control: one shared and one arc checkoff role is the shape AB-D21 (3) decides."""
    register = _load(tmp_path, _v2(SHARED_TASKS + ARC_TASKS))
    assert _files(task_files(instantiate(register, "p3"))) == ["tasks.md", "arcs/p3/tasks.md"]


CHECKLIST_REFUSAL = "write_mode checkoff flips the one task line its id names, so its locator must be {type: checklist}"


@pytest.mark.parametrize("locator", ["{type: ref_block, key: backlog}", "~", "checklist", "{scope: file}",
                                     "{type: Checklist}", "[checklist]"],
                         ids=["ref-block", "none", "a-word", "no-type", "capitalised", "list"])
def test_a_checkoff_role_whose_locator_is_not_a_checklist_is_refused(tmp_path, locator):
    role = SHARED_TASKS.replace("{type: checklist, scope: file}", locator)
    message = _refused(tmp_path, _v2(OTHER_ROLES + role))
    assert CHECKLIST_REFUSAL in message and "'shared-done'" in message


def test_a_checklist_locator_is_not_required_of_other_write_modes(tmp_path):
    """The rule is about checkoff, not about every role near a task file: the append role above
    finds its block by a ref_block locator, and loads."""
    assert _load(tmp_path, _v2())["backlog"]["locator"]["type"] == "ref_block"


def test_a_role_named_like_a_task_role_is_not_one(tmp_path):
    """By the DEFINING property, never the name: `tasks-checkoff` that appends is no task file."""
    impostor = ("  tasks-checkoff:\n    scope: shared\n    file: notes.md\n"
                "    locator: {type: ref_block, key: notes}\n    write_mode: append\n")
    register = _load(tmp_path, _v2(OTHER_ROLES + impostor + SHARED_TASKS))
    assert _files(task_files(register)) == ["tasks.md"]
    assert not is_task_append(register, "tasks-checkoff")


# ---- the task files of a register ------------------------------------------------------------------

def test_one_arcs_register_has_the_shared_task_file_and_its_own(tmp_path):
    register = instantiate(_load(tmp_path, _v2()), "oficina-p3")
    tasks = task_files(register)
    assert tasks == (TaskFile("shared-done", register["shared-done"]),
                     TaskFile("arc-done", register["arc-done"]))
    assert _files(tasks) == ["tasks.md", "arcs/oficina-p3/tasks.md"]


def test_a_register_as_loaded_has_only_the_shared_task_file(tmp_path):
    """A session outside any arc files to the shared task file: the register names no one arc, so its
    arc task file is not one of THIS register's."""
    assert _files(task_files(_load(tmp_path, _v2()))) == ["tasks.md"]


def test_a_task_file_carries_what_the_locator_takes(tmp_path):
    """Slice B locates a task line with `locate(task.spec, text, task_id=...)` — the role's mapping
    with its file filled, its scope kept."""
    task = task_files(instantiate(_load(tmp_path, _v2()), "p3"))[1]
    assert task.spec == {"scope": "arc", "file": "arcs/p3/tasks.md",
                         "locator": {"type": "checklist", "scope": "file"}, "write_mode": "checkoff"}


def test_a_task_file_is_a_copy(tmp_path):
    register = _load(tmp_path, _v2())
    task_files(register)[0].spec["file"] = "elsewhere.md"
    for task in every_task_file(register, ["p3"]):
        task.spec["file"] = "elsewhere.md"
    assert register["shared-done"]["file"] == "tasks.md"
    assert register["arc-done"]["file"] == "arcs/{arc}/tasks.md"


def test_the_shared_task_file_comes_first_whatever_the_registers_order(tmp_path):
    register = _load(tmp_path, _v2(ARC_TASKS + SHARED_TASKS))
    assert _files(task_files(instantiate(register, "p3"))) == ["tasks.md", "arcs/p3/tasks.md"]
    assert _files(every_task_file(register, ["p3"])) == ["tasks.md", "arcs/p3/tasks.md"]


# ---- every task file: the shared one and each named arc's -----------------------------------------

def test_every_task_file_is_the_shared_one_then_each_arcs_in_the_order_given(tmp_path):
    tasks = every_task_file(_load(tmp_path, _v2()), ["p3", "handoff", "a1"])
    assert _files(tasks) == ["tasks.md", "arcs/p3/tasks.md", "arcs/handoff/tasks.md", "arcs/a1/tasks.md"]
    assert [task.role for task in tasks] == ["shared-done", "arc-done", "arc-done", "arc-done"]


def test_every_task_file_with_no_arcs_is_the_shared_one(tmp_path):
    assert _files(every_task_file(_load(tmp_path, _v2()), [])) == ["tasks.md"]


def test_every_task_file_follows_the_layout(tmp_path):
    roles = (OTHER_ROLES + SHARED_TASKS + ARC_TASKS).replace("arcs/{arc}/", "work/{arc}/")
    register = _load(tmp_path, _v2(roles, top="layout:\n  arcs: work\n"))
    assert _files(every_task_file(register, ["p3"])) == ["tasks.md", "work/p3/tasks.md"]


def test_every_task_file_without_an_arc_task_role_is_the_shared_one(tmp_path):
    """No arc-scoped checkoff role: every arc is one with no task file (AB-D21 (5) — the search
    skips it), which is not an error here."""
    assert _files(every_task_file(_load(tmp_path, _v2(OTHER_ROLES + SHARED_TASKS)), ["p3", "a1"])) == ["tasks.md"]


ONE_ARCS_REFUSAL = "every_task_file takes the register as loaded"


def test_every_task_file_refuses_one_arcs_register(tmp_path):
    """Its arc task file is filled already: asked for three arcs, it would name p3's three times."""
    with pytest.raises(RegistryError) as refusal:
        every_task_file(instantiate(_load(tmp_path, _v2()), "p3"), ["p3", "a1", "a2"])
    assert ONE_ARCS_REFUSAL in str(refusal.value) and "'arc-done'" in str(refusal.value)


def test_one_arcs_register_with_no_arc_task_role_is_not_refused(tmp_path):
    """The negative control: the refusal is about a FILLED arc task file, not about instantiation."""
    register = instantiate(_load(tmp_path, _v2(OTHER_ROLES + SHARED_TASKS)), "p3")
    assert _files(every_task_file(register, ["a1"])) == ["tasks.md"]


@pytest.mark.parametrize("name", ["../p3", "p3/x", "", ".", "{arc}", " p3", None],
                         ids=["parent", "two-segments", "empty", "here", "placeholder", "leading-space", "none"])
def test_a_task_file_is_never_derived_from_a_name_that_is_not_one_folder(tmp_path, name):
    with pytest.raises(RegistryError) as refusal:
        every_task_file(_load(tmp_path, _v2()), ["p3", name])
    assert "must be one folder name" in str(refusal.value)


# ---- a task append: an append role whose file is a task file --------------------------------------

@pytest.mark.parametrize("arc", [None, "p3"], ids=["as-loaded", "one-arcs"])
def test_an_append_role_on_a_task_file_files_tasks(tmp_path, arc):
    register = _load(tmp_path, _v2())
    register = instantiate(register, arc) if arc else register
    assert is_task_append(register, "backlog") and is_task_append(register, "arc-backlog")


def test_an_append_role_on_another_file_does_not(tmp_path):
    notes = ("  notes:\n    scope: shared\n    file: notes.md\n"
             "    locator: {type: ref_block, key: notes}\n    write_mode: append\n")
    assert not is_task_append(_load(tmp_path, _v2(OTHER_ROLES + SHARED_TASKS + notes)), "notes")


def test_a_role_on_a_task_file_that_does_not_append_does_not(tmp_path):
    register = _load(tmp_path, _v2())
    assert not is_task_append(register, "shared-done")
    assert not is_task_append(register, "current-status")


def test_with_no_task_file_nothing_files_tasks(tmp_path):
    backlog = SHARED_TASKS.split("  shared-done:")[0]
    assert not is_task_append(_load(tmp_path, _v2(OTHER_ROLES + backlog)), "backlog")


# ---- schema 1 has none of this ----------------------------------------------------------------------

@pytest.mark.parametrize("ask", [task_files, lambda r: every_task_file(r, []), lambda r: is_task_append(r, "a")],
                         ids=["task_files", "every_task_file", "is_task_append"])
def test_schema_1_finds_its_task_file_by_name_not_here(ask):
    register = Register({"a": {"file": "t.md", "write_mode": "checkoff",
                               "locator": {"type": "checklist"}}}, version=1)
    with pytest.raises(RegistryError) as refusal:
        ask(register)
    assert "task files by write_mode need register schema 2" in str(refusal.value)
