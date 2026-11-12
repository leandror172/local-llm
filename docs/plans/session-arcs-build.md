# Session arcs — build plan

**Created:** 2026-11-09
**Branch:** `feat/session-arcs`
**Design:** `docs/plans/session-arcs.md` — ARC-D1…ARC-D17, all decided by the user. This plan builds
that design; it re-decides nothing. Where building needs a choice the design did not make, it is
listed as an **AB-D** decision (§ "Build decisions") and waits for the user.
**Status:** PLAN — not started. No code written.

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
`install-overlay.py --verify` exiting 0 in all five repos.
<!-- /ref:session-arcs-build-phases -->

## Phase 0 — Foundations (no behaviour change for v11)

| Step | What | Design | Built by |
|---|---|---|---|
| **0.1** | **Characterize the bash.** Golden-output tests for `rotate-session-log.sh` and `handoff-harvest.sh` on fixture repos — including a merge commit landing after a handoff (the `71c1fa0` shape, § "The live case") | ARC-D17 | Claude |
| **0.2** | **Port rotation into the package**, called in-process by `st-handoff` — `handoff/mechanics.py:153` stops running bash. Passes 0.1's goldens unchanged | ARC-D17 | **local coder** (tests exist) |
| **0.3** | **Port harvest as `st-harvest`.** Legacy boundary unchanged here (newest `chore(session-handoff): session ` commit, then last-20); `--no-merges` per AB-D1 | ARC-D17 | **local coder** |
| **0.4** | **One root resolver**: `SESSION_TRACKING_ROOT` → `git config sessiontracking.root` → the in-repo default, which **stays `.claude`**. Replaces the ~10 hardcoded `.claude` sites (`handoff/cli.py:56`, `handoff/runlog.py:40,47,88`, `handoff/mechanics.py:153`, `handoff/orchestrator.py:242`, `resume/cli.py:36,45`, `resume/steps.py:216`). Separates `project_root` from `tracking_root` everywhere | ARC-D3, ARC-D9 | Claude |
| **0.5** | **One write path**: temp-and-rename for every write, both modes | ARC-D10 | **local coder** |
| **0.6** | **The store seam**: `SubprocessGit` already takes its root (`handoff/gitio.py:14-20`, built once at `handoff/cli.py:235`). Prove, by test, that the orchestrator never assumes `tracking_root == project_root` — Phase 3's store is this class pointed elsewhere | ARC-D2, ARC-D16 | Claude |
| **0.7** | **Wrappers**: the four `.sh` files shrink to thin POSIX wrappers over the `st-*` commands | ARC-D17 | Claude |

**Exit:** all 214 package tests plus the new ones green; the 0.1 goldens pass against the Python
ports; `--verify` exits 0 in all five repos with no file of theirs changed.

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
| **5.1** | **Migrate llm** (opt-in, its own PR): `.claude/` tracking files → `.tracking/`; register v2; today's regions split per ARC-D6 (reading guide 6 / 3 / 14, watch list, Next); LTG's `ltg/corpus.yaml` follows the move. **The defining property is the path, so the work list comes from grep**: measured 2026-11-09, 32–36 non-history files cite tracking paths (e.g. `.claude/tasks.md` 36, `resume.sh` 33); the 14–16 history files (`.claude/archive/`, `docs/reports/`) are **never rewritten** | ARC-D3, ARC-D6, ARC-D7 |
| **5.2** | **Merge `feat/session-arcs` to master** | — |
| **5.3** | **Adopt P3 — the live case**: merge master into `feat/p3-d10-freeze`; `st-arc adopt oficina-p3 --key P3`; first handoff `P3#1`. Acceptance for `adopt` and for harvest: the seed lists the four 2026-09-08 commits and, under AB-D1, not `71c1fa0` | ARC-D11 |
| **5.4** | **The other four repos** (expenses, web-research, career-search, latent-topic-graph): reinstall with the default root; `--verify` exits 0; nothing of theirs moves until each opts in | ARC-D3 |
| **5.5** | **The work machine** (run by the user, native Windows; **needs 4.6**): install from GitHub per AB-D6, then zero-footprint install, OneDrive preset, one handoff + resume each in Codex and Claude Code. Settles the "Still unverified" table: Git Bash vs PowerShell, `uv` launchers, `AppData` outside OneDrive backup, real-OneDrive pointer-only sync, user-level Codex skills and `AGENTS.md`, the app's detached-HEAD worktrees | ARC-D17 and the table |

