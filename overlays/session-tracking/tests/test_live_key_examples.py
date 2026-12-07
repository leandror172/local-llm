"""The package's own examples use no live arc key (session-arcs step 1.8; AB-D22 (5)).

`P3` is the key the live oficina arc adopts at step 5.3. Step 1.8's key check refuses a key that
already occurs as a `KEY-N` prefix in tracked text (ARC-D13 (2)), and an example in a test is
indistinguishable from a real id — so the fixtures and the source's message examples use `ZZ`, a key
no arc will take. This pins it: the package's tracked text holds no `P3-<digit>` under the locator's
boundary rule (`locator.key_prefix_pattern`, the ONE rule the key check uses too).

The live key is built from two pieces, never written whole, so this file does not hold what it
forbids. The `ZZ` control runs the same scan and must find the renamed fixtures: a scan of the
wrong folder would find nothing for either key and stay green.

Outside a git work tree (the mutation tool's scratch copy) the scan is skipped; the boundary tests
still run.
"""

import subprocess
from pathlib import Path

import pytest

from sessiontracking.register.locator import key_prefix_pattern

OVERLAY = Path(__file__).resolve().parent.parent
LIVE_KEY = "P" + "3"
EXAMPLE_KEY = "ZZ"


def _in_a_work_tree() -> bool:
    try:
        probe = subprocess.run(["git", "rev-parse", "--is-inside-work-tree"], cwd=OVERLAY,
                               capture_output=True, encoding="utf-8")
    except FileNotFoundError:
        return False
    return probe.returncode == 0 and probe.stdout.strip() == "true"


def _tracked_occurrences(key: str) -> list:
    """`path:line` of every tracked text line under the overlay holding a `key-<digit>` prefix."""
    grep = subprocess.run(
        ["git", "grep", "-z", "-n", "--no-column", "-I", "--no-color", "-E", "-e", f"{key}-[0-9]", "--", "."],
        cwd=OVERLAY, capture_output=True, encoding="utf-8")
    if grep.returncode == 1:  # no line matched
        return []
    grep.check_returncode()
    pattern = key_prefix_pattern(key)
    found = []
    for line in filter(None, grep.stdout.split("\n")):  # not splitlines(): a CR or FF inside a line
        path, number, text = line.split("\0", 2)
        if pattern.search(text):
            found.append(f"{path}:{number}")
    return found


needs_git = pytest.mark.skipif(not _in_a_work_tree(), reason="not inside a git work tree")


@needs_git
def test_the_package_tracked_text_holds_no_id_of_the_live_key():
    assert _tracked_occurrences(LIVE_KEY) == []


@needs_git
def test_the_same_scan_finds_the_example_key():
    """The control: the renamed fixtures hold `ZZ-<digit>`, so a scan that sees nothing is broken."""
    assert len(_tracked_occurrences(EXAMPLE_KEY)) > 10


@pytest.mark.parametrize("text", ["GPT-5", "a GPT-5 b", "(GPT-5.1)", "GPT-4o", "-GPT-5", "x GPT-50"],
                         ids=["alone", "in-prose", "in-parens", "letter-after", "hyphen-before", "two-digits"])
def test_a_key_then_a_hyphen_and_a_digit_is_an_id_prefix(text):
    assert key_prefix_pattern("GPT").search(text)


@pytest.mark.parametrize("text", ["XGPT-5", "7GPT-5", "v.GPT-5", "GPT-x", "GPT5", "gpt-5", "GPT -5"],
                         ids=["letter-before", "digit-before", "dot-before", "no-digit", "no-hyphen",
                              "lowercase", "space"])
def test_a_key_continued_on_its_left_or_not_followed_by_a_number_is_not(text):
    assert not key_prefix_pattern("GPT").search(text)
