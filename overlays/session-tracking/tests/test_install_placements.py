"""`st-tracking install`'s pure answers (step 4.1; contract 3.1, 3.2, 3.6, 3.7): what goes where, the rules block,
the imports, the backups — no git, no command run.

**Written in the executable-spec style (`docs/patterns/test-authoring-executable-spec.md`), triaged per test:**

- what goes where — a state → verdict family: the choices (profile, harnesses, level, `CODEX_HOME`, a new
  `.tracking/`) are builder nouns, ONE verdict (`paths_placed`), parametrized over the cases;
- two placements that are one file — a state → verdict family over two identities: an injected one that calls two
  paths one file, and the disk's own (a symbolic link);
- the rules block added or replaced — a state → verdict family: a file's text → the text after, LF and CRLF;
- a broken block refused — a state → verdict family: the text → the refusal's own words;
- the imports — a state → verdict family: a text → the files it imports (ONE reading of Markdown's code, H6);
- what a harness reads (H1) — a state → verdict family: a world of texts and the entry files → each file read, who
  imports it, its block's version, whether it has a problem (`what_is_read`);
- where the rules go (H2, H3, H5, H8) — a state → verdict family: a world of texts and the harnesses → each rules
  placement, and how many sentences are said (`rules_placed`);
- a backup never overwrites an earlier one — a structural one-off;
- the harness table spelled in one module, the statuses documented — structural one-offs, read off the source.

Self-contained on purpose: the mutation tool copies one test file plus conftest.py.
"""

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import sessiontracking
from sessiontracking.install import command
from sessiontracking.install.placements import Folders, placements
from sessiontracking.install.harnesses import BY_NAME
from sessiontracking.install.reads import UnreadableFile, files_read, rules_plan
from sessiontracking.install.rules import RulesRefusal, imports_of, the_block, with_block
from sessiontracking.install.placements import RULES, Placement
from sessiontracking.install.steps import CREATE, MISSING, Step, next_backup, write_step

SRC = Path(sessiontracking.__file__).resolve().parent

# ---- the vocabulary: what goes where ----------------------------------------------------------------------------

HOME, CODEX, PROJ = Path("/h"), Path("/c"), Path("/p")
BOTH, CLAUDE_ONLY, CODEX_ONLY = ("claude-code", "codex"), ("claude-code",), ("codex",)
SKILLS_UNDER = {"claude-code": ".claude/skills", "codex": ".agents/skills"}
TRACKING = ["/p/.tracking/.gitignore", "/p/.tracking/resume.yaml", "/p/.tracking/context.md", "/p/.tracking/tasks.md",
            "/p/.tracking/handoff/registry.yaml"]


def skills_of(base: str, *harnesses: str) -> list:
    """The skill files below ``base`` for each harness, in the order the placements name them."""
    return [f"{base}/{SKILLS_UNDER[h]}/{name}/SKILL.md" for h in harnesses for name in ("session-handoff",
                                                                                         "session-resume")]


def folders(*, codex_home: bool = False, new_tracking: bool = False, claude_config: bool = False,
            project: bool = True) -> Folders:
    configured = {**({"codex": CODEX} if codex_home else {}), **({"claude-code": Path("/cc")} if claude_config else {})}
    return Folders(HOME, configured, PROJ if project else None, PROJ / ".tracking" if new_tracking else None)


def by_spelling(path: Path) -> str:
    """An identity that tells paths apart by their spelling alone — the disk is never asked."""
    return path.as_posix()


def paths_placed(profile: str, harnesses: tuple, level: str, where: Folders, identity=by_spelling) -> list:
    """The family's one verdict: the paths the placements name, in their order — the rules where an empty world
    puts them."""
    chosen = [BY_NAME[name] for name in harnesses]
    rules = rules_plan(chosen, profile, where, RULES, reader_of({}), identity=identity).placements
    return [p.path.as_posix() for p in placements(profile, chosen, level, where, rules, identity=identity)]


