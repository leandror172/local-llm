# Session arcs — build plan

**Created:** 2026-11-09
**Branch:** `feat/session-arcs`
**Design:** `docs/plans/session-arcs.md` — ARC-D1…ARC-D17, all decided by the user. This plan builds
that design; it re-decides nothing. Where building needs a choice the design did not make, it is
listed as an **AB-D** decision (§ "Build decisions") and waits for the user.
**Status:** BUILDING — **Phase 0 built** (steps 0.1–0.7, 2026-11-26): goldens + 50 mutation controls; rotation ported and run in-process; `st-harvest` built and installed; one tracking-root resolver; one read path and one write path, UTF-8 everywhere; the store seam proved over four layouts with real git; the rollback restores HEAD (AB-D12); the two bash scripts are thin wrappers over `st-rotate` / `st-harvest`, built in source and NOT propagated until 5.4 (AB-D13); AB-D8–AB-D13 decided.

---

## Goal & scope

Ship session-tracking **v12**: named arcs that span harness sessions, a neutral tracking root, an
optional external store, Claude Code + Codex support, and a workflow that runs on native Windows —
while the five repos on v11 keep working untouched until each opts in.

**Baseline (measured 2026-11-09):** the package is 13 modules, ~2,080 lines
(`overlays/session-tracking/src/sessiontracking/`); its tests are 214 functions in 18 files; the
installer is ~1,770 lines (`overlays/install-overlay.py` + `overlays/lib/`). One command runs every
suite: `make test` at the repo root; narrow with `make test-overlays`.

**In v1** — every decided ARC-D item, including the work setup (native Windows, OneDrive, Codex).

**Not in v1 (deferred by the design):** an unversioned external folder (ARC-D16 — design kept); a
SessionStart hook (ARC-D14 — `session-resume` instead); arc cleanup / retention and the retired-keys
list it needs (ARC-D8, ARC-D13); several machines writing one external folder (ARC-D10); the Google
Drive preset (ARC-D16); LTG anchors for `arc:` blocks (LTG task `L-34`); a `git bundle` backup of
external history (ARC-D16); turning this repo's whole `CLAUDE.md` into an `AGENTS.md` (ARC-D15).

## How every step is built

- **Tests first**, and every guard gets a **negative control** — a fixture where it *must* fire.
  This repo's standing lesson: "a check that can only pass teaches nothing" (`ref:active-decisions`).
- **Characterize before replacing**: any bash being ported gets golden-output tests against the
  current script first (`ref:patterns-refactoring-characterize-first`).
- **Duplicate before abstracting**: no shared helper until a second real caller exists
  (`ref:patterns-refactoring-duplicate-first`).
- **Load-bearing contracts stay Claude-authored** (register schema, orchestrator guards, the store
  seam, installer slots); **leaf modules go to the local coder first**, via oficina, with their tests
  written beforehand (CLAUDE.md § Local Model Usage). Each step below is marked.
- **How a local-coder step is gated** (measured in 0.2/0.3 — both deliveries needed review):
  (1) the run's `test_cmd` invokes pytest from the worktree ROOT —
  `PYTHONPATH=<sub>/src python3 -m pytest -p no:cacheprovider --rootdir=. -c <sub>/pyproject.toml <sub>/tests/…`
  — because a `cd <sub> && pytest` gate passes vacuously (T-143); (2) on delivery, diff the frozen
  header against the contract FIRST — the coder deleted the module docstring in 3 of 3 runs and the
  judge scored that scope 5/5 (T-144); (3) re-run the goldens yourself before trusting
  `tests_passed`; (4) every inline fix gets a test that fails on the delivered file; (5) record the
  per-run verdict via `run_result` — reading the run from `oficina watch` injects no template.
- **Windows-safe by construction:** `pathlib` everywhere, no `shell=True`, no bash in any path the
  workflow runs. Native Windows is only *tested* on the work machine (Phase 5).

<!-- ref:session-arcs-build-phases -->
## Phases at a glance

| Phase | Delivers | Depends on | v11 repos affected? |
|---|---|---|---|
| **0 — Foundations** | bash ported to Python; one root resolver; one write path; the store seam | — | no — behaviour preserved, `.sh` files become thin wrappers |
| **1 — Arcs, write side** | `arc.yaml`, register v2, `arc:` markers, per-arc entries and tasks, the guards, `st-arc` | 0 | no — register v1 still loads |
| **2 — Read side** | `st-resume <arc>`, generated views, `resume.yaml` v2 | 1 | no |
| **3 — External store** | own git repo with separate git data, conflict-copy check, `st-tracking init --external` | 0, 1 | no |
| **4 — Install & harnesses** | `agent_targets` live, per-harness skills and rules, presets, Windows packaging | 1, 2, 3 | only when re-installed |
| **5 — Migration & acceptance** | llm migrated, P3 adopted as the first arc, the other four checked, the work machine | all | each repo opts in |