**Exit:** the design's "Still unverified" table is empty — every row either confirmed, or recorded as
failed with a follow-up task.

<!-- ref:session-arcs-build-decisions -->
## Build decisions (AB-D) — waiting for the user

| ID | Question | Lean |
|---|---|---|
| **AB-D1** | **`--no-merges` in harvest?** A merge landing after a handoff is otherwise credited to the next session (measured on the P3 branch: `71c1fa0`) | yes |
| **AB-D2** | **One `st-arc` command with subcommands**, or separate `st-arc-start` …? One name means one allowlist entry per harness | one command |
| **AB-D3** | **Amend `patterns-script-conventions`**, a security invariant ("bash wrappers over direct python3"). Its reason is narrow allowlisting — `./script.sh` per script, never all of `bash` or `python3`. Console commands (`st-handoff`, …) meet that reason in a form that works on Windows, so the amendment adds them as the cross-platform form of the rule; bash wrappers stay for unpackaged scripts. Not changed without the user | amend |
| **AB-D4** | **llm's migration (5.1) in its own PR after the code merges**, or in the same PR as the code? | its own PR |
| **AB-D5** | **This design session's handoff**: as legacy `s141` now (safe as long as P3's next handoff is an arc — § "The live case"), or wait for the code? | `s141` now |
| **AB-D6** | **How the package reaches a machine without this checkout** — raised by a side agent, 2026-11-09. The repo's own rule fires: switch to a published package "when (a) working from a machine without this checkout" (`ref:session-tracking-distribution`) | **Decided** (user, 2026-11-09): install **from GitHub** (the repo is public, so no login), **pinned to a release tag**; uv documented first, `py -m pip install --user` as the fallback — Python is available at work, uv is uncertain. A wheel file only if GitHub becomes unreachable; PyPI waits for the rule's trigger (b), an outside user |
| **AB-D7** | **Where the bundled assets live.** The package build includes only `src/`, so today's skills (`files/`) and rules section (`sections/`) would not reach a machine without this checkout | **Decided** (user, 2026-11-12): **`src/sessiontracking/assets/`** (`skills/session-handoff/`, `skills/session-resume/`, `rules/session-rules.md` — renamed from `claude-md-session-rules.md`, `presets/onedrive.yaml`), the single source for both installers — the overlay installer reads it by path from the checkout (`merge_sections` already resolves relative to the overlay folder, `overlays/lib/actions.py:267`; `user_files` resolves relative to `files/`, `:187`, so it needs a small change inside step 4.1), and `st-tracking install` reads it through `importlib.resources` from the installed package |
<!-- /ref:session-arcs-build-decisions -->

**Filed separately (user, 2026-11-09):** a Codex CLI backend for the overlay installer's AI merge
mode — **T-142** in `.claude/tasks.md`. It improves the overlay system, not session arcs, and is not
on the work laptop's path, whose install needs no AI placement.

## Risks

| Risk | Where it bites | Guard |
|---|---|---|
| A ported script differs from the bash in an edge case nobody wrote down | 0.2, 0.3 | 0.1's goldens run against *both* before the bash is retired |
| A guard that cannot fire | 1.3, 1.5, 3.3 | every guard ships with a fixture where it must fire (the old ARC-D12 number check is the precedent) |
| Native Windows untestable here | all of 4, 5.5 | `pathlib`, no `shell=True`, no bash — then the work machine settles it, step by step |
| Migration rewrites history | 5.1 | history directories excluded by rule; the grep list reviewed before any edit |
| The other four repos break on reinstall | 5.4 | the root default stays `.claude`; register v1 still loads; `--verify` gates |