CASES = [
    pytest.param("in-repo", BOTH, "user", folders(), ["/p/CLAUDE.md", "/p/AGENTS.md", *skills_of("/h", *BOTH)],
                 id="in-repo-user-both"),
    pytest.param("in-repo", BOTH, "project", folders(), ["/p/CLAUDE.md", "/p/AGENTS.md", *skills_of("/p", *BOTH)],
                 id="in-repo-project-both"),
    pytest.param("in-repo", CODEX_ONLY, "user", folders(new_tracking=True),
                 ["/p/AGENTS.md", *skills_of("/h", "codex"), *TRACKING], id="in-repo-new-tracking-register-last"),
    pytest.param("zero-footprint", BOTH, "user", folders(),
                 ["/h/.claude/CLAUDE.md", "/h/.codex/AGENTS.md", *skills_of("/h", *BOTH)], id="zero-codex-home-unset"),
    pytest.param("zero-footprint", BOTH, "user", folders(codex_home=True),
                 ["/h/.claude/CLAUDE.md", "/c/AGENTS.md", *skills_of("/h", *BOTH)], id="zero-codex-home-set"),
    pytest.param("zero-footprint", CLAUDE_ONLY, "user", folders(new_tracking=True),
                 ["/h/.claude/CLAUDE.md", *skills_of("/h", "claude-code")], id="zero-never-a-tracking-file"),
    pytest.param("zero-footprint", BOTH, "user", folders(claude_config=True),
                 ["/cc/CLAUDE.md", "/h/.codex/AGENTS.md", "/cc/skills/session-handoff/SKILL.md",
                  "/cc/skills/session-resume/SKILL.md", *skills_of("/h", "codex")], id="claude-config-dir-set"),
]

# ---- the vocabulary: the rules block ----------------------------------------------------------------------------

RULES = "## Session rules\n\nRun `st-resume`.\n"
BLOCK = the_block(RULES)
OLD = "<!-- overlay:session-tracking v11 -->\nold rules\n<!-- /overlay:session-tracking -->"
A_FILE = Path("/p/CLAUDE.md")


def crlf(text: str) -> str:
    return text.replace("\n", "\r\n")


EDITS = [
    pytest.param("", BLOCK + "\n", id="empty"),
    pytest.param("mine", "mine\n\n" + BLOCK + "\n", id="no-last-newline"),
    pytest.param("mine\n", "mine\n\n" + BLOCK + "\n", id="one-newline"),
    pytest.param("mine\n\n", "mine\n\n" + BLOCK + "\n", id="a-blank-line-already"),
    pytest.param(f"top\n{OLD}\nbottom\n", f"top\n{BLOCK}\nbottom\n", id="v11-replaced-where-it-stands"),
    pytest.param(crlf("mine\n"), crlf("mine\n\n" + BLOCK + "\n"), id="crlf-added"),
    pytest.param(crlf(f"top\n{OLD}\nbottom\n"), crlf(f"top\n{BLOCK}\nbottom\n"), id="crlf-replaced"),
    pytest.param("mine\n```\nx\n```", "mine\n```\nx\n```\n\n" + BLOCK + "\n",
                 id="K31-a-fence-closed-on-the-last-line-with-no-newline-is-closed"),
]
BROKEN = [
    pytest.param("x `<!-- /overlay:session-tracking -->` y\n", "holds a session-tracking marker inside code (line 1)",
                 id="a-marker-in-a-code-span"),
    pytest.param(f"mine\n```\n{OLD}\n```\n", "holds a session-tracking marker inside code (line 3)",
                 id="a-block-in-a-fence-is-an-example"),
    pytest.param("mine\n~~~\nan example never closed\n", "ends inside a fenced code block that is never closed",
                 id="no-block-added-after-an-open-fence"),
    pytest.param(f"x\n{OLD.splitlines()[0]}\ny\n", "and no closing marker after it", id="opening-alone"),
    pytest.param(f"x\n{OLD.splitlines()[-1]}\n", "and no opening marker before it", id="closing-alone"),
    pytest.param(f"{OLD}\n{OLD}\n", "holds two session-tracking rules blocks", id="two-blocks"),
    pytest.param(f"{OLD.splitlines()[-1]}\n{OLD.splitlines()[0]}\n", "and no closing marker after it",
                 id="closing-before-opening"),
]

# ---- the vocabulary: imports ------------------------------------------------------------------------------------

