"""What the two counting steps count, and how their sentence is filled (session-arcs step 2.3).

`resume/counts.py` is pure: text in, a number, a set or a line out. These tests pin its four
functions. How a step reads its file, asks git, and is refused at config load is
tests/test_resume_count_steps.py.

The rules, each from a measurement on the five repos (2026-12-08):

- an OPEN task is the locator's — `- [ ]` at the very start of a line — so the number printed is
  the number of lines a checkoff could flip;
- a ref key counts where its OPENING marker stands alone on a line. "A marker anywhere in a line"
  counted seven non-blocks in llm (documentation of the grammar, example keys in a plan);
- a sentence is filled by literal replacement of `{count}` and `{key}`; no other brace means
  anything, so a sentence cannot fail to render.

Self-contained on purpose — the mutation tool copies one test file plus conftest.py.
"""

import pytest

from sessiontracking.register.locator import OPEN, task_lines
from sessiontracking.resume.counts import (
    LineTemplateError,
    check_line,
    fill_line,
    open_task_count,
    ref_keys_in,
)

# Markers are built, not written: a literal block marker in a tracked file is found by every
# tool that scans for them.
OPENING = "<!-- ref:{} -->"
CLOSING = "<!-- /ref:{} -->"
ARC_OPENING = "<!-- arc:{} -->"


def ref(key: str) -> str:
    return OPENING.format(key)


# ── open_task_count ──────────────────────────────────────────────────────────

TASKS = (
    "# Tasks\n"
    "\n"
    "- [ ] T-1 open\n"
    "- [x] T-2 done\n"
    "- [X] T-3 done, capital\n"
    "  - [ ] an indented step under T-3\n"
    "- [~] T-4 parked\n"
    "- [ ] T-5 open, with a body\n"
    "      and its second line\n"
    "* [ ] a star bullet\n"
    "-[ ] no space after the dash\n"
    "text - [ ] not at the start of the line\n"
    "- [ ]\n"
)


def test_open_tasks_are_the_unchecked_lines_at_the_start_of_a_line():
    assert open_task_count(TASKS) == 3  # T-1, T-5 and the bare `- [ ]`


def test_no_text_holds_no_task():
    assert open_task_count("") == 0


def test_text_without_a_task_line_counts_zero():
    assert open_task_count("# Tasks\n\nnothing filed yet\n- [x] T-1 done\n") == 0


def test_the_last_line_counts_without_a_newline_after_it():
    assert open_task_count("- [ ] T-1\n- [ ] T-2") == 2


@pytest.mark.parametrize("text", [TASKS, "", "- [ ] a\n- [ ] b\n", "- [x] a\n  - [ ] b\n"],
                         ids=["mixed", "empty", "two-open", "none-open"])
def test_the_count_is_the_locators_own(text):
    """One definition of an open task: what resume counts is what a checkoff can match."""
    assert open_task_count(text) == len(task_lines(text, marks=OPEN))


# ── ref_keys_in ──────────────────────────────────────────────────────────────


def test_an_opening_marker_alone_on_its_line_is_a_key():
    text = f"# Doc\n\n{ref('alpha')}\nbody\n{CLOSING.format('alpha')}\n"
    assert ref_keys_in(text) == {"alpha"}


def test_every_block_of_the_text_is_found():
    text = f"{ref('alpha')}\na\n{CLOSING.format('alpha')}\n\n{ref('beta-2')}\nb\n{CLOSING.format('beta-2')}\n"
    assert ref_keys_in(text) == {"alpha", "beta-2"}


def test_a_key_met_twice_is_one_key():
    assert ref_keys_in(f"{ref('alpha')}\n{ref('alpha')}\n") == {"alpha"}


def test_one_line_without_a_newline_is_read():
    assert ref_keys_in(ref("alpha")) == {"alpha"}


@pytest.mark.parametrize("line", [
    "  " + ref("alpha"),
    "\t" + ref("alpha"),
    ref("alpha") + "   ",
    ref("alpha") + "\t",
    ref("alpha") + "\r",
    "  " + ref("alpha") + " \r",
], ids=["spaces-before", "tab-before", "spaces-after", "tab-after", "carriage-return", "all-three"])
def test_spaces_tabs_and_a_carriage_return_around_the_marker_are_allowed(line):
    """A file with Windows line ends, split on the newline, leaves a carriage return (ARC-D17)."""
    assert ref_keys_in(f"before\n{line}\nafter\n") == {"alpha"}