Phases 2 and 3 can run in parallel once Phase 1 lands. Every phase ends with `make test` green and
`install-overlay.py --verify` exiting 0 in all five repos — until 5.4, reporting exactly AB-D13's three
`DIFF`s and nothing else.
<!-- /ref:session-arcs-build-phases -->

## Phase 0 — Foundations (no behaviour change for v11)

| Step | What | Design | Built by |
|---|---|---|---|
| **0.1** | **Characterize the bash.** Golden-output tests for `rotate-session-log.sh` and `handoff-harvest.sh` on fixture repos, including three merge shapes: a merge commit landing after a handoff (the `71c1fa0` shape, § "The live case"); **an arc merging master, then committing**; and **an arc moving to a new branch after its old one merged**. Tests run git through `subprocess`, never through an interactive shell — the shell hook's `rtk git log` drops merge commits, which hid one during the AB-D1 measurement. **Done 2026-11-18:** `overlays/session-tracking/tests/test_{harvest,rotate}_golden.py` — 29 goldens, exact rc/stdout/stderr and every byte under `.claude/`, parametrized over an `IMPLEMENTATIONS` map so 0.2/0.3 add the port without touching a test body. Each golden is shown able to fail by `overlays/scripts/mutate-goldens.sh` (13 mutations, each caught by exactly its expected goldens; the one that first survived, `--topo-order`, exposed a fixture whose branches never interleaved in time). Five goldens pin a **known defect** → AB-D8 | ARC-D17 | Claude |
| **0.2** | **Port rotation into the package**, called in-process by `st-handoff` — `handoff/mechanics.py:153` stops running bash. Passes 0.1's goldens unchanged **except one, by AB-D8**: an unterminated final line is archived, not lost — the flipped golden expects the corrected output and its `bash` variant becomes `xfail(strict=True)` until 0.7 retires the bash — so the bash defect stays pinned. **Done 2026-11-18:** `handoff/rotation.py` (contract Claude-authored, bodies by the local coder, oficina run `z3-ueE6b6OIMIQ3qy9LCaA`, verdict 1); `mechanics.rotate` calls it in-process and imports no `subprocess.run`; a POISONED-script test fails on the pre-0.2 mechanics. A lone-CR golden was added before the run (`bytes.splitlines` would split there). **oficina's gate passed the delivery vacuously** — 5 of 19 goldens were red; a `cd <subdir>` `test_cmd` makes every failure out-of-scope and baseline-subtracted (**T-143**). **For 0.3 and every later local-coder step, re-run the goldens on the delivered file before trusting `tests_passed`** until T-143 is fixed | ARC-D17 | **local coder** (tests exist) |
| **0.3** | **Port harvest as `st-harvest`.** Legacy boundary unchanged here (newest `chore(session-handoff): session ` commit, then last-20) **except, by AB-D8, it matches the SUBJECT only** — a body line quoting a handoff is no longer a boundary; that golden flips the same way as 0.2's. **Done 2026-11-18:** `handoff/harvest.py` + `st-harvest` (contract Claude-authored, bodies by the local coder, oficina run `dHPtw961IuhpCEDlCQOM9A`, verdict 1 — it deleted the module docstring AGAIN, two runs of two); six goldens flipped (AB-D1 ×4, AB-D8, AB-D9), bash strict-xfail. **This run's gate was real:** `test_cmd` ran pytest from the worktree root with `--rootdir=.` (the T-143 workaround) and its pass agreed with a re-run. Port-side mutations P1–P4 — P1 is H3 against the port. Byte-identical to the bash on llm's (merge-free) branch. **Lists with `--first-parent --no-merges`** (AB-D1) — **in the fallback too** (AB-D9) — the one deliberate behaviour change in Phase 0: its goldens move from 0.1's "today" output to the corrected list, so the change is visible in the diff, not silent. **The boundary search keeps walking second parents — `--first-parent` applies to the listing only:** in shape 1 (`71c1fa0`) the handoff is reachable only through the merge's second parent, so a boundary search with `--first-parent` finds nothing and silently falls back to the last 20 (mutation H3). **AB-D1 leaves hazard #3 alone:** when a newer foreign handoff arrives through a merge, it is still the boundary, and the arc's already-handed-off commits are still re-credited — arcs fix that with `last_handoff_head` (Phase 1) | ARC-D17 | **local coder** |
| **0.4** | **One root resolver**: `SESSION_TRACKING_ROOT` → `git config sessiontracking.root` → the in-repo default, which **stays `.claude`**. Replaces the ~10 hardcoded `.claude` sites (`handoff/cli.py:56`, `handoff/runlog.py:40,47,88`, `handoff/rotation.py` `main` — moved there from `handoff/mechanics.py:153` by 0.2, `handoff/orchestrator.py:242`, `resume/cli.py:36,45`, `resume/steps.py:216`). Separates `project_root` from `tracking_root` everywhere. **Done 2026-11-20:** `sessiontracking/roots.py` — `Roots(project, tracking)` owns every tracking path; `resolve_roots` reads git config with **`--local`** (a global value would point every repo at one folder — pinned by a test that shows plain `git config --get` DOES see it). Seven executable sites rewired, found by grep; **`resume/steps.py:216` was over-listed** — `ref-lookup.sh` is a ref-indexing tool, out of scope by ARC-D3, and stays a project path. Two `steps.py` hint messages still name `.claude/` paths: accurate while AB-D10 holds, rendered from the roots in Phase 2. resume.yaml's `registry:` key stays PROJECT-relative (llm's points into the overlay source). AB-D10 + AB-D11 below; guards T1–T8 in the mutation tool. `tests/conftest.py` clears `$SESSION_TRACKING_ROOT` for every test | ARC-D3, ARC-D9 | Claude |
| **0.5** | **One write path**: temp-and-rename for every write, both modes **Done 2026-11-24:** `sessiontracking/fileio.py` — `read_text` / `write_text` / `write_bytes`, temp-and-rename per ARC-D10 (`<target>.st-tmp` beside it, fsync, read back and compare, `os.replace`, cleanup on any failure, permission bits kept). Contract Claude-authored, bodies by the local coder (oficina run `YfurkCaCMcgOqn2erTKIoQ`, verdict 1 — it deleted the module docstring a THIRD time, 3/3, despite "reproduce it EXACTLY"; the bodies were right). **The step grew to three I/O channels, each found by enumeration and each in the platform encoding:** 6 file writes, 12 file reads (writes alone would have double-encoded every non-ASCII character on Windows), and — found only by running the REAL `st-resume` — 4 subprocess calls decoding with `text=True`. Line endings keep today's Linux behaviour everywhere. Guards: two AST scans (no file I/O around `fileio`; no subprocess decoding without `encoding=`), an end-to-end `st-resume` under a simulated ASCII default, mutation rows F1–F10. **Measured:** on llm's real config, `st-resume` under the ASCII default is byte-identical to UTF-8 — except llm's two bash `run:` steps, whose em-dashes a POSIX C locale cannot even pass to the OS (Windows passes command lines as UTF-16, PEP 529 — a simulation limit; bash steps on Windows are ARC-D17 item 3). **My own test was the run's one failure** (a non-ASCII `-c` script under an ASCII locale); oficina blamed the model | ARC-D10 | **local coder** |
| **0.6** | **The store seam**: `SubprocessGit` already takes its root (`handoff/gitio.py:14-20`, built once at `handoff/cli.py:235`). Prove, by test, that the orchestrator never assumes `tracking_root == project_root` — Phase 3's store is this class pointed elsewhere. **Done 2026-11-25:** the assumption was real, and wider than the row said. **The CLI now makes `--repo-root` absolute at its boundary** — the strict adapter otherwise refused every handoff run with `--repo-root .` (a v11 regression caught in review, pinned by `test_a_relative_repo_root_still_commits`). The adapter was handed REGISTER-relative paths, so it silently assumed **git's root == the register's base** — true for v1 and for the external store, false for register v2's in-branch layout (`<project>/.tracking`, git at the project); and `_commit_paths` rooted the archive with `relative_to(roots.project)`. **Now `SubprocessGit` takes ABSOLUTE paths and alone roots them at its own repository** (both sides resolved, so a symlinked path roots correctly; a relative path, or one outside the store, raises `StoreError`, which the orchestrator reports as a precondition refusal). `tests/test_store_seam.py` drives `run_handoff` with REAL git over four layouts — default, external (`--separate-git-dir`, a path with spaces), `<project>/.tracking`, external via a symlink — plus the misconfiguration (adapter at the project, files elsewhere). **Red before the fix:** external and symlink failed the commit at `relative_to`; in-project failed all three — **its dirty-tree precondition passed vacuously** (git was asked about `session-log.md` in the project, found no such file, and called it clean), the handoff **overwrote the uncommitted change**, and the rollback's own `git checkout` raised out of `run_handoff` with no report. `FakeGit` now rejects relative paths (its `is_clean` ignores its paths, so it was blind to rooting); the dirty-file tests assert the refusal's CAUSE, or a guard refusing every path would pass them. Mutation rows S1–S6 (41/41). The CLI is unchanged — `SubprocessGit(project)` — and AB-D10 still refuses a non-default root under v1. **Found — pre-existing v11 defects, measured — and fixed by AB-D12 (below):** (1) **the rollback restores from the INDEX, not HEAD** — `git checkout -- <paths>` after the handoff's own `git add` restores the staged NEW content, so a failure at `git commit` (a rejecting pre-commit hook) leaves all three tracking files modified and staged while the report says `rolled_back: True`; every rollback test fails before `add` (`boom_rotate`), so none could see it; probed: `git checkout --no-overlay HEAD -- <files> <archive>` restores the files AND removes the staged new archive file, whether or not `archive/` is in HEAD (git ≥ 2.22) — an archive file a part-way rotation leaves UNTRACKED is outside its reach; (2) the precondition never looks at `archive/`, and `git add <archive>` sweeps an uncommitted hand edit of an archived file into the handoff commit; (3) a rollback whose own `checkout` raises still escapes `run_handoff` with no report. **AB-D12 built 2026-11-26:** `SubprocessGit.restore_head` (`checkout --no-overlay HEAD --`) replaces `checkout`; the archive is named only once STAGED (an untracked-only `archive/` in the pathspec makes git abort the WHOLE restore — measured); an untracked leftover of a part-way rotation is removed, safe because the precondition now proves `archive/` clean, so every new entry is the transaction's own; a failing rollback is reported with `rolled_back: False`, and `report.md` gained a third status, `failed — NOT rolled back` (it read "rolled back" for every uncommitted run, and hid the reason). Tests over the four layouts: a pre-commit hook exiting 1, a rotation failing part-way, a hand-edited archived file; mutation rows S7–S12 (47/47; S2/S5/S6 re-stated for the larger set) | ARC-D2, ARC-D16 | Claude |
| **0.7** | **Wrappers**: the four `.sh` files shrink to thin POSIX wrappers over the `st-*` commands. **Rotation has no command entry yet** — `rotation.main` exists, so 0.7 adds one; and the port refuses a negative `--keep` where the bash does something meaningless — a deliberate divergence, reachable only through that CLI, so no golden pins it. **Done 2026-11-26:** `rotation.cli` = `st-rotate [--repo-root P] [--keep N] [--dry-run]` — a LEADING `--repo-root`, the rest to `main` VERBATIM (its `Unknown argument:` output is golden-pinned), UTF-8 output, AB-D10's refusal. The two scripts are POSIX `sh` wrappers that derive the root from their own location and exec `st-rotate` / `st-harvest` — no sibling-`src` fallback (for these two it could only fire from the source tree, where root-from-location names `overlays/`); exit 127 with the install line when no engine is on PATH; harvest still ignores its arguments; both now `100755` in git (the rest of T-138 untouched). **Characterized before deleting the bash, over 22 argv shapes (12 identical):** the port refuses every invalid `--keep` before touching anything — negative and EMPTY, which the bash ACTED on (archiving every entry, rc 0), and missing / non-numeric / a flag, where the bash crashed with `unbound variable`, some after creating `archive/`; the done-line prints the parsed integer (the bash echoed `01`). All pinned in `tests/test_wrappers.py`. The goldens' bash variant is now the WRAPPER variant, its engine a `conftest.py` fixture of launchers over the tree's own `src/`, first on PATH — **which exposed `test_harvest.py` passing on the developer's INSTALLED `st-harvest`** (whatever branch llm had checked out); the 7 strict xfails retired. **A hazard found while planning the W rows:** every script-running test, and the mutation tool's own pytest, ran with the CALLER's cwd — a wrapper rooted at `$PWD` would have rotated llm's real session log; each now runs from a scratch directory. Mutation table: H1/H2/H4/H5 and R1–R7 retired with the bash — **R1–R7 were the rotation goldens' ONLY controls**, so they return as Q1–Q7 on the port (Q6 first drifted: R6 was `tr -d "\r"`, every CR, and the lone-CR golden's CR is mid-line); port rows are judged on both variants; W1–W6 and T11 added (50/50). `SKILL.md` calls `st-harvest`. **Not propagated — AB-D13** | ARC-D17 | Claude |

**Exit:** all 214 package tests plus the new ones green; the 0.1 goldens pass against the Python
ports; `--verify` exits 0 in all five repos with no file of theirs changed — **restated by AB-D13:**
until 5.4, each repo reports exactly the three `DIFF`s 0.7's source changes produce, and nothing else.

## Phase 1 — Arcs, write side (in-branch mode)

| Step | What | Design | Built by |
|---|---|---|---|
| **1.1** | **`arc.yaml`**: `key`, `name`, `status: open\|closed`, `branch`, `created`, `last_handoff_head`, `phase`, optional `ticket`. Key format validated: uppercase letters and digits, 2–6 chars, starts with a letter | ARC-D8, ARC-D13 | **local coder** |
| **1.2** | **Register v2**: each role gains `scope: shared\|arc`; arc paths templated (`arcs/{arc}/context.md`). `SUPPORTED_REGISTER_SCHEMA` accepts 1 and 2; a v1 register loads unchanged | ARC-D6 | Claude |
| **1.3** | **`arc:` markers**: the `ref_block` locator takes its prefix as a parameter. **The verifier's marker invariant counts `arc:` markers** — negative control: a payload that drops or duplicates an arc marker is rejected | ARC-D7 | Claude |
| **1.4** | **Fetch with hash**: `st-resume --region <role> [--arc X]` prints a region's interior and a `base:` hash — what the skill uses instead of `ref-lookup.sh` | ARC-D12, ARC-D17 | Claude |
| **1.5** | **The guards**, each with a fixture that must trip it: **stale base** (every mode — two sessions in one checkout, the second refused), **bound branch** (handoff off the arc's branch refused), **detached HEAD** (refused, with the "create a branch your usual way, then `bind`" message) | ARC-D12, ARC-D14 | Claude |
| **1.6** | **Session entries**: `arcs/<name>/sessions/NNN-<slug>.md` carrying a `summary:`; handle `KEY#N` minted at write time; harvest boundary from `last_handoff_head`, falling back to the legacy grep | ARC-D5, ARC-D6 | Claude |
| **1.7** | **Tasks**: per-arc task files; ids `KEY-N`, minted with the filing session's key even when the task goes to the shared file; uniqueness checked across all task files; checkoff searches every task file. No `merge=union` | ARC-D5, ARC-D6 | Claude |
| **1.8** | **`st-arc`** (AB-D2): `start [--worktree]`, `adopt`, `bind`, `close`, `list`. `close` moves open tasks to the shared file keeping their ids and asks which rows to promote. `start`/`adopt` run the three key refusals: arc keys on local and remote refs, `KEY-N` prefixes in tracked text (one grep), reserved keys (`s`, `T`, `L`) | ARC-D8, ARC-D11, ARC-D13 | Claude (key checks: **local coder**) |

**Exit:** a scratch repo with **two arcs in two worktrees**, each handing off twice, then both merged
to master: no lost update, no duplicate id or handle, every arc marker intact; a colliding key
(`GPT`) refused at `start`; a handoff from the wrong branch and from a detached HEAD refused.

## Phase 2 — Read side

| Step | What | Design | Built by |
|---|---|---|---|
| **2.1** | **`st-resume <arc>`**: shared context + the arc's status, Next, reading guide and watch list. Arc files not in the working tree are read from the bound branch (`git show <branch>:<path>`). Warnings: the arc's previous branch has commits this one lacks; detached HEAD; conflict copies (Phase 3) | ARC-D11, ARC-D14 | Claude |
| **2.2** | **Generated views**: recent sessions across arcs from each entry's `summary:`, newest first, showing in-place corrections; the arc list with **derived** state (branch exists / ahead of master / merged / gone). With no arc named: shared context + the open-arc list | ARC-D6, ARC-D8 | Claude |
| **2.3** | **`resume.yaml` v2**: built-in step kinds replace the two bash `run:` steps (pending-task count, ref-key count); arc-aware region steps | ARC-D17 | **local coder** |
| **2.4** | **Watch list**: a hand-written region, split arc / shared | ARC-D6 | Claude |

**Exit:** for the P3 arc, resume shows all 23 reading-guide rows (6 arc + 3 developing-oficina + 14
shared — counted, not eyeballed); for any other arc, 14. The resume output size is **measured**
against today's 69,387 bytes and recorded.

## Phase 3 — External store

| Step | What | Design | Built by |
|---|---|---|---|
| **3.1** | **`st-tracking init --external <path>`**: sets `git config sessiontracking.root`; creates the folder as its own git repo with **separate git data** — default `%LOCALAPPDATA%\session-tracking\<repo>.git` on Windows, `~/.local/share/session-tracking/<repo>.git` elsewhere | ARC-D9, ARC-D16 | Claude |
| **3.2** | **Missing git data → a clear message** ("tracking history missing at …: start a fresh history, or restore it"), never git's bare `Not a git repository` | ARC-D16 | **local coder** |
| **3.3** | **Conflict-copy check**: an owned name plus a suffix, same extension → refused at handoff, warned at resume. Fixtures in OneDrive, Dropbox and Syncthing shapes; negative control: an unrelated `notes.md` is ignored and never touched | ARC-D10 | **local coder** |

**Exit:** a full handoff + resume cycle against a simulated synced folder (a path with spaces); the
folder moved → still works; the git data deleted → the clear refusal; a planted conflict copy →
handoff refused.

## Phase 4 — Install & harnesses

| Step | What | Design | Built by |
|---|---|---|---|
| **4.1** | **`agent_targets` made live**: sections name slots (`{rules_file}`, `{skills_dir}`) filled per selected harness; `--harness claude-code,codex`, defaulting to the harnesses found installed, then asking. Profiles: **in-repo** and **zero-footprint** (user level only, nothing written into the repo) | ARC-D4, ARC-D14 | Claude |
| **4.2** | **Skills**: `session-handoff` rewritten harness-neutral (`st-*` commands, no `$ARGUMENTS`, a neutral description); new **`session-resume`**. One file each, copied unchanged per harness; `--verify` compares byte for byte | ARC-D14 | Claude |
| **4.3** | **Rules**: the 11-line section rewritten for `st-*` and the resolved root, injected into each selected harness's rules file; skipped for `CLAUDE.md` when it already imports `AGENTS.md` | ARC-D15 | Claude |
| **4.4** | **OneDrive preset**: default base folder, the "Always keep on this device" instruction, a one-time install check | ARC-D16 | **local coder** |
| **4.5** | **Windows packaging**: `uv tool install` launchers; `PATH` guidance; the `patterns-script-conventions` amendment per AB-D3 | ARC-D17 | Claude |
| **4.6** | **Distribution to a machine without this checkout** (AB-D6, AB-D7). The bundled assets — both skills, the rules section, the OneDrive preset — live in `src/sessiontracking/assets/` and ship inside the package (`[tool.setuptools.package-data]`). **`st-tracking install --profile zero-footprint --harness …`** writes the user-level files: each skill into each harness's skills folder; the rules section as a marked block, appended if missing and replaced if present, in `~/.codex/AGENTS.md` / `~/.claude/CLAUDE.md` — deterministic, no AI placement. A release tag. Install docs: `uv tool install "git+https://github.com/leandror172/local-llm@<tag>#subdirectory=overlays/session-tracking"`, or `py -m pip install --user` with the same address, checking that Python's `Scripts` folder is on `PATH` | ARC-D4, ARC-D14, ARC-D15 | Claude |

**Exit:** the **durable acceptance harness** (`make accept-arcs`, like `make accept-p4`) passes on this
machine, with the sentinel probes this design already ran by hand:
- Codex, model-free: `codex debug prompt-input` with an isolated `CODEX_HOME` lists both skills and
  carries the injected `AGENTS.md` section;
- Claude Code: `claude -p --settings '{"disableAllHooks": true}' --output-format stream-json` lists
  both skills in its `system/init` event.

A probe whose harness is missing prints **SKIPPED**, never PASS.

**4.6's own acceptance — the "no checkout" test:** a throwaway home folder and a working directory
outside this repo; install from the git address at the tag; run `st-tracking install`; confirm both
skills land in that home's `.claude/skills` and `.agents/skills`, the rules block in its
`.codex/AGENTS.md`, and `codex debug prompt-input` (with `CODEX_HOME` inside it) lists the skills.
Also list the built wheel's contents and confirm `assets/` is inside. **Negative control:** a wheel
built without the package-data line must fail the check — proving it reads the installed package,
not this source tree.

## Phase 5 — Migration & acceptance

| Step | What | Design |
|---|---|---|
| **5.1** | **Merge the code — `feat/session-arcs` to master — first** (AB-D4). Everything is opt-in, so this changes nothing for any repo | — |
| **5.2** | **Migrate llm** — its own PR, after 5.1 (AB-D4): live `.claude/` tracking files → `.tracking/`; register v2; today's regions split per ARC-D6 (reading guide 6 / 3 / 14, watch list, Next); LTG's `ltg/corpus.yaml` follows the move. **The defining property is the path, so the work list comes from grep**: measured 2026-11-09, 32–36 non-history files cite tracking paths (e.g. `.claude/tasks.md` 36, `resume.sh` 33). **History stays where it is** (AB-D4) — `.claude/archive/`'s 95 archived logs and `docs/reports/` are neither rewritten nor moved, so nothing that cites them breaks | ARC-D3, ARC-D6, ARC-D7 |
| **5.3** | **Adopt P3 — the live case**: merge master into `feat/p3-d10-freeze`; `st-arc adopt oficina-p3 --key P3`; first handoff `P3#1`. Acceptance for `adopt` and for harvest: the seed lists the four 2026-09-08 commits and, under AB-D1, not `71c1fa0` | ARC-D11 |
| **5.4** | **The other four repos** (expenses, web-research, career-search, latent-topic-graph): reinstall with the default root; `--verify` exits 0; nothing of theirs moves until each opts in | ARC-D3 |
| **5.5** | **The work machine** (run by the user, native Windows; **needs 4.6**): install from GitHub per AB-D6, then zero-footprint install, OneDrive preset, one handoff + resume each in Codex and Claude Code. Settles the "Still unverified" table: Git Bash vs PowerShell, `uv` launchers, `AppData` outside OneDrive backup, real-OneDrive pointer-only sync, user-level Codex skills and `AGENTS.md`, the app's detached-HEAD worktrees | ARC-D17 and the table |

**Exit:** the design's "Still unverified" table is empty — every row either confirmed, or recorded as
failed with a follow-up task.

<!-- ref:session-arcs-build-decisions -->
## Build decisions (AB-D) — all decided

| ID | Question | Decision |
|---|---|---|
| **AB-D1** | **What harvest lists.** A merge landing after a handoff is credited to the next session (the P3 branch's `71c1fa0`) — and so is everything a merge *brings in* | **Decided** (user, 2026-11-18): **`--first-parent --no-merges`**. The first proposal, `--no-merges` alone, was **not enough** — measured on a scratch repo where an arc merged master and then committed: plain `git log` and `--no-merges` both credited master's commits to the arc; `--first-parent` alone still listed the merge; only both together listed the arc's own work. (The first run of that measurement hid the merge commit, because the shell hook's `rtk git log` drops merges; a graph view exposed it.) |
| **AB-D2** | **One `st-arc` command with subcommands**, or separate commands? | **Decided** (user, 2026-11-18): **one command** — one allowlist entry, one `.exe` launcher on Windows, one `--help`. Per-subcommand approval stays possible, since permission rules match by prefix (`Bash(st-arc list:*)`). `st-handoff` / `st-resume` stay as they are |
| **AB-D3** | **Amend `patterns-script-conventions`**, a security invariant ("bash wrappers over direct python3"). Its reasons: allowlist one script at a time, never `bash` or `python3` as a whole, and set up `PATH` for non-interactive shells | **Decided** (user, 2026-11-18): **amend, in step 4.5** — an installed package command (`st-handoff`, …) counts as the wrapper: it is one named executable, never a general interpreter, and 4.6's install check covers `PATH`. Bash wrappers remain required for unpackaged scripts (`benchmarks/lib/run-*.sh`, `mcp-server/run-server.sh`, …) |
| **AB-D4** | **llm's migration in its own PR after the code merges**, or in the same PR? | **Decided** (user, 2026-11-18): **its own PR, after the code** — the code PR is code + tests and changes nothing for any repo; the migration is content and can be reverted alone. So **5.1 (merge the code) precedes 5.2 (migrate)**, and **history stays where it is**, including `.claude/archive/`'s 95 logs |
| **AB-D5** | **This design session's handoff** | **Decided** (user, 2026-11-18): **the user says when.** It will be legacy `s141` on `feat/session-arcs`. Whenever it happens, **P3's next handoff waits for arcs — or takes `s142` by hand** (§ "The live case" in the design doc) |
| **AB-D6** | **How the package reaches a machine without this checkout** — raised by a side agent, 2026-11-09. The repo's own rule fires: switch to a published package "when (a) working from a machine without this checkout" (`ref:session-tracking-distribution`) | **Decided** (user, 2026-11-09): install **from GitHub** (the repo is public, so no login), **pinned to a release tag**; uv documented first, `py -m pip install --user` as the fallback — Python is available at work, uv is uncertain. A wheel file only if GitHub becomes unreachable; PyPI waits for the rule's trigger (b), an outside user |
| **AB-D7** | **Where the bundled assets live.** The package build includes only `src/`, so today's skills (`files/`) and rules section (`sections/`) would not reach a machine without this checkout | **Decided** (user, 2026-11-12): **`src/sessiontracking/assets/`** (`skills/session-handoff/`, `skills/session-resume/`, `rules/session-rules.md` — renamed from `claude-md-session-rules.md`, `presets/onedrive.yaml`), the single source for both installers — the overlay installer reads it by path from the checkout (`merge_sections` already resolves relative to the overlay folder, `overlays/lib/actions.py:267`; `user_files` resolves relative to `files/`, `:187`, so it needs a small change inside step 4.1), and `st-tracking install` reads it through `importlib.resources` from the installed package |
| **AB-D8** | **Do the ports keep the five defects 0.1's goldens pin?** The plan says 0.2 "passes 0.1's goldens unchanged", so keeping them is the default. Two lose data silently: rotation **drops an unterminated final line** (the archive stops at `wc -l`, then the truncation deletes it from the log), and harvest's boundary **matches a body line** (a commit quoting a handoff subject at line start becomes the boundary; earlier commits vanish from the harvest). Three are cosmetic or hard to reach: `--dry-run` creates `archive/`; the title comes from the LAST `Session N:` marker but the number from the FIRST; a `## 20…` line inside a code fence splits the newest entry. Fixing any of them in Phase 0 is a behaviour change for v11 repos, like AB-D1 — its golden flips in the port's diff | **Decided** (user, 2026-11-18): **fix the two data-loss defects in the ports, keep the three cosmetic ones** — the rest stays a pure port. Phase 0 so makes three deliberate v11 changes (AB-D1 + these two), each a golden flip in its step's diff: the flipped golden expects the corrected output and its `bash` variant becomes `xfail(strict=True)` until 0.7 retires the bash — so the bash defect stays pinned |
| **AB-D9** | **Does harvest's no-boundary fallback ("last 20") also list with `--first-parent --no-merges`?** AB-D1 named the listing after a handoff; harvest has a second one. Measured 2026-11-18: the fallback fires in **none** of the five v11 repos (each has handoff commits: 62/65/3/81/26); in v12 it fires only without a usable boundary — an arc's first handoff, a `last_handoff_head` made unreachable by rebase or squash, a brand-new repo — mostly on the work laptop. On llm's `master` the plain list is recent merged-in PR content (plausible, easy to mis-credit); the first-parent list pads with month-old main-line commits (visibly stale) | **Decided** (user, 2026-11-18): **both listings** — one rule for what harvest lists; the noise it leaves is loud, not plausible. A merge-history fallback golden flips the AB-D8 way. A better first-handoff boundary (`merge-base..HEAD`) is filed as T-146 for step 1.6 |
| **AB-D10** | **With today's register (v1), what happens when a non-default tracking root is configured?** A v1 register spells `.claude/` into its `file:` paths and joins them to the PROJECT root, while 0.4 moves code-owned paths (rotation, run logs) to the TRACKING root — so any other root splits one handoff's writes: inside the project silently (the log in `.claude` grows, rotation finds nothing at the new root), outside it with a commit failure that does not name the cause | **Decided** (user, 2026-11-20): **refuse until register v2** — both CLIs stop before touching anything, naming both paths and how to unset. Nothing needs a non-default root before Phase 1's register v2; external mode (Phase 3) needs v2 anyway |
| **AB-D11** | **How is one configured root value read?** The design fixed the lookup order (ARC-D9) but not an empty value, a leading `~`, or a relative path — which matters because the git config pointer is shared by every worktree of a clone | **Decided** (user, 2026-11-20): **empty or whitespace = not set** (falls through); **`~` expanded**; **relative refused** ("relative to the project" would give each worktree a different folder, breaking ARC-D9). Found while testing it: pathlib RAISES `RuntimeError` for an unknown `~user`, which reached the CLI as a traceback — now a `RootError` with its own test |
| **AB-D12** | **Does Phase 0 fix the rollback?** Measured at 0.6, pre-existing in v11: the rollback is `git checkout -- <paths>`, which restores from the INDEX — after the handoff's own `git add`, a failed commit (e.g. a rejecting pre-commit hook) leaves the tracking files modified and staged while the report says `rolled_back`; the precondition never looks at `archive/`, so `git add <archive>` sweeps in a hand edit of an archived file; a rollback whose own checkout fails raises out of `run_handoff` with no report. Every rollback test failed BEFORE `add` (`boom_rotate`), so none could see it | **Decided** (user, 2026-11-26): **fix all three now, before 0.7** — restore HEAD with `checkout --no-overlay HEAD --` over the files plus a staged archive; the precondition covers `archive/`; a failing rollback is reported, never raised and never called rolled back. Phase 0's **fourth** deliberate v11 change (after AB-D1 and AB-D8's two): a v11 handoff whose commit is rejected now really rolls back, and one with a dirty `archive/` is refused |
| **AB-D13** | **How does Phase 0 end when 0.7 changes overlay-owned files?** Every phase must end with `--verify` at 0 in all five repos, but the plan reinstalls nothing before 5.4 — and reinstalling now would ship wrappers over `st-harvest` / `st-rotate`, which exist only on `feat/session-arcs` (measured: master has neither port), into five repos that share llm's editable install, so harvest would break everywhere whenever llm is checked out on master | **Decided** (user, 2026-11-26): **build in source now, propagate at 5.4.** Until then the gate is RESTATED, not waived: each repo's `--verify` reports exactly three `DIFF`s — `.claude/tools/rotate-session-log.sh`, `.claude/tools/handoff-harvest.sh` and the user-level `~/.claude/skills/session-handoff/SKILL.md` — and nothing else (measured in all five, 2026-11-26; the question as asked named two — the SKILL.md switch, part of 0.7, was found by running `--verify`). Until 5.4 a v11 handoff's rotation runs the port in-process (since 0.2), but its harvest step and any MANUAL rotation run the old bash, without AB-D1/AB-D8's corrections. **For 5.4:** `SKILL.md` installs skip-if-present, so a reinstall alone will not refresh it |
<!-- /ref:session-arcs-build-decisions -->

**Filed separately (user, 2026-11-09):** a Codex CLI backend for the overlay installer's AI merge
mode — **T-142** in `.claude/tasks.md`. It improves the overlay system, not session arcs, and is not
on the work laptop's path, whose install needs no AI placement.

## Risks

| Risk | Where it bites | Guard |
|---|---|---|
| A ported script differs from the bash in an edge case nobody wrote down | 0.2, 0.3 | 0.1's goldens run against *both* before the bash is retired |
| A guard that cannot fire | 1.3, 1.5, 3.3 | every guard ships with a fixture where it must fire (the old ARC-D12 number check is the precedent) |
| Native Windows untestable here | all of 4, 5.5 | `pathlib`, no `shell=True`, no bash — then the work machine settles it, step by step. **Output encoding — FIXED 2026-11-20, scope corrected by a side agent:** on native Windows a PIPED stdout uses the ANSI code page, which has no `═` or `→`. The 0.3 entry named harvest only; **`st-resume` is worse** — it prints the `═` banner at the start of every session. Simulated here (`PYTHONIOENCODING=cp1252`, piped): the real `st-resume` died with `UnicodeEncodeError` on its first line. Now every text-printing command writes UTF-8 (`sessiontracking/console.py`; `tests/test_console.py`; mutation rows T9/T10). `st-handoff` was never affected — it prints only `json.dumps`, which escapes non-ASCII. **Still for the work machine:** how each consumer DECODES the bytes — Claude Code / Codex reading UTF-8, or a PowerShell pipeline re-decoding in the console code page (garbled, not a crash) **Also (from 0.5):** `os.replace` raises `PermissionError` on Windows while another program holds the target open (OneDrive syncing it, an editor) — the write fails cleanly, but a bounded retry may be needed; and a hard crash (power loss) can leave a `*.st-tmp` inside `archive/`, which `git add .claude/archive` would commit — a `.gitignore` entry belongs to the install (Phase 4) |
| Migration rewrites history | 5.2 | history stays in place by rule (AB-D4); the grep list reviewed before any edit |
| The other four repos break on reinstall | 5.4 | the root default stays `.claude`; register v1 still loads; `--verify` gates |