IMPORTS = [
    pytest.param("@AGENTS.md\n", ["/p/AGENTS.md"], id="one"),
    pytest.param("See @docs/a.md and @~/x.md\n", ["/p/docs/a.md", "/h/x.md"], id="relative-and-home"),
    pytest.param("mail me@example.com\n", [], id="an-address"),
    pytest.param("```\n@AGENTS.md\n```\n", [], id="in-a-fence"),
    pytest.param("~~~\n@AGENTS.md\n~~~\n@b.md\n", ["/p/b.md"], id="after-a-tilde-fence"),
    pytest.param("use `see @AGENTS.md` here, and @b.md\n", ["/p/b.md"], id="in-a-code-span"),
    pytest.param("@a.md\n@a.md\n", ["/p/a.md"], id="once"),
    pytest.param("@/abs/b.md\r\n", ["/abs/b.md"], id="absolute-crlf"),
    pytest.param("We keep `` @AGENTS.md `` for Codex, and @b.md\n", ["/p/b.md"], id="in-a-double-backtick-span"),
    pytest.param("- see @Design\\ Docs/rules.md\n", ["/p/Design Docs/rules.md"], id="an-escaped-space"),
    pytest.param("````\n```python\n````\n@AGENTS.md\n", ["/p/AGENTS.md"], id="a-fence-closed-by-its-own-length"),
    pytest.param("```\n~~~\n@a.md\n```\n@b.md\n", ["/p/b.md"], id="a-fence-closed-by-its-own-character"),
    pytest.param("``` a`b\n@a.md\n", ["/p/a.md"], id="a-backtick-info-string-opens-no-fence"),
    pytest.param("    ```\n@a.md\n", ["/p/a.md"], id="K33-four-spaces-before-the-backticks-open-no-fence"),
    pytest.param("```\n```py\n@a.md\n```\n@b.md\n", ["/p/b.md"], id="K34-a-run-with-an-info-string-closes-nothing"),
    pytest.param("a `` b ` @x.md ` c\n", [], id="K35-after-a-run-nothing-closes-the-reading-goes-on"),
    pytest.param("`` @x.md ``` y\n", ["/p/x.md"], id="K36-only-a-run-of-the-same-length-closes-a-span"),
    pytest.param("~~~ a`b\n@a.md\n~~~\n@b.md\n", ["/p/b.md"], id="L05-a-tilde-fence-may-hold-a-backtick"),
]


# ---- the vocabulary: what a harness reads, and where its rules go ---------------------------------------------------

V11, V12, V13 = OLD, f"<!-- overlay:session-tracking v12 -->\nnew rules\n<!-- /overlay:session-tracking -->", \
    "<!-- overlay:session-tracking v13 -->\nlater rules\n<!-- /overlay:session-tracking -->"
#: A file that is there and cannot be read.
UNREADABLE = object()
CLAUDE_MD, DOT_CLAUDE_MD, AGENTS_MD = "/p/CLAUDE.md", "/p/.claude/CLAUDE.md", "/p/AGENTS.md"


def normalized(path: Path) -> str:
    """An identity that tells paths apart by their spelling, `..` folded — the disk is never asked."""
    return os.path.normpath(path.as_posix())


def reader_of(world: dict):
    """A reader of ``world`` — path → text, bytes or `UNREADABLE` — as `reads.bytes_or_none` answers the disk."""
    def read(path: Path):
        held = world.get(normalized(path))
        if held is UNREADABLE:
            raise UnreadableFile(f"{path} cannot be read (made by the test)")
        return held.encode("utf-8") if isinstance(held, str) else held
    return read


def what_is_read(world: dict, entries: list, hops: int = 4) -> list:
    """The H1 family's one verdict: each file read — its path, who imports it, its block's version, whether it has a
    problem."""
    reads = files_read([Path(entry) for entry in entries], hops, HOME, reader_of(world), identity=normalized)
    return [(r.path.as_posix(), r.via and r.via.as_posix(), r.version, r.problem is not None) for r in reads]


def rules_placed(world: dict, harnesses: tuple, profile: str = "in-repo", where: Folders = None) -> tuple:
    """The H2 family's one verdict: each rules placement — path, harnesses, what a new file starts with, whether it
    gets the block — and how many sentences are said."""
    plan = rules_plan([BY_NAME[name] for name in harnesses], profile, where or folders(), RULES, reader_of(world),
                      identity=normalized)
    return [(p.path.as_posix(), p.harnesses, p.start, p.gets_block) for p in plan.placements], len(plan.warnings)