@pytest.mark.parametrize("line", [
    "see " + ref("alpha"),
    ref("alpha") + " is the block",
    "> " + ref("alpha"),
    "`" + ref("alpha") + "`",
    "- [ ] T-9 fix " + ref("alpha") + " and the rest",
    ref("alpha") + "body" + CLOSING.format("alpha"),
], ids=["prose-before", "prose-after", "quoted", "backticks", "in-a-task", "block-on-one-line"])
def test_a_marker_with_other_text_on_its_line_is_not_a_block(line):
    assert ref_keys_in(f"{line}\n") == set()


@pytest.mark.parametrize("line", [
    ref("alpha") + "\x0c",
    "\x0b" + ref("alpha"),
    ref("alpha") + "\xa0",
    "\u3000" + ref("alpha"),
], ids=["form-feed-after", "vertical-tab-before", "no-break-space-after", "wide-space-before"])
def test_no_other_blank_character_may_share_the_markers_line(line):
    """Spaces, tabs and a carriage return, by name — not "whitespace", which in Python is wider."""
    assert ref_keys_in(f"{line}\n") == set()


@pytest.mark.parametrize("separator", ["\u2028", "\x0c", "\x1e", "\r"],
                         ids=["line-separator", "form-feed", "record-separator", "bare-carriage-return"])
def test_a_line_ends_at_a_newline_and_nowhere_else(separator):
    """A line is git's and the locator's: what a newline ends. `str.splitlines` also cuts at these,
    and would hand back the marker as if it stood alone."""
    assert ref_keys_in(f"a sentence{separator}{ref('alpha')}\n") == set()


def test_a_closing_marker_is_not_a_key():
    assert ref_keys_in(f"{CLOSING.format('alpha')}\n") == set()


def test_an_arc_marker_is_not_a_ref_key():
    """ARC-D7: an arc's blocks are outside the repository's ref namespace."""
    assert ref_keys_in(f"{ARC_OPENING.format('status')}\n{ref('alpha')}\n") == {"alpha"}


@pytest.mark.parametrize("key", ["", "KEY", "Alpha", "a.b", "{key}", "a b", "a_b", "(.*)", "[a-z0-9-]+"],
                         ids=["empty", "upper", "capital", "dot", "placeholder", "space", "underscore",
                              "regex", "char-class"])
def test_a_key_outside_the_key_characters_is_not_counted(key):
    assert ref_keys_in(f"{ref(key)}\n") == set()


@pytest.mark.parametrize("key", ["a", "0", "a-b", "-", "phase-2-5", "t81"],
                         ids=["letter", "digit", "hyphenated", "hyphen", "digits-inside", "letters-digits"])
def test_lowercase_letters_digits_and_hyphens_make_a_key(key):
    assert ref_keys_in(f"{ref(key)}\n") == {key}


@pytest.mark.parametrize("line", [
    "<!--ref:alpha-->",
    "<!-- ref:alpha-->",
    "<!--ref:alpha -->",
    "<!--  ref:alpha -->",
    "<!-- ref: alpha -->",
    "<!-- ref:alpha  -->",
    "<!-- REF:alpha -->",
    "<-- ref:alpha -->",
], ids=["no-spaces", "no-space-at-end", "no-space-at-start", "two-spaces-at-start", "space-after-colon",
        "two-spaces-at-end", "upper-prefix", "not-a-comment"])
def test_only_the_locators_spelling_of_the_marker_is_counted(line):
    """The locator finds `<!-- ref:KEY -->` exactly; a block it cannot find is not a key resume can
    promise."""
    assert ref_keys_in(f"{line}\n") == set()


def test_text_with_no_marker_holds_no_key():
    assert ref_keys_in("# Doc\n\njust prose\n") == set()
    assert ref_keys_in("") == set()


# ── check_line ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize("template", [
    "  {count} items pending",
    "  {count} items pending — see ref:{key}",
    "{count}",
    "{count} of {count}",
    "{key}: {count}",
], ids=["count", "count-and-key", "bare", "count-twice", "key-first"])
def test_a_template_of_its_steps_placeholders_is_accepted(template):
    assert check_line(template, {"count", "key"}) is None


@pytest.mark.parametrize("template", [
    "{count} {}",
    "{count} {0}",
    "{count} {Count}",
    "{count} { count }",
    "{count} {{0}}",
    "{count} } and {",
    "{count} {a-b}",
    "{count} {a1}",
    "{count} {count:>4}",
    "{count} {count!r}",
], ids=["empty-braces", "positional", "capital", "spaced", "doubled", "lone-braces", "hyphen", "digit",
        "format-spec", "conversion"])
def test_braces_that_are_not_a_placeholder_are_ordinary_text(template):
    """Not a str.format template: nothing in braces can fail, only `{name}` means anything."""
    assert check_line(template, {"count"}) is None