READS = [
    pytest.param({}, [CLAUDE_MD], [], id="nothing-there"),
    pytest.param({CLAUDE_MD: f"mine\n\n{V12}\n"}, [CLAUDE_MD], [(CLAUDE_MD, None, 12, False)], id="a-block"),
    pytest.param({CLAUDE_MD: "@AGENTS.md\n", AGENTS_MD: V11}, [CLAUDE_MD],
                 [(CLAUDE_MD, None, None, False), (AGENTS_MD, CLAUDE_MD, 11, False)], id="an-import-holding-v11"),
    pytest.param({CLAUDE_MD: "@a.md\n", "/p/a.md": "@b.md\n", "/p/b.md": "@c.md\n", "/p/c.md": "@d.md\n",
                  "/p/d.md": "@e.md\n", "/p/e.md": V12}, [CLAUDE_MD],
                 [(CLAUDE_MD, None, None, False), ("/p/a.md", CLAUDE_MD, None, False), ("/p/b.md", "/p/a.md", None, False),
                  ("/p/c.md", "/p/b.md", None, False), ("/p/d.md", "/p/c.md", None, False)], id="four-hops-and-no-fifth"),
    pytest.param({CLAUDE_MD: "@a.md\n@b.md\n", "/p/a.md": "@CLAUDE.md\n@c.md\n", "/p/b.md": "x\n", "/p/c.md": "y\n"},
                 [CLAUDE_MD], [(CLAUDE_MD, None, None, False), ("/p/a.md", CLAUDE_MD, None, False),
                               ("/p/c.md", "/p/a.md", None, False), ("/p/b.md", CLAUDE_MD, None, False)],
                 id="depth-first-each-once"),
    pytest.param({DOT_CLAUDE_MD: "@../AGENTS.md\n", AGENTS_MD: V11}, [CLAUDE_MD, DOT_CLAUDE_MD],
                 [(DOT_CLAUDE_MD, None, None, False), ("/p/.claude/../AGENTS.md", DOT_CLAUDE_MD, 11, False)],
                 id="the-second-rules-file"),
    pytest.param({CLAUDE_MD: "- see @Design\\ Docs/rules.md\n", "/p/Design Docs/rules.md": V11}, [CLAUDE_MD],
                 [(CLAUDE_MD, None, None, False), ("/p/Design Docs/rules.md", CLAUDE_MD, 11, False)],
                 id="an-escaped-space"),
    pytest.param({CLAUDE_MD: "We keep `` @AGENTS.md `` for Codex.\n", AGENTS_MD: V12}, [CLAUDE_MD],
                 [(CLAUDE_MD, None, None, False)], id="a-double-backtick-span-imports-nothing"),
    pytest.param({CLAUDE_MD: "@notes.txt\n", "/p/notes.txt": b"caf\xe9\n"}, [CLAUDE_MD],
                 [(CLAUDE_MD, None, None, False), ("/p/notes.txt", CLAUDE_MD, None, True)], id="an-import-not-utf8"),
    pytest.param({CLAUDE_MD: "@notes.md\n", "/p/notes.md": "<!-- overlay:session-tracking v11 -->\nno end\n"},
                 [CLAUDE_MD], [(CLAUDE_MD, None, None, False), ("/p/notes.md", CLAUDE_MD, None, True)],
                 id="an-import-with-a-broken-block"),
    pytest.param({CLAUDE_MD: "@notes.md\n", "/p/notes.md": "<!-- overlay:session-tracking v11 -->\n@more.md\n",
                  "/p/more.md": V11}, [CLAUDE_MD], [(CLAUDE_MD, None, None, False), ("/p/notes.md", CLAUDE_MD, None, True),
                                                    ("/p/more.md", "/p/notes.md", 11, False)],
                 id="K04-a-broken-block-keeps-its-text-and-its-imports-are-read"),
    pytest.param({CLAUDE_MD: "@notes.md\n", "/p/notes.md": UNREADABLE}, [CLAUDE_MD],
                 [(CLAUDE_MD, None, None, False), ("/p/notes.md", CLAUDE_MD, None, True)],
                 id="an-import-that-cannot-be-read"),
]

#: In-repo worlds → (each rules placement: path, harnesses, start, gets the block), and how many sentences.
NEW_WITH_IMPORT = "@AGENTS.md\n"
PLANS = [
    pytest.param({}, BOTH, [(CLAUDE_MD, CLAUDE_ONLY, NEW_WITH_IMPORT, False), (AGENTS_MD, BOTH, "", True)], 0,
                 id="an-empty-repository-both"),
    pytest.param({}, CLAUDE_ONLY, [(CLAUDE_MD, CLAUDE_ONLY, "", True)], 0, id="an-empty-repository-claude-code"),
    pytest.param({AGENTS_MD: "theirs\n"}, CLAUDE_ONLY, [(CLAUDE_MD, CLAUDE_ONLY, NEW_WITH_IMPORT, True)], 0,
                 id="claude-code-beside-agents-md-keeps-it-read"),
    pytest.param({AGENTS_MD: "theirs\n"}, BOTH, [(CLAUDE_MD, CLAUDE_ONLY, NEW_WITH_IMPORT, False),
                                                 (AGENTS_MD, BOTH, "", True)], 0, id="both-beside-agents-md"),
    pytest.param({AGENTS_MD: V11}, CLAUDE_ONLY, [(CLAUDE_MD, CLAUDE_ONLY, NEW_WITH_IMPORT, False),
                                                (AGENTS_MD, CLAUDE_ONLY, "", True)], 0,
                 id="claude-code-beside-an-agents-md-holding-v11"),
    pytest.param({AGENTS_MD: "theirs\n@inc/a.md\n", "/p/inc/a.md": V11}, CLAUDE_ONLY,
                 [(CLAUDE_MD, CLAUDE_ONLY, NEW_WITH_IMPORT, False), ("/p/inc/a.md", CLAUDE_ONLY, "", True)], 0,
                 id="the-new-claude-md-follows-what-agents-md-imports-at-once"),
    pytest.param({AGENTS_MD: "@inc/a.md\n", "/p/inc/a.md": "@b.md\n", "/p/inc/b.md": V11}, CLAUDE_ONLY,
                 [(CLAUDE_MD, CLAUDE_ONLY, NEW_WITH_IMPORT, False), ("/p/inc/b.md", CLAUDE_ONLY, "", True)], 0,
                 id="two-hops-below-agents-md"),
    pytest.param({AGENTS_MD: "@a.md\n", "/p/a.md": "@b.md\n", "/p/b.md": "@c.md\n", "/p/c.md": "@d.md\n", "/p/d.md": V11},
                 CLAUDE_ONLY, [(CLAUDE_MD, CLAUDE_ONLY, NEW_WITH_IMPORT, True)], 0,
                 id="a-fifth-hop-from-the-new-claude-md-is-not-read"),
    pytest.param({AGENTS_MD: "theirs\n", "/p/CLAUDE.local.md": "mine\n"}, CLAUDE_ONLY,
                 [(CLAUDE_MD, CLAUDE_ONLY, "", True)], 0, id="claude-local-md-already-silences-agents-md"),
    pytest.param({CLAUDE_MD: "@AGENTS.md\n", AGENTS_MD: V11}, CLAUDE_ONLY, [(AGENTS_MD, CLAUDE_ONLY, "", True)], 0,
                 id="an-import-holding-v11-gets-todays"),
    pytest.param({CLAUDE_MD: "mine\n@docs/rules.md\n", "/p/docs/rules.md": V11}, CLAUDE_ONLY,
                 [("/p/docs/rules.md", CLAUDE_ONLY, "", True)], 0, id="an-imported-docs-file-holding-v11"),
    pytest.param({CLAUDE_MD: "a\n@b.md\n", "/p/b.md": "@AGENTS.md\n"}, BOTH, [(AGENTS_MD, BOTH, "", True)], 0,
                 id="two-hops-to-agents-md"),
    pytest.param({DOT_CLAUDE_MD: "mine\n"}, CLAUDE_ONLY, [(DOT_CLAUDE_MD, CLAUDE_ONLY, "", True)], 0,
                 id="dot-claude-alone-gets-the-block"),
    pytest.param({DOT_CLAUDE_MD: "@../AGENTS.md\n"}, BOTH, [(AGENTS_MD, BOTH, "", True)], 0,
                 id="dot-claude-importing-agents-md"),
    pytest.param({DOT_CLAUDE_MD: f"mine\n{V11}\n"}, CLAUDE_ONLY, [(DOT_CLAUDE_MD, CLAUDE_ONLY, "", True)], 0,
                 id="dot-claude-holding-v11"),
    pytest.param({CLAUDE_MD: f"@AGENTS.md\n\n{V11}\n"}, BOTH, [(CLAUDE_MD, CLAUDE_ONLY, "", True),
                                                             (AGENTS_MD, BOTH, "", True)], 1,
                 id="claude-md-and-its-import-both-get-todays-and-it-is-said"),
    pytest.param({CLAUDE_MD: f"mine\n@AGENTS.md\n\n{V12}\n"}, CODEX_ONLY, [(AGENTS_MD, CODEX_ONLY, "", True)], 1,
                 id="the-codex-run-that-makes-claude-code-read-twice-says-so"),
    pytest.param({CLAUDE_MD: "mine\n@../shared/rules.md\n", "/shared/rules.md": V11}, CLAUDE_ONLY,
                 [(CLAUDE_MD, CLAUDE_ONLY, "", True)], 2, id="an-import-outside-the-repository-counts-for-nothing"),
    pytest.param({CLAUDE_MD: f"@AGENTS.md\n\n{V11}\n"}, CODEX_ONLY, [(AGENTS_MD, CODEX_ONLY, "", True)], 1,
                 id="a-codex-run-gives-claude-md-nothing"),
    pytest.param({CLAUDE_MD: "mine\n\n@notes.txt\n", "/p/notes.txt": b"caf\xe9\n"}, CLAUDE_ONLY,
                 [(CLAUDE_MD, CLAUDE_ONLY, "", True)], 0, id="an-imported-file-not-utf8-stops-nothing"),
    pytest.param({CLAUDE_MD: "mine\n@notes.md\n", "/p/notes.md": "x `<!-- /overlay:session-tracking -->` y\n"},
                 CLAUDE_ONLY, [(CLAUDE_MD, CLAUDE_ONLY, "", True)], 0, id="an-imported-marker-in-code-stops-nothing"),
]
#: At home → the same verdict.
HOME_PLANS = [
    pytest.param({"/h/.claude/CLAUDE.md": "@~/.codex/AGENTS.md\n"}, BOTH, folders(project=False),
                 [("/h/.codex/AGENTS.md", BOTH, "", True)], 0, id="home-claude-md-importing-codex"),
    pytest.param({}, CLAUDE_ONLY, folders(claude_config=True, project=False), [("/cc/CLAUDE.md", CLAUDE_ONLY, "", True)],
                 0, id="claude-config-dir"),
    pytest.param({"/h/.claude/CLAUDE.md": "@/p/AGENTS.md\n", AGENTS_MD: V11}, CLAUDE_ONLY, folders(),
                 [("/h/.claude/CLAUDE.md", CLAUDE_ONLY, "", True)], 2,
                 id="a-home-import-into-the-repository-counts-for-nothing"),
    pytest.param({"/h/.claude/CLAUDE.md": "@~/p/AGENTS.md\n", "/h/p/AGENTS.md": V11}, CLAUDE_ONLY,
                 Folders(HOME, {}, Path("/h/p")), [("/h/.claude/CLAUDE.md", CLAUDE_ONLY, "", True)], 2,
                 id="a-repository-inside-the-home-folder-is-no-ground"),
]