def test_a_placeholder_the_step_does_not_fill_is_refused_by_name():
    template = "  {count} items — see ref:{kye}"
    with pytest.raises(LineTemplateError) as refusal:
        check_line(template, {"count", "key"})
    message = str(refusal.value)
    assert message == (f"line {template!r} names the placeholder {{kye}}, which this step does not fill. "
                       "It fills: {count}, {key}")


def test_the_first_unknown_placeholder_is_the_one_named():
    """The message quotes the whole template, so the later name is in it — but not as the one named."""
    with pytest.raises(LineTemplateError) as refusal:
        check_line("{count} {zeta} {alpha}", {"count"})
    assert "names the placeholder {zeta}," in str(refusal.value)
    assert "names the placeholder {alpha}" not in str(refusal.value)


def test_key_is_refused_for_a_step_that_fills_only_the_count():
    with pytest.raises(LineTemplateError) as refusal:
        check_line("{count} keys under {key}", {"count"})
    assert "names the placeholder {key}, which this step does not fill. It fills: {count}" in str(refusal.value)


def test_a_template_without_the_count_is_refused():
    template = "  items pending — see ref:{key}"
    with pytest.raises(LineTemplateError) as refusal:
        check_line(template, {"count", "key"})
    assert str(refusal.value) == (f"line {template!r} never uses {{count}} — the number this step counts "
                                  "would not be printed")


@pytest.mark.parametrize("template", ["", "nothing to fill", "{Count}", "{ count }", "{{count}"],
                         ids=["empty", "no-braces", "capital", "spaced", "doubled-open"])
def test_only_the_exact_count_placeholder_satisfies_the_check(template):
    if template == "{{count}":
        assert check_line(template, {"count"}) is None  # `{count}` is in it: the first brace is text
        return
    with pytest.raises(LineTemplateError) as refusal:
        check_line(template, {"count"})
    assert "never uses {count}" in str(refusal.value)


def test_an_unknown_placeholder_is_refused_before_the_missing_count():
    """One refusal at a time, the same one every time: the unknown name first."""
    with pytest.raises(LineTemplateError) as refusal:
        check_line("see {where}", {"count"})
    assert "names the placeholder {where}" in str(refusal.value)
    assert "never uses" not in str(refusal.value)


def test_a_doubled_brace_does_not_hide_a_placeholder():
    """`{{name}}` is a brace, then the placeholder `{name}`, then a brace — there is no escaping."""
    with pytest.raises(LineTemplateError) as refusal:
        check_line("{count} {{literal}}", {"count"})
    assert "names the placeholder {literal}," in str(refusal.value)


def test_the_refusal_is_a_value_error():
    """config.py catches the class it knows; a ValueError base keeps a stray caller honest."""
    assert issubclass(LineTemplateError, ValueError)


# ── fill_line ────────────────────────────────────────────────────────────────


def test_the_count_and_the_key_are_filled():
    line = fill_line("  {count} items pending — see ref:{key}", {"count": 76, "key": "deferred-infra"})
    assert line == "  76 items pending — see ref:deferred-infra"


def test_every_occurrence_is_filled():
    assert fill_line("{count} of {count}", {"count": 3}) == "3 of 3"


def test_zero_is_a_count():
    assert fill_line("{count} items pending", {"count": 0}) == "0 items pending"


def test_a_placeholder_with_no_value_stays_as_written():
    assert fill_line("{count} under {key}", {"count": 2}) == "2 under {key}"


@pytest.mark.parametrize("template, filled", [
    ("{count} {}", "5 {}"),
    ("{count} {0}", "5 {0}"),
    ("{{count}}", "{5}"),
    ("{count} } and {", "5 } and {"),
    ("{count} {count:>4}", "5 {count:>4}"),
    ("{Count} {count}", "{Count} 5"),
], ids=["empty-braces", "positional", "doubled", "lone-braces", "format-spec", "capital"])
def test_no_other_brace_means_anything(template, filled):
    assert fill_line(template, {"count": 5}) == filled


@pytest.mark.parametrize("values", [
    {"key": "{count}", "count": 3},
    {"count": 3, "key": "{count}"},
], ids=["key-first", "count-first"])
def test_a_filled_in_value_is_not_filled_again(values):
    """A ref key cannot hold a brace today; the rule must not depend on that, or on dict order."""
    assert fill_line("{key} / {count}", values) == "{count} / 3"


def test_a_line_with_no_placeholder_is_returned_as_it_is():
    assert fill_line("nothing to fill", {"count": 9}) == "nothing to fill"