#: How the harness table spells its paths — each only in `install/harnesses.py`, in either kind of quotes.
HARNESS_SPELLINGS = tuple(f"{quote}{name}{quote}" for name in (".claude/skills", ".agents/skills", "CODEX_HOME",
                                                               "AGENTS.md", "CLAUDE.md", ".codex", ".claude/CLAUDE.md",
                                                               "CLAUDE.local.md", "AGENTS.override.md",
                                                               "CLAUDE_CONFIG_DIR") for quote in "\"'")
#: What `st-tracking install --help` says (N11): two lines of what goes where, and the `--harness` default.
INSTALL_HELP = ("Places the session rules block in each harness's rules file (in the repository; at home for zero-footprint)"
                "\nand the two skills (at home; in the repository with --level project); in a repository with no register, "
                "a new .tracking/.")
#: D-3 (check 4.1-5): told truly — the one on PATH is taken; of several, the user is asked, or with no terminal refused.
HARNESS_DEFAULT = ("default: those the rules files record, else the one on PATH; several there: asked, or refused with "
                   "no terminal")
#: The statuses an answer that is no refusal carries — the module's own names.
ANSWERED_WITHOUT_A_REFUSAL = {(0, command.INSTALLED), (0, command.DRY_RUN), (0, command.CHECKED), (1, command.DIFFERS)}


# ==== what goes where (a state → verdict family) ===================================================================

@pytest.mark.parametrize("profile, harnesses, level, where, expected", CASES)
def test_each_choice_places_exactly_these_paths(profile, harnesses, level, where, expected):
    """Profile × harnesses × level × `CODEX_HOME` × a new `.tracking/` → the exact paths, in order."""
    assert paths_placed(profile, harnesses, level, where) == expected


# ==== two placements that are one file (a state → verdict family over two identities) ============================

def test_two_paths_an_identity_calls_one_file_are_one_placement_serving_both():
    """An injected identity: `CLAUDE.md` and `AGENTS.md` are one file — one placement, both harnesses."""
    one_file = lambda path: "one" if path.as_posix() in ("/p/CLAUDE.md", "/p/AGENTS.md") else by_spelling(path)

    rules = [Placement("rules", "rules/session-rules.md", Path(path), (name,))
             for path, name in (("/p/CLAUDE.md", "claude-code"), ("/p/AGENTS.md", "codex"))]
    placed = placements("in-repo", [BY_NAME[name] for name in BOTH], "user", folders(), rules, identity=one_file)

    assert [(p.path.as_posix(), p.harnesses) for p in placed][:2] == [
        ("/p/CLAUDE.md", BOTH), (skills_of("/h", *BOTH)[0], CLAUDE_ONLY)]
    assert len(placed) == 1 + len(skills_of("/h", *BOTH))


def test_a_claude_md_that_links_to_agents_md_is_one_placement(tmp_path):
    """The disk's identity: a symbolic link `CLAUDE.md` → `AGENTS.md`."""
    (tmp_path / "AGENTS.md").write_bytes(b"x\n")
    (tmp_path / "CLAUDE.md").symlink_to("AGENTS.md")
    where = Folders(home=tmp_path / "home", configured={}, project=tmp_path)
    chosen = [BY_NAME[name] for name in BOTH]

    placed = placements("in-repo", chosen, "user", where, rules_plan(chosen, "in-repo", where, RULES).placements)

    assert [(p.path, p.harnesses) for p in placed if p.kind == "rules"] == [(tmp_path / "CLAUDE.md", BOTH)]


# ==== the rules block (state → verdict families) ===================================================================

@pytest.mark.parametrize("before, after", EDITS)
def test_the_block_is_added_or_replaced_and_everything_else_keeps_its_bytes(before, after):
    """A file's text → its text with the block."""
    assert with_block(before, BLOCK, A_FILE) == after


@pytest.mark.parametrize("text, words", BROKEN)
def test_a_broken_block_is_refused_in_its_own_words_naming_the_file(text, words):
    """Nothing guesses where a broken block ends."""
    with pytest.raises(RulesRefusal) as refused:
        with_block(text, BLOCK, A_FILE)
    assert words in str(refused.value) and str(A_FILE) in str(refused.value)


@pytest.mark.parametrize("world, entries, expected", READS)
def test_what_a_harness_reads_is_each_file_once_with_what_it_holds(world, entries, expected):
    """H1: a world and the entry files → each file read, depth first, four hops deep; a problem is a fact."""
    assert what_is_read(world, entries) == expected


def test_a_harness_that_follows_no_import_reads_its_rules_file_alone():
    """H4: Codex — what `AGENTS.md` imports is not read, and records nothing."""
    assert what_is_read({AGENTS_MD: "@CLAUDE.md\n", CLAUDE_MD: V12}, [AGENTS_MD], hops=BY_NAME["codex"].import_hops) \
        == [(AGENTS_MD, None, None, False)]


@pytest.mark.parametrize("world, harnesses, expected, said", PLANS)
def test_the_rules_go_into_every_file_a_harness_reads_that_holds_them_else_into_one(world, harnesses, expected, said):
    """H2, H3, H5: a repository's world and the harnesses → the rules placements, and how much is said."""
    assert rules_placed(world, harnesses) == (expected, said)


@pytest.mark.parametrize("world, harnesses, where, expected, said", HOME_PLANS)
def test_zero_footprint_rules_go_into_the_home_files_and_never_into_the_repository(world, harnesses, where, expected,
                                                                                    said):
    """The ground at home: the configured folder counts (H8); an import into the repository is said, not written."""
    assert rules_placed(world, harnesses, "zero-footprint", where) == (expected, said)


def test_the_read_twice_sentence_names_each_file_and_the_version_it_holds():
    """A Codex run that makes Claude Code read two blocks says so truly: each file and its version, nothing given."""
    world = {CLAUDE_MD: f"@AGENTS.md\n\n{V11}\n"}
    plan = rules_plan([BY_NAME["codex"]], "in-repo", folders(), RULES, reader_of(world), identity=normalized)
    assert (len(plan.warnings), f"{CLAUDE_MD} (v11)" in plan.warnings[0], f"{AGENTS_MD} (v12)" in plan.warnings[0],
            "given today's" in plan.warnings[0]) == (1, True, True, False), plan.warnings


@pytest.mark.parametrize("world, problem", [
    pytest.param({CLAUDE_MD: b"caf\xe9\n"}, RulesRefusal, id="not-utf8"),
    pytest.param({CLAUDE_MD: UNREADABLE}, UnreadableFile, id="unreadable"),
    pytest.param({DOT_CLAUDE_MD: "a ``<!-- /overlay:session-tracking -->`` b\n"}, RulesRefusal, id="a-marker-in-code"),
])
def test_a_rules_file_of_the_harnesses_own_that_cannot_be_used_is_refused(world, problem):
    """H11 (d): the file the install would write, or whose imports it must read, refuses; an import does not."""
    with pytest.raises(problem):
        rules_placed(world, CLAUDE_ONLY)


@pytest.mark.parametrize("text, expected", IMPORTS)
def test_the_direct_imports_are_read_outside_fences_and_code_spans(text, expected):
    """A rules file's text → the files it imports."""
    assert [path.as_posix() for path in imports_of(text, PROJ, HOME)] == expected


#: The files read through (K18, K19): in-repo worlds → the chain of importers in the repository.
READ_THROUGH = [
    pytest.param({CLAUDE_MD: "@docs/all.md\n", "/p/docs/all.md": "@../AGENTS.md\n"}, [CLAUDE_MD, "/p/docs/all.md"],
                 id="every-importer-up-the-chain"),
    pytest.param({CLAUDE_MD: "@../shared/hub.md\n", "/shared/hub.md": "@/p/AGENTS.md\n"}, [CLAUDE_MD],
                 id="an-importer-outside-the-repository-is-not-one"),
]


@pytest.mark.parametrize("world, expected", READ_THROUGH)
def test_the_files_read_through_are_the_chain_of_importers_in_the_repository(world, expected):
    """K18, K19: what a clone reads the rules through — every importer up to the rules file, the repository's alone."""
    plan = rules_plan([BY_NAME[name] for name in BOTH], "in-repo", folders(), RULES, reader_of(world),
                      identity=normalized)

    assert sorted(path.as_posix() for path in plan.read_through) == sorted(expected)


# ==== structural one-offs =========================================================================================

def test_a_backup_is_the_first_free_name_and_never_an_earlier_one():
    """`.bak`, then `.bak-2`, `.bak-3`: whatever exists is skipped."""
    path = Path("/s/SKILL.md")
    cases = [
        (set(), Path("/s/SKILL.md.bak")),
        ({Path("/s/SKILL.md.bak")}, Path("/s/SKILL.md.bak-2")),
        ({Path("/s/SKILL.md.bak"), Path("/s/SKILL.md.bak-2")}, Path("/s/SKILL.md.bak-3")),
        ({Path("/s/SKILL.md.bak"), Path("/s/SKILL.md.bak-3")}, Path("/s/SKILL.md.bak-2")),
    ]
    results = [next_backup(path, lambda p: p in exists) for exists, _ in cases]
    expected = [expected for _, expected in cases]
    assert results == expected


def test_the_harness_paths_are_spelled_in_one_module():
    """Read off the source: the table's folder names occur in `install/harnesses.py` and in no other module."""
    sources = {path.relative_to(SRC).as_posix(): path.read_text(encoding="utf-8") for path in SRC.rglob("*.py")}

    spelled = {needle: sorted(name for name, text in sources.items() if needle in text) for needle in HARNESS_SPELLINGS}

    assert {needle: [name for name in names if name != "install/harnesses.py"] for needle, names in spelled.items()} \
        == {needle: [] for needle in HARNESS_SPELLINGS}


def test_the_install_documents_exactly_the_statuses_it_answers_with():
    """Read off the source: the exit table of `install/command.py` against what it answers with."""
    documented = {(int(code), status) for code, status in re.findall(r"^([012])\s+``([a-z_]+)``", command.__doc__,
                                                                     flags=re.MULTILINE)}
    answered = {(code, status) for _kinds, status, code in command._STATUSES} | ANSWERED_WITHOUT_A_REFUSAL

    assert documented == answered


def _constants_assigned(path: Path) -> set:
    """The UPPER_CASE names a module assigns at its top level, a tuple's names each."""
    found = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) \
            else []
        for target in targets:
            names = target.elts if isinstance(target, ast.Tuple) else [target]
            found.update(name.id for name in names if isinstance(name, ast.Name) and name.id.isupper())
    return found


def _names_read(path: Path) -> set:
    """What a module reads: its names in an expression, its attributes, what it imports by name."""
    found = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, ast.ImportFrom):
            found.update(alias.name for alias in node.names)
    return found


def test_every_constant_the_install_defines_is_read_somewhere():
    """N11 (V15), read off the source: an UPPER_CASE constant of `install/` that no module of the package reads is
    dead code."""
    constants = set().union(*(_constants_assigned(path) for path in (SRC / "install").glob("*.py")))
    read = set().union(*(_names_read(path) for path in SRC.rglob("*.py")))

    assert sorted(constant for constant in constants if constant not in read) == []


def test_install_help_says_what_is_placed_where_and_the_harness_default():
    """N11 (V21), a structural one-off: `st-tracking install --help` says in two lines what is placed where, and what
    `--harness` defaults to."""
    env = {**os.environ, "PYTHONPATH": str(SRC.parent), "COLUMNS": "100"}
    shown = subprocess.run([sys.executable, "-B", "-m", "sessiontracking.store.cli", "install", "--help"], env=env,
                           capture_output=True, encoding="utf-8").stdout

    assert (INSTALL_HELP in shown, " ".join(HARNESS_DEFAULT.split()) in " ".join(shown.split())) == (True, True), shown


def test_a_new_file_is_written_only_where_nothing_is_when_it_is_written(tmp_path):
    """The last look before a new file: what appeared after the plan is named and kept, never written over."""
    target = tmp_path / "CLAUDE.md"
    step = Step(Placement(RULES, "rules/session-rules.md", target), CREATE, MISSING, target, b"new\n")
    target.write_bytes(b"theirs\n")

    with pytest.raises(FileExistsError) as refused:
        write_step(step)

    assert (str(target) in str(refused.value), target.read_bytes()) == (True, b"theirs\n")
