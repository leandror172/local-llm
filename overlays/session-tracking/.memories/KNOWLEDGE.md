# session-tracking overlay — Knowledge (Semantic Memory)

*Concept-organized current truth for the session-handoff pipeline and the overlay that
ships it. Read on demand. Each section = one concept, consolidated across rounds; the
"Source / more detail" pointers at section end lead to the records holding the full
findings. Chronology lives in `.claude/archive/session-tracking-handoff-history.md`
(per-round narrative) and `git log -- overlays/session-tracking/`. Restructured
2026-07-08 (session 110), per web-research `docs/research/memory-architecture-design.md`
and mirroring latent-topic-graph's L-08 dream pass.*

*What belongs here: whatever a model should know about this overlay BEFORE working in
it, that it would otherwise have to read the source to learn — orientation (what lives
where, what the modules do) as much as hard-won invariants. Test for inclusion: "I'm
about to use or change something in this area — what do I remember about it?" If the
answer would save a read-the-source round-trip, it belongs.*

*Write protocol: when a session produces durable knowledge — a finding, OR new/changed
structure a future session would otherwise rediscover by reading code — UPDATE the
relevant concept section(s) in place; replace superseded values, don't append a dated
block (consolidation happens at write-time, not in a later pass). Add a new section only
for a genuinely new concept. Point "Source / more detail" at the PR/plan/report that
established the fact. Per-round narrative belongs in the archive file, not here. Status
trivia (open PRs, test counts, current version) belongs in `QUICK.md`, not here.*

---

<!-- ref:handoff-pipeline-map -->
## Pipeline orientation — what lives where (`src/sessiontracking/`, v11 package)

The handoff pipeline replaces the token-heavy "Claude reads every tracking file and
writes each section via many Edits" skill with a **register-driven deterministic
transaction**. Scope A uses NO local model — Claude decides *content*, the pipeline does
*read + write*.

Layout: `register/` (primitive) + `handoff/` and `resume/` (products). Products import the
primitive; never each other.

Safety core (pure functions over `(role/Region, text)`, stdlib-only):
- `register/locator.py` — finds the byte range a role owns. Four locator kinds: `ref_block` /
  `structural` / `field` / `checklist`. Returns `Region(start, end, interior)` — the
  single boundary source of truth. **A `ref_block`'s marker prefix follows the role's scope**
  (session-arcs step 1.3; ARC-D7, AB-D16): an arc-scoped role is found by `<!-- arc:KEY -->`,
  every other role — shared, or schema 1, which has no scope — by `<!-- ref:KEY -->`. The
  register has no prefix field, so it cannot spell an arc file with `ref:` blocks (repo-wide
  duplicate keys, a `check-ref-integrity.py` ERROR). `arc:` blocks are invisible to
  `ref-lookup.sh`, `check-ref-integrity.py` and LTG, which match the literal `ref:`.
  `MARKER_PREFIXES` is THE ONE definition of the prefixes — the verifier imports it.
- `handoff/applier.py` — mutates text. Write modes: `replace` / `prepend` / `append` /
  `checkoff` / `nomodel`.
- `handoff/verifier.py` — recompute-and-compare: re-derives the expected text byte-exact,
  independently of the applier, then diffs. Plus the block-marker multiset invariant: every
  `ref:` AND `arc:` marker (its regex is built from the locator's `MARKER_PREFIXES`), counted
  in every file whatever the role's scope. **Only a marker that travels INSIDE an edit reaches
  this check** — content that carries one, or a replaced block that enclosed one; a marker
  removed from the modified text any other way trips the byte comparison first. So a log entry
  or status text that spells a block marker literally — the HTML-comment syntax around a
  lowercase `arc:` or `ref:` key — is refused: name the marker in prose without the comment
  syntax. (The same spelling in ANY tracked `*.md` is an "unclosed block" ERROR in
  `check-ref-integrity.py` for the `ref:` form — this paragraph's first draft tripped it.)

Around it:
- `handoff/mechanics.py` — header-field bumps, `next-session-N` (bootstraps to 1 on a fresh
  repo), date, rotation invoker, `LogEntry` + `render_log_entry()`.
- `handoff/orchestrator.py` (+ injected `handoff/gitio.py` adapter) — atomic stage → apply → verify →
  write → rotate → commit. **The store seam (step 0.6):** the orchestrator's `repo_root` is the
  REGISTER BASE, not necessarily the project or git's root; every path it hands the adapter is
  ABSOLUTE, and `SubprocessGit` alone roots it at its own repository (relative / outside →
  `StoreError` → a precondition refusal). Phase 3's external store = this class pointed at the
  tracking folder. Proved with real git over four layouts in `tests/test_store_seam.py` —
  `FakeGit` cannot prove rooting (its `is_clean` ignores its paths).
- `handoff/payload.py` — the payload schema + parser. `register/registry_io.py` — PyYAML
  register loader; validates `registry.yaml`'s `version:` against `SUPPORTED_REGISTER_SCHEMAS` and
  refuses a schema the caller does not run. `register/schema.py` (step 1.2) — what a register of each
  schema IS: `Register` (the roles dict + `.version`), `validate_v2`, `instantiate(register, arc)`.
- `register/schema.py` `Layout` (step 1.6, AB-D20 (5)) — a schema-2 register's `layout:` block names
  two folders below the tracking root, `arcs` and `sessions` (ARC-D3's names by default). ONE
  spelling: an arc role's `file:` must start with `<arcs>/{arc}/`, and code never spells either
  folder — it asks `arc_folder` / `arc_metadata_file` / `arc_sessions_folder` /
  `shared_sessions_folder`. No role may point at an entry folder, `LATEST` or `arc.yaml` (the
  handoff writes those whole), and `log-entry` / the two header roles are REFUSED under schema 2.
  `Register.layout` is `None` under schema 1; like `.version`, it does not survive a plain copy.
- `entry.py` (step 1.6) — the session entry FILE: frontmatter (`handle`, `title`, `written` with its
  UTC offset, `summary`) + the v11 sections. Reads and formats only; top-level because resume's
  views (2.2) read it and `handoff`/`resume` never import each other. An arc's next number is its
  highest entry file + 1 (`number_of` is loose on purpose: a miscount skips a number, a miss mints
  one twice); a no-arc number comes from `sessions/LATEST`, which refuses an unresolved merge.
- `handoff/payload.py` has TWO paths since step 1.6: `parse(text)` is v11's parser, unmoved (272
  retained payloads parse identically to the previous handoff commit's); `parse(text, schema=2)`
  takes a `summary` slot, no `current_layer`, an optional `phase:`, and refuses frontmatter keys it
  does not consume. `validate(payload, register, arc=)` follows the REGISTER's schema and refuses a
  payload parsed for the other one.
- `handoff/schema2.py` (step 1.6) — the schema-2 transaction, BESIDE `orchestrator.run_handoff`
  (schema 1, unmoved: session 145's real handoff gives the identical git tree under the engine
  before 1.6 and after). `cli.main` dispatches on `register.version`. What it must not lose:
  (1) the entry is a NEW file — outside locate/apply/verify, so block markers are checked in
  `build_entry`; (2) uniqueness is of the NUMBER, not the file name (`next_number` refuses a
  `LATEST` behind an entry already in the folder); (3) rollback names to git only paths git
  knows — before `add` that excludes the new entry (and a first `LATEST`), which are unlinked
  instead; one unknown path makes git abort the WHOLE restore; (4) `committed_entry` runs BEFORE
  the guards — a committed run says so wherever the checkout has moved; (5) a branch or arc
  refusal at promote leaves the run `-pending` (its payload is not wrong); (6) the trailer is
  read with git's trailer parser, `--grep` only pre-filters. `st-rotate` refuses a schema-2
  repository; a tracking root outside the project runs since step 3.4 (two adapters — see
  `handoff/cli.Repositories`; `run(project_git=)` gives an arc its `last_handoff_head`).
- `handoff/schema2.py` `--amend` (step 1.7, AB-D21 (6)) — a regions-only handoff, `check_amend` /
  `amend` beside `check` / `run`: append blocks and `checkoffs:` only. No entry, number, `LATEST`
  or `arc.yaml` write, so the arc's harvest boundary does not move. Subject `… session <newest
  entry's handle> — amend`, read at promote, with the trailer; no entry yet → `NothingToAmend`
  (`tracking_error`). Same `resolve` and `_guarded` as a handoff. The mode travels in the run
  directory's `mode` file; `--amend` beside `--id` / `--abort` is refused under schema 2 only; the
  JSON `amend` comes from that file, never the subject. OUTSIDE an arc, and on `--arc`'s legacy
  fallback, harvest's subject boundary SKIPS amends and does not list them (both schemas; see the
  `harvest.py` bullet below), so work between the handoff and the amend stays in the next harvest.
- `register/schema.py` tasks (step 1.7, AB-D21 (2)/(3)) — a schema-2 register states a top-level
  `task_key:` (default `T`; `[A-Z][A-Z0-9]{0,5}`; stated-but-empty REFUSED; schema 1 never reads
  it → `Register.task_key is None`), and an unknown top-level key is refused (`task-key:`). A TASK
  FILE is the file of a `write_mode: checkoff` role — never a role name (schema 1's collector
  still says `tasks-checkoff`): at most one per scope, locator `checklist`. `task_files(register)`
  = THIS register's (one arc's: shared + its arc; as loaded: shared only);
  `every_task_file(register_as_loaded, arc_folders)` = everything a checkoff or uniqueness check
  must reach (refuses one arc's register); `is_task_append(register, role)`. Paths are compared
  exactly — not ignoring case.
- `handoff/tasks.py` (step 1.7) — schema 2's task rules, run inside `schema2._collect` (its OWN
  collector beside schema 1's `_collect_edits`), at stage and promote. A filed task line carries
  exactly one `KEY-N` in the first 40 chars, KEY = the arc's key (also for the shared file) or
  `task_key`, unused on any task line of any task file. Only ids a handoff ADDS are checked — real
  files already repeat ids and hold lines with 0 or 2 ids in the window. A checkoff's file is
  known only after the search, so `_guarded` puts EVERY existing task file in the precondition
  whenever the payload works tasks; commit and rollback name the files actually written.
  `locator.py` holds THE definition of a task line's id (`TASK_ID_WINDOW`, the boundary, the
  marks) — the filing check and `_locate_checklist` share it.
- Mutation table gotchas (step 1.7): rows anchor on exact source lines — adding a keyword to a
  constructor call made two rows STALE, re-anchor in the same change; a mutation that defaults
  with `or` also swallows YAML's falsy retypings (`NO` → `False`); pytest's `pythonpath = ["src"]`
  overrides `PYTHONPATH`, so an old engine under pytest needs `-o pythonpath=`. New tests are
  often reddened by OLDER rows of the same file — re-derive every row of a test file after adding
  to it. The Edit tool trims trailing spaces, so an anchor ending in a space stops matching.
- `arcs/` (step 1.8; ARC-D8/D11/D13, AB-D22) — `st-arc`. `keys` (a new arc's checks, and
  `scan_arcs`: every local branch and remote-tracking ref AS THEY ARE, never fetched, plus the
  working tree; a closed arc keeps its key; the tracked-text rule is ONE `git grep` filtered by
  `locator.key_prefix_pattern`) and `scaffold` (the arc folder derived from the register, proved
  with `locate`; an arc role may use `ref_block` or `checklist` only) write nothing. `lifecycle`
  runs `start` / `adopt` / `bind` / `close` as ONE commit or nothing: all refusals first, then
  each git step on an undo stack, unwound in reverse. Measured: with a failing post-checkout hook
  `git switch` and `git worktree add` take effect AND exit 1 — so those undos are pushed BEFORE
  the step and judge by state. Commits name their paths (`git commit -- paths`). `start` re-reads
  the register and re-runs the key checks in the NEW checkout; `--worktree` writes and commits in
  the new worktree (in-repo) or in the store (external), and is refused only under a configured
  tracking root INSIDE the project (`_refuse_a_shared_root(roots)` reads `Roots.source`). `ArcGit` subclasses
  the handoff's adapter, which never creates branches. Subjects start `chore(session-arc): `,
  which harvest's legacy listing leaves out. `list` shows one record per arc name when refs
  disagree: its own bound branch, then the later bind, then the working tree.
- `st-arc close` (`arcs/closing.py`) — on the arc's BOUND branch only; after a merge-back that is
  `bind`, then `close`. Moves each OPEN task with its extent to the end of the shared task-append
  region, found by property (shared scope AND `is_task_append` — the arc's own append role passes
  `is_task_append` too); ids kept; done and `- [~]` lines stay; sets `status: closed` only. **A
  task's extent** (`locator.open_task_extents`, THE definition) is its line plus the INDENTED body
  under it — "up to the next task line, heading or marker" swallowed a `---` line, the next
  section's prose and a `- [~]` task on the real files. **Conservation** (`prove_conserved`, six
  clauses) runs before any write and reads only texts, never the mover's extents. Gotcha:
  `git worktree repair` (git 2.34) does NOT re-link a COPIED worktree — rewrite both link files
  (`test_arc_exit.Story.copy`).
- `handoff/harvest.py` `--arc NAME` (step 1.6) — the boundary is the arc's `last_handoff_head`,
  the commit its last handoff was made ON TOP OF; so the range holds the handoff's own commit,
  dropped for touching only files a HANDOFF WRITES (`written_by_a_handoff`: a shared role's file,
  or anything under the layout's `arcs/` / `sessions/`), never for its subject. NOT "everything
  under the tracking root", as first built: at the default root that is `.claude/`, and 159 commits
  of real work in the five repos touch nothing else (AB-D20 (6)). `is_ancestor` first:
  `git log <sha>..HEAD` does not fail after a rebase, it credits the whole branch again. This path
  loads the register (the layout says where `arc.yaml` is) and, since the Phase 3 Exit (AB-D32 (2)), asks
  the store chain ONCE before it (`_the_register_as_the_store_allows` — a reader, as `st-resume` is);
  without `--arc` harvest reads no register and asks no store.
  `main` binds `sys.stdout`/`sys.stderr` as DEFAULT ARGUMENTS — a test must pass its own streams,
  `capsys` captures nothing.
- `handoff/runlog.py` — per-run dir in `runlog.runs_folder(roots)`, the ONE answer `create_run_dir`,
  `find_pending_run` and `count_runs_by_status` share: `<root>/local/handoff-runs/` in-repo (no git
  run), `<git-common-dir>/session-tracking/handoff-runs/` under an external root (AB-D25 (2)) — one
  folder for every worktree, so a run staged in one is promoted from another, and a synced store
  never holds a payload. Named `session-<N>-<ts>-<suffix>-<status>/`
  holding `input.md` (verbatim payload = recovery artifact) + `report.md` (audit). The name minus
  its status is the run's HANDLE; `<suffix>` is six random hex digits (step 1.6), and a run with no
  session number yet (register schema 2 mints it at promote) is `handoff-<ts>-<suffix>-<status>`.
- `handoff/cli.py` — the CLI, entry point `st-handoff`. `run-handoff.sh` — the thin shim.
- `handoff/rotation.py` — session-log rotation, called in-process by `mechanics.rotate`
  (session-arcs step 0.2); `handoff/harvest.py` — `st-harvest` (step 0.3): boundary walks ALL
  parents and matches the subject; both listings `--first-parent --no-merges` (AB-D1/D8/D9).
  An AMEND is neither the boundary nor listed (AB-D21 (6)): titled exactly `amend` AND repeating a
  handle an OLDER handoff subject carries — a handoff mints its handle, an amend never does, so a
  handoff TITLED "amend" is still a boundary. Limit (pinned): an amend whose handoff is not in the
  history is the boundary, as before. Read from the subjects already fetched; dropped by SHA.
  Both are pinned by goldens (`tests/test_{rotate,harvest}_golden.py`), run in-process AND through
  the shipped `.sh`, which since step 0.7 is a thin POSIX wrapper over `st-rotate` (`rotation.cli`)
  / `st-harvest`. Wrapper tests get their engine from `conftest.py`'s `st_engine` (launchers over
  the tree's own src/, first on PATH) and run from a scratch cwd — never the developer's installed
  tool (it follows llm's checked-out branch), never pytest's cwd (a `$PWD` bug would rotate a REAL
  log). Not propagated to the repos until 5.4 (AB-D13).
- `roots.py` — the ONE tracking-root resolver (step 0.4): `Roots(project, tracking)` owns every
  tracking path; lookup `$SESSION_TRACKING_ROOT` → `git config --local sessiontracking.root` →
  `in_repo_roots`: `<project>/.tracking` when it holds a register, else `<project>/.claude` (AB-D26).
  `Roots.source is None` means no setting named it — either folder; `is_default` still means `.claude`.
  A register-v1 repo refuses any non-default root (AB-D10):
  `check_v1_register_fits(roots, register)` — schema 2 fits any root (step 1.4); `st-rotate`
  loads no register and refuses via `check_default_root` until 1.6. `register_root(roots,
  register)` is the ONE rule for which root a `file:` joins: schema 1 → project, 2 → tracking.
  **`Roots.is_external` is THE test of "external"** (step 3.4): the tracking root resolves outside
  the project's work tree. `Roots.source` records which setting named the root (`FROM_ENV` /
  `FROM_GIT_CONFIG`; not part of a root's identity), and `read_git_common_dir(project)` finds the
  clone's shared git folder.
- `resume/region.py` — **fetch with hash** (step 1.4; ARC-D12, ARC-D17): `st-resume --region
  <role> [--arc NAME]` prints `base: <hash>` on line 1, then the region's interior byte for
  byte. Base = `locator.region_base` (SHA-256 of the interior, 16 hex) — the value the handoff's
  stale-base check compares (1.5). Reads the HANDOFF's register, never `resume.yaml`. The first
  consumer that RAN schema 2; the render path runs it too since step 2.1 (`resume/cli.py`,
  `SUMMARY_SCHEMAS = (1, 2)`). Fetchable:
  `ref_block` and `field`; an absent block is an error here, unlike the render path's fallback.
- `handoff/guards.py` — the branch guards (step 1.5): `check_bound_branch` (an arc hands off only
  from its bound branch) and `check_on_a_branch` (no handoff on a detached HEAD), over
  `SubprocessGit(<project>).current_branch()` — `None` when detached. Called since step 1.6 by
  `schema2.resolve`, at stage AND at promote, for schema-2 handoffs only — a schema-1 handoff on a
  detached HEAD still commits (pinned). `check_arc_on_a_branch` is the detached check alone, run
  BEFORE the arc's `arc.yaml` is read.
- `handoff/runlog.py` `create_run_dir` REFUSES an existing directory (step 1.5): the name is the
  run's handle, and two stages in one second used to share it — the second overwrote the first's
  `input.md`, which the first then committed. Since step 1.6 the random suffix makes that refusal a
  backstop (two stages in one second each get a run), reachable in tests by pinning the suffix.
  A run is only ever RENAMED to its next status (`_retitle`), and refused when that name is taken:
  `shutil.move` moved it INSIDE the existing directory, where `--id` could not find it.
- `store/` (step 3.1; ARC-D9, ARC-D16, AB-D25) — the EXTERNAL tracking store and `st-tracking init
  --external`. `layout.py` is PURE (no git, no writes): `default_git_data`
  (`%LOCALAPPDATA%` / `~/AppData/Local` on `nt`, `~/.local/share` elsewhere, then
  `session-tracking/<repo>.git`; `XDG_DATA_HOME` is not consulted), `repo_name(common_dir)` (the
  MAIN work tree's folder name — `.git`'s parent, else the dir's own name minus one `.git`),
  `read_gitdir_file` (a REGULAR file of exactly one `gitdir:` line, else `None`; never raises),
  `missing_git_data` + `history_missing_message` (step 3.2's sentence — the other commands import
  them), `classify_folder` (eight `FolderKind`s). `init.py`: `plan` — EVERY refusal, reading only —
  then `carry_out` (the steps; a failure becomes `InitFailed`, whose reason is re-read from the
  DISK, never from what the run believes it did). **Nothing is undone and the clone's pointer is
  set LAST.** Convergence rule: a run stopped part-way leaves "a store with no commit yet", which
  the next run finishes — `.gitignore` alone without the flag (refused if other files are there),
  everything with `--fresh-history`. Adopt never runs `git init`, and takes only git data that is
  a store's OWN: not a linked work tree (git dir ≠ common dir) and no `core.worktree` — structural
  checks, no marker in the store's config. `store/` runs git through its own two small helpers
  (duplicate before abstracting).
- `store/ownership.py` (step 3.4, round 2) — whose git data is a folder's: `linked_work_tree(folder)`
  (its git dir and common dir when they differ) and `work_tree_of_its_own(folder)` (the
  `core.worktree` value). Detection only — it never raises or prints. TWO callers word their own
  refusals: `init` (adopting) and `usable` (a pointer set by hand). Prediction against reality at
  the extraction: yes/no answers were expected; both callers needed the VALUES for their sentences.
- `store/usable.py` (step 3.4) — `check_usable_store(roots)`: a no-op in-repo (no git run). Under an
  external root, in this order: the root is inside ANOTHER work tree of this clone (its own
  sentence — a configured in-repo root is one absolute path every work tree shares) →
  `classify_folder` (ABSENT = a stale pointer, named by `Roots.source`, with `st-tracking init
  --external <new path>` for a moved folder; data gone = `layout.history_missing_message` word for
  word; any other kind = not a tracking store) → the two ownership questions → the store's
  `git symbolic-ref --quiet HEAD` (exit 1 = detached, refused; any other failure = git refuses the
  data, in git's words). `StoreUnusable` is a `RootError`, so every CLI that reports a `RootError`
  reports it (`st-handoff`: exit 2, `error`). About seven git processes per call. **In `st-handoff`
  it runs AFTER a register that loads** — schema 1 keeps its own refusal of a non-default root —
  **and BEFORE reporting a register that does not**: a stale pointer is not "File not found".
  `--abort` is gated by it too (stricter than an abort needs). **Since step 3.2 the chain is
  `store_finding(roots)`** → `StoreFinding(reason, in_another_work_tree)` / `None` (in-repo: `None`,
  no git); `check_usable_store` raises `StoreUnusable(finding.reason)`, so the writers did not move.
  `st-resume` and `st-harvest --arc` ask it each through its OWN `_store_finding_for_a_reader`
  (`resume/cli`, `handoff/harvest` — two copies on purpose until T-218; a chain that RAISES reads as
  no finding — the writers' crashes there are T-191's); `st-resume` decides what a finding means:
  `_load_resume_config` / `_load_register` (a failed load → the finding's sentence),
  `_fitting_register` then `_refuse_another_work_trees_root` (T-185), `_warning_lines` →
  `_render_all(…, warning=)` (the `!` line first, one line), `_refuse_a_fetch_under` (`--region`:
  any finding). AB-D27 holds the rulings. **The sentences name no command (T-175, AB-D30):** `st-arc`
  and `st-resume` print them too. `--region` words a finding for a reader
  (`resume/cli._as_a_fetch_says_it`, the lead-in `REGION_LEAD_IN`) and hands THAT finding to the same
  `_fitting_register`, so the refusal after a failed load and the final one cannot differ.
- `handoff/cli.py` `Repositories(project, store)` (step 3.4) — the two git adapters of a schema-2
  handoff: the PROJECT's for the branch and detached-HEAD guards, the other refs (AB-D23) and an
  arc's `last_handoff_head`; the STORE's for the clean-tree check, `add`, `commit`, the rollback
  and the run's trailer. In-repo they are ONE object (a test pins the identity). **AB-D23 is not
  asked under an external root** (`schema2.resolve`): one folder holds one record of each arc.
  Handed the wrong adapter the handoff mostly still COMMITS — rows XH1–XH9 pin each call.
- `arcs/lifecycle.Checkout(roots, register, project, store)` (step 3.4 slice B) — `st-arc`'s two
  adapters (`Checkout.of`: the same object in-repo, pinned; duplicated from slice A's
  `Repositories` on purpose — the classes differ, `ArcGit` against `SubprocessGit`). Branches,
  worktrees, the branch point, the current branch, whether a branch name is taken or unborn, and
  `last_handoff_head` ask the PROJECT; `is_committed`, the clean checks, stage / commit / unstage /
  restore and the reported commit ask the STORE. The project never gets a commit; a store commit
  rejected by a hook undoes the project's branch, switch and worktree too (one `_Undo` stack over
  both). `open_checkout` runs `check_usable_store` after a register that loads, and before
  reporting one that does not. **Whether refs hold arcs is ONE answer, `keys.refs_hold_arcs(roots)`**
  (= not `is_external`), and `st-arc` takes it in three places: `scan_arcs(…, on_refs=)` (from
  `Checkout.scan` and `check_new_arc`) reads the folder alone; `lifecycle._news_elsewhere`, the one
  place `bind` and `close` ask AB-D23, returns no news without calling `elsewhere.news_elsewhere`;
  and `bind` / `close` of an arc the store has not committed say that
  (`_uncommitted_in_the_store`), not "merge the branch that holds it".
  `elsewhere.records_on_refs` takes NO such flag — it had no caller.
  `keys.check_new_arc(key, name, *, register, roots, project, store)`: `roots` is the one input —
  it gives the ref scan its answer and decides how many repositories
  `key_prefixes_in_tracked_text` greps (in-repo the project alone, `store` not read; external
  both, each hit suffixed `(in the project)` / `(in the tracking store)`). As first built two
  inputs said that one fact (`on_refs`, and `store is project`), and a caller could write a
  `StoreError` or a doubled listing — both reproduced by the review. Under an external root the
  second `check_new_arc` in a new checkout still matters: it reads the branch point's PROJECT
  text. `resume/` asks the same function once per schema-2 summary (`resume/cli._build_context`)
  and carries the answer to its three readers — the scan (`arcviews._scan_and_refs(…, on_refs=)`),
  the choice of a ref for an open arc's entries (`arcviews._ref_holding_its_entries`) and the arc's
  ref lookup (`arcref.arc_on_a_ref`) — slice C, rows XR1–XR26; the default of
  `steps.Context.refs_hold_arcs` (`True`, the in-repo answer) is pinned by one test (row XR21).
  Rows XA1–XA45 (three retired) and XB1–XB28 (XB7
  retired into XA11: adopt's branch and unborn questions are one call,
  `_current_branch_with_a_commit`, which `bind` shares); SB24 is XB28's in-repo twin.
- `fileio.py` — the ONE read path and ONE write path (step 0.5): UTF-8 always, temp-and-rename
  writes (`<target>.st-tmp`). `console.py` — UTF-8 stdout/stderr. Two AST scans in
  `tests/test_fileio.py` fail on any file I/O, or subprocess decoding, in the platform encoding.
- `conflicts.py` (step 3.3) — top-level, because the handoff, `arcs/`, `resume/` and `store/init` all ask it.
  `owned_files(root, the register AS LOADED)` → `conflicted_copies` / `copies_beside` → `partition(copies,
  owners=, files=)`. `schema2.admit(payload, …)` is `resolve` plus this check: call `admit`, not `resolve`, where a
  handoff may run. What cannot be told raises `CopiesUnknown`: the handoff, `bind`, `close` and `--region` refuse,
  `start` and `adopt` warn, the summary goes on. A folder that cannot be listed shows no copy.
- `resume/` — `config.py` (resume.yaml schema) + `steps.py` (step kinds) + `cli.py`
  (`st-resume`). `resume.sh` is its shim.

Config shipped by the overlay in `files/`: `rotate-session-log.sh`, `handoff-harvest.sh`,
`resume.sh`, `resume.yaml`, `registry.yaml`, `session-handoff/SKILL.md`.

**Layering rule:** PyYAML is allowed *only* in the entrypoint glue (`register/registry_io`,
`resume/config`); the locator/applier/verifier/mechanics/orchestrator core stays stdlib-only.

Source / more detail: module docstrings; `ref:handoff-pipeline-design`;
`overlays/session-tracking/README.md`.
<!-- /ref:handoff-pipeline-map -->

---

<!-- ref:handoff-register -->
## The register — safety boundary *and* customization seam

`registry.yaml` is the per-repo source of truth mapping each handoff-owned region to a
file + locator + write mode. It does double duty:

- **Customization seam:** it is the *only* thing a consuming repo edits to change what
  the handoff writes. Ships via `manual_if_exists` (copy-once, then flag-on-update) —
  load-bearing yet per-repo, so neither silent overwrite nor silent skip is right.
- **Safety boundary:** every ref key *not* named in the register is content or an LTG
  anchor that the pipeline **must not touch**.

The pipeline only ever walks **payload → register**, never register → payload. A role
left in a target's register with no payload slot is therefore *operationally* inert — but
it is dead config that claims the handoff owns a region which may not exist. `--verify`'s
locator contract now reports such a role as `BROKEN`, and the retired
`header-previous-logs` was removed from all repos (session 111). Delete stale roles; the
payload→register direction is why deleting them is safe.

`handoff.py` resolves `repo_root` via `git rev-parse`, so the default register path is
correct without flags in installed repos.

Load-bearing contracts (register, payload schema, orchestration) stay Claude-authored;
leaf modules (mechanics, logging) are local-model-delegable.

Source / more detail: `files/registry.yaml`; `ref:handoff-pipeline-design`.
<!-- /ref:handoff-register -->

---

<!-- ref:handoff-invariants -->
## Invariants (the load-bearing rules)

Break any of these and the failure is silent or near-silent. Each was paid for once.

- **The nomodel fence.** The *applier* REFUSES `nomodel`; the *verifier* ACCEPTS it as
  `replace`. Consequence: a payload can never write header fields — only the script can.
  This is what will let an untrusted model drive the payload path in the deferred
  local-model Placer enhancement.
- **Newline-termination contract.** Applier and verifier share an implicit "content is
  newline-terminated" contract and must stay byte-identical. Normalize **once, upstream,
  at the seam** (`_normalize_block` in `_collect_edits`) — never inside the safety core.
  F4's invariants (out-of-region bytes + block-marker multiset) cannot see a missing
  newline before a present marker, so nothing downstream will catch it.
- **Append and prepend are ZERO-WIDTH insertions — in the verifier too.** The applier
  inserts at `region.end`. A verifier that reconstructs via
  `replace([start,end], region.interior + content)` uses a **stale interior snapshot**
  and silently loses any nested edit (e.g. a checkoff flip) applied earlier in the
  descending-sort loop. `_effective_range` collapses append→insertion-point and
  checkoff→3-byte range; reconstruction must agree with it.
- **Idempotency key is the commit-title suffix, never the session number.** After the
  first commit the header updates and `peek_session_number` returns N+1 — a false-miss
  on crash-recovery, which would double-apply. **The same key swallows a NEW schema-1 handoff
  whose title repeats a recent one:** a handoff subject among the last five commits ending in
  ` — <title>` makes the promote answer `committed`, exit 0, and write nothing — the stage has
  already deleted the payload, so the text survives only in the run's `input.md`. Reproduced
  2026-12-17 (4.2-1c, `.claude/local/session-arcs-phase3/reports/4.2-1-crosscheck.md` Part 3) —
  T-148. Schema 2 keys on a commit trailer (`schema2.committed_entry`), so it should not be
  affected — read from the code, not run.
- **Sort order is stable-descending for equal-start regions**, identically in applier and
  verifier reconstruction.
- **`log-entry` is excluded from `payload.blocks`** by `parse()`, or it double-applies.
- **The recovery path is strictly LESS powerful than the happy path.** `--amend` allows
  append + checkoff only; no prepend, no header write, no scalars required. The worst
  possible amend mistake is therefore a duplicate appended task.
- **Two safety layers on write:** in-memory verify-then-write, plus git-checkout
  rollback — both guarded by a clean-tree precondition on the tracking files.
  **The rollback restores HEAD, not the index (AB-D12):** `restore_head` =
  `checkout --no-overlay HEAD --` — the handoff stages its own edits before committing, so a plain
  `checkout --` "restored" the NEW content after a rejected commit (v11 shipped that way). Name
  `archive/` only while it holds a file (`orchestrator._holds_a_file`, asked of the disk; cloud
  review U1, 2026-12-24): rotation makes the folder first, and git does not know an empty one —
  `add` dies on it under letter-case magic, `checkout HEAD --` aborts the WHOLE restore. Known
  limit: only an ignored file (T-268). The precondition covers `archive/` too, which is what makes removing a part-way
  rotation's untracked leftover safe. A failing rollback is reported (`failed — NOT rolled back`).

Source / more detail: `.claude/archive/session-tracking-handoff-history.md`
(sessions 86, 89–90, 93); tests `test_verifier.py`, `test_orchestrator.py`,
`test_append_region_enclosing_checkoff_verifies`.
<!-- /ref:handoff-invariants -->

---

<!-- ref:handoff-payload-contract -->
## Payload contract — value-only

A payload is first-two-`---` frontmatter (`session_title` / `current_layer` /
`checkoffs`) plus `## role:` sections. **The author supplies values; the pipeline renders
all scaffold.**

`log-entry` is structured snake_case sub-slots, not a free block. The pipeline renders
the `## <date> - Session N: <title>` heading (from date + derived N + `session_title`)
and the `### Context / What Was Done / Decisions Made / Next / Gotchas` subheadings and
bullets. The orchestrator computes `header_values` once and renders the log entry with
the SAME `session_number`. The old free-block `log-entry` form is rejected with a
migration error (clean break at v6).

Field names are deliberately aligned with the deferred local-model Placer schema, which
will fill this same contract via structured output.

Wrapped bullets are continuation-joined by the parser (T-78) — a bullet may span lines.

**A role header may carry a base** (session-arcs step 1.5; ARC-D12, AB-D18), on ONE line:
`## role: <name> base: <hash>` — the hash `st-resume --region <name>` printed. The handoff refuses —
`payload_error`, "stale base", at stage and again at promote — when the region no longer hashes
to it: another session wrote it. Register schema 2 DEMANDS one on every replace block; schema 1
checks one when present. A base belongs only on a block that replaces. Anything else after the
role name is refused as a malformed header (it used to become the previous block's content).

The newline contract is double-guarded here: `render_log_entry` rstrips then re-adds one
`\n`, and `_normalize_block` still wraps. **So a region copied verbatim is not always left as it
was** (4.2-1, 2026-12-17, cross-checked): nothing compares a block with the region it replaces —
`_require_fresh_base` checks the FILE against the header's base — and the normalization changes an
EMPTY interior (every block the starter creates), text glued to its closing marker and a `field`
replace role; the parser's `splitlines` turns FF, VT, U+0085 and U+2028/9 into line breaks; the
payload's LAST block is parsed one newline short (two `splitlines` passes) and only the
normalization restores it. Measured exact: the block AS PARSED hashes to its own base for every
untouched region not last in the payload (355 of 355). The base is over LF text, so it is blind to
CR: a handoff that edits a CRLF tracking file rewrites it whole in LF.

Source / more detail: `payload.py`; `files/session-handoff/SKILL.md`;
`ref:handoff-placer-enhancement`.
<!-- /ref:handoff-payload-contract -->

---

<!-- ref:handoff-cli-surface -->
## CLI surface and failure taxonomy

Stage / promote, not dry-run / apply:

- **`--payload <file>` (stage):** validate → ingest (copy into the run dir) → locate +
  apply + verify in memory → emit a JSON handle. The run dir stays `-pending`. The
  original payload is unlinked **last**, on success only — a failed or crashed stage
  never consumes the author's file.
- **`--id <handle>` (promote):** find the `-pending` run → idempotency check → apply →
  commit → rename the dir `-success` / `-failed`. Everything is recomputed from current
  files; no cached edits.
- **`--amend`:** attaches to the last *committed* session N (derived, never typed).
  Commit suffix `— amend`. Mode persisted in a `<run_dir>/mode` sidecar.
- **`--abort <handle>`:** renames `-pending` → `-aborted`. **Never `rm` a run dir by
  hand** — that is exactly the ad-hoc gesture this verb exists to replace.

The run-dir status suffix (`-pending` / `-success` / `-failed` / `-aborted`) *is* the
state machine. There is no `--dry-run`.

**Every failure message must answer three questions:** WHERE (file + role, as
`role(target)@file:line`), WHOSE FAULT, and WHAT (a diff or specifics). Whose-fault is
mechanized as a `kind` attribute on exceptions, surfaced as the CLI's exit status:

| status | meaning | what the author does |
|---|---|---|
| `payload_error` | the payload is wrong | fix the payload, re-stage |
| `internal_tool_bug` | the pipeline is wrong | file a report with `input.md` — never re-author |

Validation errors state *why* ("required because this run bumps the Current Session
header"). The overlap error is prefixed "two payload edits target overlapping bytes:" so
the reader immediately knows it is author-fixable.

Source / more detail: `handoff.py`, `orchestrator.py`;
`overlays/session-tracking/README.md`.
<!-- /ref:handoff-cli-surface -->

---

<!-- ref:handoff-storage-topology -->
## Storage topology — latest-only log + slugged archive

`session-log.md` holds **exactly one entry**: the newest. Rotation runs in-process
(`handoff/rotation.py`, called by `mechanics.rotate` since session-arcs step 0.2 — the shipped
`rotate-session-log.sh` is the same behaviour for a manual run) with `--keep 1` and archives each spilled entry into its own file:

```
session-log-<date>-s<N>-<slug>.md      slug = lowercased, alnum→hyphen, ≤40 chars
                                       fallback: sNN
```

**The archive directory and its self-identifying filenames ARE the index.** There is no
`Previous logs:` pointer line and no `header-previous-logs` role — a single growing file
plus a giant pointer line was the bloat being removed. The naming mirrors `/export`, so
archived entries pair with exported transcripts.

`handoff-harvest.sh` seeds `what_was_done` deterministically:
`git log <newest chore(session-handoff): session >..HEAD --format=%s` (fallback: last 20
+ a stderr note). Zero model, zero re-read. The commit-boundary grep is tightened to
`^chore(session-handoff): session ` — a looser pattern matches unrelated commits.

**Why this shape:** the handoff runs at the worst possible moment — context near-full,
end of session, possibly on a weaker model, possibly against a usage-limit cliff.
Value-only payloads + harvest move authoring cost off the main window; latest-only keeps
the resident file small.

Source / more detail: `rotate-session-log.sh`, `handoff-harvest.sh`;
`.claude/archive/session-tracking-handoff-history.md` (session 90).
<!-- /ref:handoff-storage-topology -->

---

<!-- ref:session-tracking-distribution -->
## Distribution — one shared engine, per-repo seams

**Since v11 (R-D9): code ships as a package, config ships as an overlay.**

The pipeline is the `session-tracking` Python package (`overlays/session-tracking/`,
`src/sessiontracking/`), installed with `uv tool install --editable
overlays/session-tracking`, exposing the console entry point `st-handoff`. The
`always_user_files:` manifest key — which copied ten `.py` modules into
`~/.claude/tools/handoff/`, a hand-rolled package manager — **is gone**.

Package layout: `register/` (primitive: `registry_io` + `locator`) with `handoff/` and
`resume/` as products above it. Products depend on the primitive, never on each other
(`ref:model-registry-library-decision`). Sharing `locate()` is the point: read and write
cannot disagree about where a region begins.

`registry_io.load_register` validates the register's `version:` key against
`SUPPORTED_REGISTER_SCHEMAS` (1 and 2, since session-arcs step 1.2) and refuses an unrecognised
one (exit 2); `version:` must be an INTEGER (`version: true` loaded as schema 1, since `True == 1`).
An *absent* version is treated as schema 1 — absence cannot prove incompatibility. **Parsing is
not running:** each caller passes the schemas it can RUN (`schemas=`, default `(1,)`), so a
schema-2 register is refused at load by every consumer that loads through `load_register` —
st-handoff, st-resume and the installer's `--verify`, enumerated by what parses `registry.yaml`
(the persona registry shares the filename) — instead of joined to the project root. NOT by the
legacy `~/.claude/tools/handoff/` copy (`run-handoff.sh`'s third fallback): its loader checks no
`version:` at all, and it runs only when `st-handoff` is not on PATH (resume would otherwise read
a project-root `context.md` silently). Four version facts, do not conflate: package `--version`
(machine-global), `registry.yaml: version:` (per-file schema contract), CLAUDE.md
`<!-- overlay:session-tracking vN -->` (per-repo config generation), and the schemas a COMMAND runs.

The overlay still installs at two levels:

- **Shim + SKILL.md → follow `--install-level`** (default `user` → `~/.claude/`;
  `project` → per-repo `.claude/`). Project-level copies SHADOW the global. `user_files` is
  NOT skip-if-present: an install overwrites a differing copy at the level it installs to and
  leaves a `.bak` (`lib/actions.py::_copy_file`; measured 2026-12-16 and 2026-12-23).
- **Register → `manual_if_exists`** (see the register section).
- **`resume.sh` → `customizable:`** (v10, T-61): the overlay owns the file *except* named
  `overlay-keep:<name>` regions, which are repo-owned. Region content installed on disk
  is never overwritten; the shipped default is a **first-install seed only**. Currently
  one region: `reading-guide` (§2b).

`run-handoff.sh` is a thin shim and the stable per-repo seam — migrating the engine changes
only this file.

**Every repo invokes it identically**: no `--registry`, because the engine resolves the register
itself (`roots.resolve_roots`: the settings, then `.tracking/`, then `.claude/`). The home repo holds a register copy like
any consumer; the overlay source is the authoring/distribution copy, and `manual_if_exists` +
T-54's `SAME`/`TODO` signal keep the two honest. `--registry` survives for the genuine case of
a register living elsewhere, and still bypasses the shim's registry-file guard.

It resolves the engine in order:

1. `st-handoff` on `PATH` — the installed package. Preferred.
2. a sibling `src/sessiontracking` — the overlay source checkout, so the dev home repo
   tests against source without installing.
3. `~/.claude/tools/handoff/handoff.py` — **legacy** flat-module copy. Transitional, kept
   only until every consumer repo has the package. Delete after migration.

In an uninstalled repo the guard makes the shim `exit 0` — user-level hooks stay safe.

`SKILL.md` installs via `user_files`, which refreshes a differing copy and leaves a `.bak`; a
user-level install never touches a project-level copy, so that one SHADOWS the
global one and silently stops receiving updates. llm carried such a shadow, three overlay
versions stale: it documented a `stage_failed` status the CLI never emits and omitted the
`payload_error` / `internal_tool_bug` triage entirely. Removed (session 111). Do not create a
project-level SKILL copy unless the repo genuinely needs a different skill.

Option D (pip editable) is **adopted** as of v11; `docs/findings/overlay-distribution-options.md`
deferred it as "no immediate benefit, adopt when H becomes concrete" — the real trigger
turned out to be *a second consumer needing the primitive*. Publish-escalation trigger,
adopted verbatim from the LTG split: flip from editable path install to a published package
only when (a) working from a machine without this checkout, or (b) the first external
adopter appears. G/H remain long-term targets.

**Where the rules paragraph and the skills are read is not one answer** (step 4.3's measurement, 2026-12-23: Codex run with
`codex debug prompt-input`, twice by one agent and rebuilt by a second; Claude Code READ from `install/reads.py` and the saved
pages, never run). In-repo at user level — `--level`'s default — the paragraph is in the project's rules file and the skills at
home: in every other folder of that home the skills are listed WITHOUT the paragraph, and a clone under another home gets the
paragraph and neither skill. In-repo at project level both travel together. Zero-footprint: both, in every folder of the home,
tracked or not; an in-repo project of such a home reads the paragraph twice. Installed for `codex` alone, Claude Code reads the
paragraph through `AGENTS.md` and has no skill (read). A branch from before the install and the store's OWN folder answer "not
tracked" though the project is tracked. Ruled 2026-12-23 (AB-D41 (2)): a sentence a reader needs where a project
is not tracked belongs in the SKILL's text, not only in the paragraph — the handoff skill has it now, as the resume skill had. (`.claude/local/session-arcs-phase3/reports/4.3-0-run-report.md` § 2, `4.3-0-crosscheck.md` § 2.1, § 2.10.)

Source / more detail: `manifest.yaml`; `docs/plans/overlay-customizable-regions.md`;
`overlays/session-tracking/README.md`.
<!-- /ref:session-tracking-distribution -->

---

<!-- ref:session-tracking-hazards -->
## Operational hazards

- **A closed (or re-bound) arc's OLD branch or worktree still says `status: open`, bound there.**
  Since AB-D23 (2026-12-07) its HANDOFF is refused (`arc_error`, stage and promote, `--amend` too):
  `schema2.resolve` reads every local branch and remote-tracking ref with `st-arc`'s reader —
  never fetched, so a close pushed from another clone counts only after `git fetch` — and refuses
  when a record of the arc there differs in `status` or `branch` and its last change is not in
  HEAD's history. Still open: **`st-arc close` on that stale branch succeeds** (its own record says
  it is the bound branch), moving tasks the default branch already moved or checked off — the
  merge back conflicts in three files (probed, not fixed); a branch cut BEFORE a rebase or squash
  of the arc's branch keeps a record whose last change HEAD never gets, so after a later `bind`
  every handoff is refused naming it until it is deleted (probed, not fixed).

- **Reinstall blast radius (shared engine, per-repo writes).** Running the installer with
  `--target <llm-repo> --install-level user` to "just refresh the engine" ALSO reconciles
  *project-level* files against overlay source. It has tried to overwrite llm's local
  `resume.sh` and to drop a stray `.claude/handoff/registry.yaml`. **Always `--dry-run`
  and diff-review the project-side writes before any engine refresh.**
- **Propagation must be byte-verified.** Targets ship no tests, so `cmp` against source
  per `files:` entry is the only safety net. A partial v4 propagation once left expenses
  running a stale `verifier.py` — they hit an already-fixed bug on the most common payload
  shape. Installer `--verify` mode (T-58) now automates this; run it.
- **The `customizable:` decision-3 clobber.** If a repo has customized a region but the
  installed file carries **no `overlay-keep` markers**, the installer resets that region to
  the overlay default. Since T-80a (session 111) the signal discriminates: `INFO … reset is
  a no-op` when the overlay default is already present verbatim (**proven safe**, silent),
  `WARN-CLOBBER` otherwise. Polarity is deliberate — silence only on proof of safety;
  `WARN-CLOBBER` means "cannot prove safe", not "will destroy". Pre-wrap a variant in
  markers before installing. career-search's "What to read first" §2b variant is the live
  instance. Do **not** trust the pre-T-80a blanket `WARN` described in older notes.
- **The installer records nothing about what it installed.** Both T-54 and T-80a are
  downstream of this: with no baseline, `manual_if_exists` cannot tell "source changed since
  you reconciled" from "this file legitimately differs" (expenses/career-search registers
  flag on *every* install, correctly but uselessly), and `customizable:` cannot locate a
  region in an unmarked file. A recorded source hash — or a package manager — closes both.
- **`--verify` asks a different question per kind of ownership (T-82, session 111).**
  Overlay-owned `files:` → byte-diff, `DIFF` gates (real drift). `merge_sections:` →
  version marker, `DIFF` gates (behind). User-managed `templates:` / `manual_if_exists:` →
  byte-diff is **meaningless** (a session log diverges from its template immediately; a
  per-repo register diverges by design), so they record non-gating `EXPECTED`. What
  protects them is the **locator contract**: `verify_locators:` loads the repo's register
  and asserts every role resolves. Gating follows `used_by` — a *write* role that cannot
  resolve is `BROKEN` (the handoff will fail); a *read-only* role is `ABSENT` (resume
  prints its fallback). Before T-82 the gate fired on every repo always, so nobody read
  it — which is how a `tasks-append` role pointing at a nonexistent block survived.
  Exits 0 on all five repos as of session 111.
- **Only the marked regions are repo-owned.** Divergence in a `customizable:` file
  *outside* a keep-region will be overwritten, by design. Decide per case whether it
  should have been a keep-region (widen the manifest) or is stale (let it go).
- **Scripted handoffs less than a second apart tie.** An entry's `written` is cut to the SECOND
  (`handoff/schema2.py`, `_to_the_second`; the clock is a function parameter, not settable from
  the command line) and `recent_sessions` sorts on it alone. A script that seeds several entries
  in a row — step 5.2's migration — must wait past the previous promote's second and read the
  entries back, as `tests/split_dryrun.py` does (`Scratch.hand_off`,
  `_require_ascending_timestamps`); it refuses the run when two tie (2026-12-09).
- **Which engine a launcher imports can be MEASURED, not assumed:** `PYTHONVERBOSE=1 st-resume
  --help` prints the path of the `sessiontracking/__init__.py` it imported on stderr
  (`split_dryrun.engine_imported`). Use it wherever a run must "print the copy it imported".
  Where a launcher on PATH is forbidden (a replay, a review on a snapshot), ask without one:
  `PYTHONPATH=<src> python3 -c "import sessiontracking; print(sessiontracking.__file__)"` in the
  arm's own environment and working folder — as a SEPARATE run, since `PYTHONVERBOSE` on a compared
  run puts arm-specific paths into the stderr being compared.
- **A test of a "refuse to write inside X" guard must remove, in `finally`, what a drifted run
  would create.** Under mutation the guard is gone and the run really writes there: a mutation of
  the split dry run's this-repository check built a scratch repository inside llm's `tests/`
  folder, and four unrelated mutation rows read red until it was removed (2026-12-09).
- **A mutation that deletes the `if` of an if/elif chain is a SyntaxError, and the table reads it
  as "all green"** — a collection error is not a FAILED line. Replace the condition with `False`
  instead (row XH18's first run, step 3.4).
- **When the X is OUTSIDE the repository, watch it instead of cleaning it** (step 3.1; the user's
  rule of 2026-12-09: delete nothing). `tests/test_tracking_init.py` redirects `HOME` and
  `LOCALAPPDATA` into `tmp_path`, and an autouse fixture compares the REAL
  `~/.local/share/session-tracking` before and after each test, failing with the path and removing
  nothing. **That fixture asserts in teardown, which pytest reports as an ERROR — and the mutation
  tool reads only FAILED lines**, so a mutated run that wrote there is not caught by its row: after
  a table run, look at the folder directly. (The two rules pull apart for a guard on a folder
  INSIDE the repository — the bullet above removes what a drifted run made; the user has not ruled
  on that case.)
- **"Changes nothing" must be asked of git, not only of the disk** (step 3.4 slice B, found by an
  independent review). A refusal verdict that compared the store's FILES stayed green when a
  mutated `start` made a stray commit in the store before refusing: a commit, a branch or a staged
  file changes no file in the work tree. `tests/test_arc_external.py` `World.store_state()`
  compares the files AND FOLDERS on disk (git never shows an empty folder — one left by a dropped
  undo made a retried `start` refused "already taken") AND git's HEAD, refs, checked-out branch,
  status and both diffs — judged by exit code (the branch by `symbolic-ref -q`, whose exit 1 on a
  detached store is an answer), with `None` for the git half when git cannot read the folder (git
  data gone), so the helper FAILS and never ERRORS. The success verdict says the same of a commit:
  the store on the branch it was on, that branch alone moved, to the reported commit; and "the
  project got no file" is asked in EVERY worktree of the project. A second review found each of
  those four blind spots by mutation, after the first had found the files-only one: a verdict's
  NAME is a claim, and each claim wants its own control. Rows XB14 and XB18–XB22.
- **"Nothing was written" lists the clone's git FOLDER too** (step 3.4 slice C, review finding B1).
  Under an external root the engine's own run directories are in `<git-common-dir>/session-tracking/`
  (AB-D25 (2)), and no git answer (`log`, `for-each-ref`, `status`, `diff`) shows a new folder there
  or a `git config` key. `tests/test_resume_external.py`'s `World.project_state` holds the NAMES
  under `git rev-parse --git-common-dir` and the bytes of its `config`, and `store_state` the names
  BESIDE an external store (rows XR24–XR26). Still blind: a key in the STORE's own git config (its
  git data under the redirected home); `tests/test_arc_external.py` has the whole gap (T-187).
- **A forced-answer control reaches only the readers BEFORE the first crash** (slice C, B2): "refs
  hold arcs" forced under an external root raises in the scan, so `arcviews._state` and
  `_ref_holding_its_entries` were never reached, and a second, path-derived answer there survived
  29 of 29 tests. A carried decision wants its control in BOTH directions — the mirror forces "no
  ref holds an arc" in an IN-REPO world, where nothing crashes (rows XR19, XR20). The same family: a
  spy that replaces ONE imported name pins that name only (to say "nothing of this kind is read",
  patch the adapter class in the module under test), and a spy on `cli.refs_hold_arcs` counts
  `cli`'s calls only.
- **A default can be a mutant no test sees** (slice C, C1): `Context(refs_hold_arcs=True)` flipped to
  `False` left the whole suite green — every production caller passed the keyword. To show a
  default's value matters, build the object WITHOUT the keyword in a world where the two answers
  differ (row XR21). An assignment that changes nothing observable (`ctx.loaded_register = register`:
  `instantiate` keeps the layout) is an EQUIVALENT mutant, not a gap — mutate it to `None` before
  calling the line untested.
- **"Red against the previous engine" is a partition, not a count** (slice C): the tests that force
  the old crash, the in-repo controls and the characterization tests are GREEN there by design — 16
  red and 18 green of 34, each for a stated reason. And one summary's memo hides the second reader:
  with no arc named the `arcs` step fills `Context.memo` and `recent_sessions` reads it, so a drift
  in the second view's own scan shows only in an ARC's summary (the list is skipped there) or with
  that view alone in resume.yaml (rows XR5, XR9).
- **A worked example's literal ends up in the code** (slice C): asked for the phrase said of an
  arc's branch with five examples that all used `origin/main`, the local coder returned
  `"merged into origin/main"` as a constant — and no test or row would have gone red, because no
  fixture has another default branch (T-188). Give examples that DIFFER in the part that must be
  computed.
- **A replay's "identical" and "unchanged" are only as wide as what it hashes and what its world
  produces** (the step 3.4 replay tools, 2026-12-10). Hashing the work tree with `.git` pruned let
  an arm that wrote `.git/session-tracking/handoff-runs/x`, a hook, or a file under the redirected
  HOME pass as "world unchanged": hash the whole world, leave out only `.git/index` and
  `.git/worktrees/*/index` (a read-only git command may rewrite them), and ask git for
  `ls-files --stage` AND `ls-files -v` in each checkout (`--stage` omits the assume-unchanged and
  skip-worktree bits). Run the arms from an EMPTY folder that is itself hashed. Judge each arm
  before comparing: two tracebacks, or two "No module named …", compare equal byte for byte — and
  equal SIZES prove nothing. An arm imports from its working folder first (`python3 -m` puts the
  cwd before `PYTHONPATH`): check that the `sessiontracking/__init__.py` it imported, RESOLVED, lies
  under its own src, and that the two arms imported DIFFERENT packages.
- **A census of string literals measures string reach, not behaviour reach** (same tools, check
  round 2): with every message of `resume/{arcviews,arcref,arcwhere,region}.py` in the captures,
  four one-line engine changes still passed 23× IDENTICAL — a precedence rule (`local or own`), a
  cap (`entries[:count]`, 4 entries against count 5), an empty source (no session outside an arc)
  and a locator kind the register lacked (`field`). For each choice the code makes, the world needs
  the state where the choice MATTERS: both candidates present, more items than the cap, each source
  non-empty. States one checkout cannot hold at once (a detached HEAD, committed-unreadable
  records) go in LINKED WORK TREES of the same repository; build the unreadable-record branch LAST —
  `st-arc start` refuses while any ref holds an unreadable `arc.yaml`.
- **"External" is asked of ONE work tree** (slice C review, A3; T-185): `Roots.is_external` is true
  whenever the root resolves outside THIS work tree, so an in-repo root configured by an absolute
  path reads as external from every linked work tree — although every branch carries the arcs.
  `st-handoff` and `st-arc` refuse that root (`check_usable_store`); `st-resume` refuses it too
  since step 3.2 (`StoreFinding.in_another_work_tree`). **A case on a "not this slice" list is excused only while
  it fails the SAME way:** the previous engine crashed there, the slice made it answer. Run both
  engines before calling a finding the slice's — and before excusing one.
- **`check_usable_store`'s ORDER is load-bearing, and its questions are not safe asked alone**
  (step 3.2's measurement, 2026-12-11; each question run by itself in 20 scratch worlds).
  `_another_work_tree_reason` refuses the root of the work tree it is asked FROM — it does not
  exclude the current one — so only the `is_external` guard ahead of it keeps a configured in-repo
  root usable. T-185's root classifies `FOREIGN`: a classification asked first would word it "not a
  tracking store" and advise `init` on the project's own folder. `_foreign_git_data_reason` and
  `_branch_reason` RAISE on a root that is absent or a file (`subprocess` `cwd`), so the
  classification stays ahead of them; and `_foreign_git_data_reason` answers `None` when git cannot
  answer (exit 128, the git data gone or broken) — "its own git data" and "could not be asked" are
  one answer there, and in a store whose data git will not take `_branch_reason` is the only
  question that notices. **A second caller asks the CHAIN, never one of its questions** — since
  step 3.2 the chain is `store_finding`.
- **A drift of the shared store chain reddens `test_resume_store_check.py`'s in-repo worlds in their
  BUILDER** (step 3.2, row XU11): they make their arcs with the real `st-arc`, which asks the same
  chain, so the row reads red without `st-resume` being the one that failed. `XH22`
  (`test_store_usable.py`) is the direct pin; the in-repo replay and probe row 8c pin `st-resume`.
- **A path the user can spell is compared by IDENTITY, never by spelling (T-190, 2026-12-11)** —
  `roots.same_folder` / `roots.relative_parts` (`(st_dev, st_ino)` of the nearest existing folder;
  the absent tail by spelling), and every command's project is `roots.work_tree_top` of its
  `--repo-root` or cwd. Measured before the build: identity at the root checks ALONE turned the
  letter-case doors' warnings into tracebacks, because `gitio._pathspecs` and harvest still compared
  spellings — those comparisons must change TOGETHER; and identity cannot fix a subdirectory (it is
  another folder) — only normalizing the project does. Never add a `resolve() ==`, `relative_to`
  or `.parents` comparison of such a path.
- **Identity decides WHERE a path lies; git still needs the part below the root as GIT'S INDEX spells it**
  (T-190's review, 2026-12-12; git 2.34.1 on drvfs, `core.ignorecase=true`). *This bullet said "as the DISK
  spells it" until it was measured the same day, before anything was built (AB-D29;
  `.claude/local/session-arcs-phase3/tools/git-spelling-probe.sh`): for a TRACKED file only the index's
  spelling works — `status`, `add`, `commit --`, `checkout HEAD --`, `log --` and `HEAD:<path>` alike —
  whatever the disk says; with the index at `.claude` and the folder re-cased on disk to `.Claude`, the
  disk's spelling is silent and the default root is right today. Where git holds nothing of a folder,
  a plain `git add` of that ONE path records the GIVEN spelling (under letter-case magic it records the
  disk's; beside another pathspec the given spelling can stage nothing — the next bullet). Ruled: on a disk that
  ignores letter case the adapter always asks git, once (`git ls-files`, 10–15 ms).* With `.claude/x` dirty,
  `git status -- .CLAUDE/x` prints nothing with exit 0 and `git add -- .CLAUDE/x` is a silent no-op, so a
  clean check through a re-spelled pathspec passes VACUOUSLY and the commit lacks the file.
  `relative_parts` returns the caller's spelling — FIXED 2026-12-14 at the adapter (T-194, AB-D31: the next two bullets). The tests re-spelled only the
  folders ABOVE the project, which is why 17 of 17 rows were caught and the defect was not.
- **git matches a pathspec by ITS letters and names an UNTRACKED file by the DISK's — no one spelling serves
  every call** (T-194's multi-path probe, 2026-12-13; git 2.34.1, drvfs; seven worlds, three runs equal, one of
  them the main session's: `.claude/local/session-arcs-phase3/tools/git-multipath-probe.sh`, report
  `reports/T-194-multipath-probe-report.md`). The rule of the bullet above — the index's spelling — was measured
  with ONE pathspec per call, where the walk starts inside the folder and finds a new file anyway. With index
  `.claude/Sessions`, disk `.claude/sessions`: `status -- .claude/context.md .claude/Sessions/002-two.md` does
  not list the new file and `add` does not stage it (exit 0, silent); the disk's spelling misses the TRACKED
  file instead. After `add`, the index holds a new file under the folder spelling IT holds, else the disk's —
  never the handed one where they differ — so `commit --` and `checkout --no-overlay HEAD --` handed the add's
  spelling fail (rc 1) and `rm --cached --ignore-unmatch` is a silent no-op. A folder handed under both
  spellings is right for `status` and `add` and aborts `commit` (ONE pathspec git does not know aborts it all).
  **`:(top,icase,literal)<path>`, in any spelling, with `--no-literal-pathspecs` before the subcommand, was
  right in every measured cell** (status, add, commit, checkout, rm, log) and needs no listing of the index;
  without `--no-literal-pathspecs` an inherited `GIT_LITERAL_PATHSPECS=1` makes the magic silent with exit 0.
  `ls-tree` refuses `icase` (rc 128) and `cat-file` takes no pathspec: a `<ref>:<path>` found both a ref that
  kept the given spelling and the checked-out one only when asked under the index's AND the given spelling in
  one call. Not measured: a disk that tells letter case apart (there the magic would match two files).
  **Ruled 2026-12-13 (AB-D31): that pathspec for every pathspec call, both spellings for a read on
  a ref.** Measured after the ruling (`tools/git-multipath-extra-probe.sh`, two runs equal): Git for Windows
  2.55.0 agrees with git 2.34.1 in every cell asked; **the magic folds ASCII letters only** — a held `é.md`
  given as `É.md`, one file on this disk, is silently missed on both; **the root must stay `.`** — the magic
  alone equals `.`, the magic followed by `.` lists NOTHING with exit 0; one FILE the index holds under two
  spellings is listed twice by `status` while `add` and `commit` take one. **Measure a spelling rule with MULTI-path calls, and through commit and undo — not status and add
  alone.**
- **What was built on that measurement (T-194, landed 2026-12-14; AB-D31)** — `gitio.pathspec_for` and
  `SubprocessGit._pathspec_call` are THE pathspec, `spellings_on_a_ref` THE spellings of a ref read (given, then the
  index's; one `cat-file`), `keys.arc_name_as_its_folder_spells` THE arc's name once its folder is known (it keeps
  the disk's name only for a FOLDER; `gitio.name_on_disk` answers for any entry, because it spells path parts).
  **A ref read that FINDS a spelling hands it on:** `subfolders` returns `(ref, path)` under the spelling THAT ref
  holds and `keys.scan_arcs` reads `<ref>:<path>/arc.yaml` below it — a test world for it needs an arc on a ref that
  holds ONLY the index's spelling, not in the working tree. **A failed pathspec call's message echoes git's argv**,
  so on a case-ignoring disk it prints the magic — the one printed sentence the rule moves (ruled: kept).
  `st-arc start`'s second listing of the index is a NEW adapter's (`lifecycle._branch_point_checkout`), not the
  switch's forget; and git's switch re-creates a folder it emptied in the new index's spelling, so after a switch
  the disk follows the index. `bind` and `close` look the name up in `lifecycle._open_checkout_for`, where the roots
  and the register are in hand: looked up in `arcs/cli` it cost one `git config` more on every disk.
- **`git add` folds the case of a folder the index holds (`core.ignorecase`); `status`, `checkout`, `commit --`
  and `rm --cached` do not** (the same probe, and review C of T-194). A test whose only verdict is "add staged
  it right" can be green on an engine that hands git the wrong spelling: read `status`, the commit or the
  rollback too.
- **An input made uniform at the boundary hides everything behind it from a test that varies that input**
  (T-194's fix round, 2026-12-14). Once an arc's name is spelled as its folder before any path is built, the
  door that types `ALPHA` for `alpha` no longer reaches git's spelling rules at all: three mutation rows on the
  pathspec stopped reddening it. Pin what lies behind the boundary where it is still reachable — at the
  adapter, or through an input the boundary does not touch (the index and the disk disagreeing).
  **And a reader whose miss reads as a legitimate answer needs a state where the answer FLIPS:** a `git log`
  on another ref that finds nothing looks like "news" (AB-D23), which the refusal already says — it was pinned
  only by a `-s ours` merge and a re-spelled leftover, where the missed log turns a refusal into a commit.
- **A cache's "not asked again" rule shows only as a COST** (review C of T-194, 2026-12-13). After `git add`
  the index already holds the staged spelling, so asking it again gives the same answer and a rollback test
  cannot fail for a needless forget. Pin such a rule by COUNTING the processes across the whole sequence
  (stage → commit → undo), not by the rollback's result. **The same holds for a rule whose only observable is
  a MESSAGE** (second review, 2026-12-14): "both spellings in ONE process" and "a failed step echoes git's real
  arguments" stayed green under their drifts until the process list, or the message, was asserted WHOLE.
- **A mutation row can lose its catcher, or its meaning, without going stale** (two in one day, 2026-12-12).
  XR25's mutation called `subprocess.run`; T-190 took the import out of the mutated file, so the row became a
  NameError that reddened every test reaching the line — its anchor still matched, and only the WHOLE table said
  so, a day later. XU25 lost its catcher when the wording slice folded git's two lines UPSTREAM of the guard the
  row removes. So: a mutation's replacement text must import what it calls; after moving a transformation, run
  every row that mutates the OLD place; and "only the rows touched" is not a substitute for the whole table.
  A row's REPLACEMENT column can also inline code a slice changes (XU21, T-175): grep BOTH columns for every
  function whose words moved.
  **And a row's red SET can change with its anchor intact** (T-194, 2026-12-14): TI14 gained two tests when
  harvest stopped asking git for the top a second time, CF56 lost two when an arc's name became its folder's
  before the context is built — both older rows over files no builder was asked to run, both found only by the
  whole table. Re-derive such a row with the reason in a comment beside it, and re-run it alone.
- **"The command changed nothing" must be asked of git, not only of the disk** (T-190's review B2; T-196,
  2026-12-12): a staged deletion or `assume-unchanged` leaves every file, ref and config as it was.
  `tests/test_project_identity.py`'s `World.state()` therefore also records `git ls-files --stage` and
  `git ls-files -v` of every work tree of the clone and of an external store (entries `git index of
  <folder>`). The index FILES stay out of the disk listing (a read-only git command may rewrite one) —
  except a store's own (`<data>.git/index`: its folder is not called `.git`), which the listing holds.
  `tests/test_arc_external.py`'s own "nothing changed" still lacks this (T-187).
- **`git rev-parse --show-toplevel` answers `GIT_WORK_TREE`, not the folder it runs in** (same review):
  git 2.34's `rebase --exec` exports `GIT_DIR` and `GIT_WORK_TREE`, so the top of a path the user NAMED
  must never be asked with the inherited environment. Since T-177 (2026-12-12) every process the engine
  starts runs with `gitenv.git_environment()`. Git lists its repository-bound variables itself
  (`git rev-parse --local-env-vars`): each is in the module's removed list or its kept list, with the reason.
  **The command's own answer cannot show this defect** — `committed`, exit 0, on both engines; only asking
  each repository what it holds does. Which variable answers what: `--show-toplevel` follows
  `GIT_WORK_TREE` only, `--absolute-git-dir` `GIT_DIR` only, `ls-files` `GIT_DIR` and `GIT_INDEX_FILE` (measured).
- **`Path.absolute()` keeps `..`**: `work_tree_top("..")` is `<cwd>/..`, and whatever takes the project's
  `.name` or `.parent` (`lifecycle.worktree_path`) sees `..` (T-195). And `.strip()` on a path git prints
  eats a folder name's own trailing space: remove one newline.
- **Whether git tracks a file cannot be asked by its name alone on a case-insensitive disk** (step 3.3; git
  2.34.1, measured over three spellings of five files). `ls-files -- <name>` calls a tracked file untracked when its
  letter case changed; `--others` is worse: under a folder spelled otherwise it MISSES a file that IS untracked.
  Right in every cell: ask for the names without regard to case from the repository's top
  (`:(top,icase,glob)**/<name>` — even under `icase` git matches the folder it runs in by case) and compare by
  `lstat`. `GIT_LITERAL_PATHSPECS` in the shell silently empties such a pathspec: pass `--no-literal-pathspecs`.
- **A disk question inside a loop over pairs is felt on drvfs, and no correctness test says so** (step 3.3): the
  same lookup was right in every cell and took `st-resume` from 0.8 s to 2.1 s with 20 arcs. Count the lookups in
  a test; do not time them.
- **A check that looks in MORE folders than its command did can stop it with nothing wrong** (step 3.3): an
  unlistable folder of another arc refused every handoff, and 60 of 60 rows said nothing. Run the previous engine
  in that state first, then the new one.
- **On drvfs two capture files whose names differ only in case are ONE file** — a reviewer's `sub` and
  `SUB` captures overwrote each other and the comparison was void (2026-12-12).
- **`pytest --basetemp F` empties F first** (pytest 9.0.2, `getbasetemp` calls `rm_rf`): never point it at
  a folder that holds anything.
- **A docstring-only change is shown by comparing code objects** — `compile(text, name, "exec",
  optimize=2)` of the file as found and as changed, compared with `marshal.dumps`. Keep the line
  count: line numbers are in the code object, so a line added above a function reads as a code
  change (slice C: `arcs/keys.py`, `resume/region.py`).
- **A row's stray git step can be refused by the fixture it runs in** (step 3.4 slice B): XB14's
  stray `git commit` before an in-place start was rejected by the store's own rejecting
  `pre-commit` hook in two undo tests, which then died on `KeyError: 'rolled_back'` — red, in the
  predicted set, for a cause the row did not claim. The table compares sets, so it passed. A stray
  step in a mutation passes `--no-verify` (or whatever the fixtures install), and a red member is
  read for WHY once.
- **`git switch --orphan` and `git checkout --orphan` are different states for `st-arc`**
  (2026-12-10): `switch` empties the work tree, so in-repo there is no register (`File not
  found`); `checkout` keeps the files, the register loads, and the command reaches its own checks
  — in-repo `bind` there answered `arc_error` ("not committed") until step 3.4 slice B and
  `branch_error` ("has no commit yet") since. Under an external root the register is in the store,
  so BOTH reach the checks. A test of "unborn" says which one it means.
- **Renaming an adapter field or a call's arguments re-anchors rows in TWO columns** (step 3.4
  slice B): `Checkout.git` → `project` / `store` made 27 rows STALE (the anchor), and three more
  (SB10, SE6, MO9) named the old field in their REPLACEMENT — still matching, but the mutated code
  would raise `AttributeError` and redden more than predicted. After a rename grep both columns of
  every row targeting the file; a staleness scan sees only the first.
- **45/45 mutation rows said nothing about eight defects a reviewer then found** (step 3.4 slice B,
  2026-12-10). A row proves that ONE written drift is caught by the predicted tests; it cannot say
  a sentence is false, a verdict is blind, or a call has no row at all. The review that found them
  was told not to read the builder's report and had to REPRODUCE each claim in a scratch copy
  (break the behaviour, run the test). Keep both: the table for drift, an unanchored reviewer
  for what nobody wrote a row about.
- **`git init --separate-git-dir`, measured on git 2.34.1 (2026-12-09) — every case exits 0 unless
  said.** Two folders given ONE git-data path are JOINED silently (the second shows the first's
  history, and its files as deleted) — so `init` refuses git data that exists. A re-run on an
  initialised folder with a DIFFERENT path MOVES the history. A re-run on an existing store
  rewrites `F/.git` and the data's `config` (a new mtime and inode — how a test sees a stray
  re-init). It FAILS when the git data's parent folder is missing (`fatal: Invalid path`): create
  the parent first. When it cannot create the data (a read-only parent) it has ALREADY written the
  new `F/.git`. Over a pointer whose data is gone — or names an EMPTY directory — it fails with
  exit 128, `fatal: not a git repository: <path>`, which is also what every git command says
  there. `core.worktree` stays unset, so the folder can move; a LINKED WORKTREE's `.git` is a
  `gitdir:` file too, and before the round-2 fix `init --fresh-history` on an UNBORN one committed
  that folder's files into the other repository, on a new branch there (reproduced with the check
  disabled in a scratch copy of `src/`). A commit with no identity fails reliably only with
  `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=user.useConfigOnly GIT_CONFIG_VALUE_0=true` and no
  `GIT_AUTHOR_*` / `GIT_COMMITTER_*` — without it git may auto-detect one.
- **A test that awaits a ruling goes in a FILE of its own (T-175, item 2b):** the table compares the
  exact red set of ONE file per row, so a droppable test inside a shared file puts its id into other
  rows' sets. The same holds for tests a review adds after a table run: a new file, rows of its own.
- **A verdict that compares two layouts' answers pins their EQUALITY, not their words (T-175 review,
  2026-12-13).** `test_a_command_that_commits_answers_the_same_json_in_both_layouts` stayed green
  with `start`'s `next` changed in both layouts at once: "X does not move" needs one arm compared
  with today's LITERAL. And a record seen in ONE place (the working tree alone) is where a place
  chosen by the LAYOUT and one chosen by COUNTING the places differ — three such drifts printed
  `(tracking store)` in-repo and stayed green, because every readable in-repo arc of the tests was
  on a ref too. Give the world that state. (The pins are owed: T-205.)
- **"An in-repo root never reaches the store chain past its first question" holds only while
  `git worktree list` names the work tree that holds it (T-175 review).** With that tree's folder
  moved by hand, the chain classifies the root and every command prints the not-a-store sentence
  for what is another work tree's in-repo root — the same on the engine before T-175 (T-204).
- **A kept probe that matches a refusal by a PHRASE goes stale when the words change (T-175
  review).** `unusable-store-probe.sh` expected `it is not a tracking store`; on the reworded engine
  it exited 1, `NOT THE STATE IT NAMES` for 9 of 20 states, though each was what it named. Mended
  (`ALSO_SAID_AS`: the tool compares two engines, so it knows both wordings). When a sentence moves,
  grep the kept tools under `.claude/local/session-arcs-phase3/tools/` for its words.
- **Carried from session 156's FIRST conversation (2026-12-12; step 3.3) — its handoff was staged and
  never promoted, and the handoff that replaced it kept other lessons. Recorded 2026-12-13 from its
  payload:** (1) on drvfs `mv a A` is refused when only the letter case differs; `os.rename` does it.
  (2) Merging the checkout's later changes into a scratch copy before a fix round: `git merge-file
  --union` for `tests/mutate_goldens.py`, then check that no label was lost or doubled. (3) A new test
  that JOINS a family reddens every row that breaks the whole family — re-derive those rows too.
  (4) Many verdict blocks in a subagent's report: feed the report to `.claude/hooks/verdict-capture.py`
  as a one-message transcript (it dedupes by `call_id`) instead of repeating forty blocks in a message.
  (5) The fixes get their OWN unanchored review: step 3.3's found the one regression its fix round
  brought, a disk lookup per pair of files (20 arcs: 2.1 s, back to 0.66 s). (6) A stopped agent's own
  background run can wake it again: stop the task. **And about handoffs themselves:** a staged run
  that is never promoted keeps its text only in `.claude/local/handoff-runs/<handle>-pending/input.md`;
  when a later handoff covers the same session, compare the two before the pending one is aborted.
- **A linked work tree moved by hand is read as "no tracking store" — left as it is (T-204 (b); the
  user's ruling, 2026-12-13).** `git worktree list` keeps the old path, so from the main checkout a
  tracking root configured as that tree's own folder is not recognised as another work tree's: the
  store chain classifies the folder, and every command prints the not-a-store sentence with
  `st-tracking init --external` as the remedy. The remedy is git's — `git worktree repair`, or the
  folder moved back. No code, by ruling: git itself reports that state as broken. Not asked: whether
  `find_clone` raising falls through the same way; the `SESSION_TRACKING_ROOT` twin was read, not run.
- **A stage consumes its payload file, and `--payload` of a file that is gone is a traceback (measured
  2026-12-14 by the Phase 3 Exit's probe; not fixed).** A successful stage unlinks the payload — the
  last step of `handoff/cli._stage_v2` and of `_stage_path` — so sending the SAME path twice ends in
  `FileNotFoundError`, exit 1, no JSON. Measured under schema 2 against an external store; schema 1's
  path reads the file inside the same `except PayloadError` and was read, not run. A stage REFUSED
  after its run directory was made (a stale base) leaves a `-failed` run directory, by design: a run
  always keeps its `input.md`, and the author's file stays. Under an external root that directory is
  in the clone's git folder — so "Nothing was written" is true of both repositories and not of
  `<git-common-dir>/session-tracking/handoff-runs/`.
- **A reader that only LISTS can be wrong with no symptom (Phase 3 Exit, 2026-12-15).** Before AB-D32 (2),
  `st-harvest --arc` from a linked work tree read the MAIN checkout's arc (T-185) and said exit 0, empty
  stderr, an empty list. Every step had been tested alone; only running the Exit as ONE sequence found the
  command nobody had given the store check.
- **"Any failed load" needs a fixture whose load fails for a reason OTHER than a missing file.** Every
  store with nothing to read is a missing file, so a drift that refused only `File not found` left all 40
  tests green; a detached store with a register that does not parse tells the two apart.
- **"Nothing was written" must list the whole world, not the two folders it expects.** Snapshots of the
  project and the store without `.git` missed a stray folder in the clone's git folder, beside the store,
  and in the linked tree a story ran from (T-187's gap, in a new file). `test_harvest_store_check.World.
  state` lists everything below the world's folder and leaves out only a git directory's own `index` (a
  read rewrites it; what it HOLDS is asked of git). A `HEAD` beside an `index` does not make a git
  directory: `logs/` and `refs/remotes/origin/` hold one. Costs: the test's OWN git write between snapshot
  and verdict reads as the command's (a branch renamed and back adds reflog lines), and a snapshot taken
  after a first run of the same command cannot see a write both runs make.
- **A world built once and read by many tests (`built_once`, as `test_store_exit.py`):** any exception in
  its driver is the same failure in every test that reads it — `stage.result["handle"]` made 63 of 63 red
  for one key rename; read with `.get` and recorded as `NOT_REACHED` it is 28, each claim told apart. Only
  git failing and the test's own files may stop a build. **The sequence's LAST step has no successor to
  trip over what it left:** `close` committing `arc.yaml` alone left 63 of 63 green until the store was
  asserted clean after it. And `git ls-files` reads the INDEX — what a commit holds is `git ls-tree -r`.
- **A verdict that takes its expected words from ANOTHER command's answer reddens for that command's
  drift.** Spell them from the record (the git data's path, the store). Taking them from a sibling command
  instead only moves the coupling: a trial moved row EX17's set from 2 to 4.
- **A mend that adds an assertion comes with a one-drift row, or it is not a test** — one proposed here
  stayed green under all thirty rows and every single-edit drift; the claim is pinned in another file, and
  the comment now says so. Rows over a file with an arm that can SKIP are exact only where the arm runs: a
  skip counts as green.
- **A driver that captures output with `contextlib.redirect_stdout` in threads loses results:** the
  redirect is process-wide, so of four drifts run side by side one block was printed, with no name on it.
  One process per drift; and count the answers before reading them.
- **"Is it a file?" has three answers** (T-171): `Path.is_file()` RAISES for a folder it may not search on Python
  3.10 — a traceback in every command — and is not promised to on a later one. Ask with `os.stat`: yes, not there
  (ENOENT, ENOTDIR, ELOOP), or cannot be told; and decide what the third means before writing the first two.
- **Once a folder is FOUND, a world that names it by a setting stops testing the setting** (T-171): with git config
  unread, 209 older tests flipped red to green. A world whose claim is the setting holds BOTH folders. And a guard
  that asks for a FILE needs a world where only its FOLDER is there: `.tracking/` beside a `.claude/` of settings —
  every repository after its migration — was in no test of a command that warns.
- **A rule about WHICH checkout a command speaks of needs a world where the two differ** (T-171, `start --from`).
- **A test that expects an exception can pass for another cause** (T-171, row B8): `pytest.raises(AttributeError)`
  for a missing `.version` went on passing when the next line read another attribute the object lacks. Match the
  name. Only the whole table found it: the row's set had shrunk and its anchor was not stale.
- **In a `.gitignore` the LAST matching line wins** (row 4.7): a line that takes files back (`!*.md`), added to a file
  the user wrote, un-hides theirs — and a fresh history, which stages everything, commits them. Put before their
  lines it still does, when the file opens with a BOM or the hiding rule is a global one. Such lines go into a file
  the tool CREATES, and nowhere else. And a mend is judged by the NEXT command: `git add --force` made `init` pass
  and `st-arc start` fail.
- **A call moved to another helper takes its rows' catcher along** (row 4.7, F9): `test_console.py` reached
  `run_shell`'s decoding only through `git_log`. Run every row over the OLD helper.
- **A path built into a shell string breaks on a space and RUNS a `$(…)`** (T-183): an argument list, no shell.
- **A link's identity is its target's** (the check of step 4.1): `roots.relative_parts` and the git adapter place a path by identity, so a symbolic
  link — a `CLAUDE.md`, or a `.claude` FOLDER that leads out — can never be asked of git through them: git sees the link. Ask git of a link by its
  spelling, and resolve the WHOLE path to see where a write lands.
- **A printed command is another command in another folder** (same): `st-tracking install` without `--repo-root`, run outside any repository, is a
  zero-footprint install at home.
- **An autouse fixture that asserts after its `yield` gives an ERROR, not a FAILED test,** and `tests/mutate_goldens.py` counts `FAILED` lines alone: a
  guard written so reddens no row.
- **Where the install wrote is not what a harness reads** (the review of step 4.1). Measured with `codex debug prompt-input` (0.162.1):
  Codex reads an `AGENTS.override.md` INSTEAD of `AGENTS.md` in the same folder, and cuts project docs past 32 KiB; with `CODEX_HOME` set
  it reads only `$CODEX_HOME/AGENTS.md`, and does not start when that folder is missing. Documented, not run: Claude Code reads a
  project's `AGENTS.md` only while no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` is there — making one silences it.
  The 32 KiB cap counts PROJECT docs alone (4.3-0, run twice by one agent with two controls): a user-level `AGENTS.md` of 40,000
  bytes arrives whole and takes nothing from the project's share; a project file of 40,000 is cut at the cap with or without it,
  and nothing is printed. Documented on the pages saved 2026-12-16, not run: Claude Code strips block-level HTML comments from a
  rules file before the text reaches its model, so the overlay's two marker lines are invisible to it and plain text to Codex's;
  home skills are not read in cloud sessions, so an in-repo block there names skills the session lacks.
- **git that gives no answer is not "no repository"** (same): `rev-parse` also fails with git off `PATH`, on a repository of another owner,
  an unknown format, a broken `.git`. Ask the DISK whether a `.git` lies at or above, and refuse in git's own words.
- **A sentence about the repository is asked of git, not remembered from the run** (same): a `next` built from what THIS run wrote forgets
  what an interrupted run left. And `create_text` writes in place: a kill leaves half a file under its final name, so a command that promises
  "the same command completes it" writes new files through `write_bytes` after a last look.
- **`git check-ignore -v`** prints a path that a `!` rule takes back, `-z` needs `--stdin`, a folder not there yet is asked as `name/`, a
  tracked file is never reported (git 2.34).
- **A closed list of drifts is a claim to be tried** (same): a reviewer's 98 decisions left out at least seven, every one unseen by a test.
  And words must belong to ONE sentence: two refusals that end alike hide the swap of one for the other.
- **Run folders keep no refusal reason** (297 runs of five repositories, 2026-12-16): a stage refusal leaves `-failed` with `input.md`
  alone and the payload in place; a failed PROMOTE leaves `input.md` and `report.md`, the payload consumed. Of 20 failures 10 were a
  checkoff id the engine cannot use, 6 a block marker quoted in prose.
- **Empty blocks and pending runs** (4.2-1 and its cross-check, 2026-12-17, each re-run in fresh worlds): **an empty task block**
  appends a blank line under schema 1 and is refused under schema 2 ("its block holds no task line"); **an empty region left
  "as it was"** is written as a blank line, which stales the base of every other open payload carrying it; **a pending run does
  not stop a second stage** — when both write one region, the one promoted second is refused at promote as a stale base, its
  payload already deleted at its stage.
- **A line starting `## role: ` inside a region is a section break to the payload parser** (4.2-1c): copied verbatim into a
  payload, the region is cut there and the rest is read as that role's block — naming an append role, its task lines are FILED
  and the region is written truncated, `committed`. No real region of the five repositories holds one (4.2-1, Q3).
- **A mutation row whose anchor moves into another function is not stale — and can drift for a new reason** (4.2-2, HS2: moved
  into a helper where its replacement named a variable that does not exist there, a `NameError` instead of the drift meant).
  `stale_scan.py` cannot see it: after a refactor, re-read every row anchored in the moved lines, not only those it names.
- **What compares itself with a seed asks by the rule that made it** (4.2-8c, 4.2-8vc, 2026-12-21): with a usable record harvest
  drops a commit by its FILES (`list_since`); outside an arc, and on an arc whose record a rebase orphaned, by its SUBJECT
  (`list_subjects`). Being on an arc does not choose between them; `seed_for` does.
- **"Not in this history" is a question of ancestry, not of git failing** (4.2-8va, 4.2-8vb): after an amend, a rebase or a reset
  the old commit is still an object, so `<sha>..HEAD` answers. Ask `is_ancestor` first; test it by rewriting history.
- **The engine's `!` lines are not one section** (4.2-8b): the arc's header (`arcwhere`) and three views (`arcviews`) print their
  own. A filter by section loses those, a filter by the first character takes an author's text.
- **A remedy is run in the state its sentence describes** (4.2-8b): "a run is waiting …; else `st-handoff --draft`" — a waiting
  run always refuses `--draft`.
- **A control engine must change something the instrument PRINTS** (4.2-8c): two sentences changed in `payload.py` moved no schema-1
  row (schema 1 raises its own copies in `handoff/mechanics.py`). A control that answers IDENTICAL is void.
- **A substring assertion loses its row when a new sentence repeats its words** (4.2-2, D29: a bare `--arc` held for a new
  `--arc <arc>`; 4.2-10, XS32: "this clone tracks in-repo" held for the new "another work tree of this clone tracks in-repo") —
  assert the sentence's start, or the clause that belongs to the refusal, never a word it shares.
- **"What came after commit X", by harvest's own rule, is the same listing with `^X` added** (`harvest.seed_for(…, after=X)`;
  4.2-10): what another handoff credited is behind the boundary, what X's history holds is excluded; in the fallback name the
  positive `HEAD`, or `git log -n 20 ^X` lists nothing. Ask `is_ancestor(X)` first — and "cannot say" is not "no": `git
  merge-base --is-ancestor` exits 1 for no and 128 when git fails (a corrupt object), which `harvest.is_ancestor` reads alike (4.2-11a).
- **The engine's `!` lines carry their mark from where they are made** (4.2-10, `resume/engine_warning.EngineWarning`, a `str`
  subclass): a view hands its lines, `steps._lines_of` re-marks each, so the bytes printed do not move and `--out` repeats exactly them.
- **On a disk that ignores letter case the git adapter lists the INDEX first** (`gitio._as_git_holds`, `git ls-files -z`; AB-D23's
  ref read): a damaged index fails there before `status` is asked, so on an in-repo arc `--draft`, the stage and the promote end in
  a traceback that a guard on `status` does not reach (4.2-10 F1, 4.2-11a). Try a git failure on an arc and off it.
- **A new refusal of a command refuses every printed remedy that names it** (4.2-11b): `init --external`'s new refusal also refused
  the stale-pointer sentence's own remedy. Grep `src/` for the command in printed sentences; run each in the state the refusal covers.
- **A new option in a required mutually exclusive argparse group changes words every repository sees** (4.2-17): the usage
  line and "one of the arguments --payload --id --abort --draft is required", schema 1 included. A sentence list taken from the
  source diff has no string for them — add argparse's own lines by hand; and an unchanged sentence beside the new option ("--amend
  goes with --payload") can keep its words and lose its truth.
- **A clone's pointer outranks an in-repo register in every work tree** (`roots`: env, git config, `.tracking/`, `.claude/`): once it
  is set, every work tree reads through it, so a repoint moves nothing away from one that tracks in-repo (4.2-11b, measured).
- **Mends that look free one at a time move each other's rows** (T-171): all of `src/` first, then all the tests, then
  every set derived again — and a late change of `src/` means the whole table once more.
- **Eight commands beside `st-handoff` write below the tracking root** (4.3-0, each run and the root's bytes compared before and
  after): `st-tracking install` and `init` (the first five files), `st-arc start` / `adopt` / `bind` / `close`, `st-resume --out`
  (`local/`), `st-rotate` (schema 1 only). `sessions/` is `st-handoff`'s alone; no command writes `resume.yaml` or the register
  once made, and both open with "This file is yours". A hand edit is accepted once committed; uncommitted, it stops the stage only
  when the payload writes that file. A sentence that says "written by `st-handoff`, not by hand" is false.
- **`git config sessiontracking.root` is not the engine's question** (4.3-0): the engine reads the clone's setting with `--local`.
  A value in the user's global git config is printed by the bare command and ignored by the engine ("is not tracked"). In a text
  or a message write `git config --local sessiontracking.root`, or name `st-resume --out`, which prints the place it used.
- **A replaced rules block takes with it what a user wrote inside it** (4.3-0, read and re-read): `with_block` replaces everything
  between the two markers, a rules file gets no `.bak` (only a skill does), and the answer says `replace_block` and nothing of what
  was there. latent-topic-graph's v11 block holds a third rule of the user's (its refresh never chained with a commit): the
  canonical statement is in that repository's `.memories/KNOWLEDGE.md`, but the block's copy is the one every session loads.
  Compare each v11 block with the v11 section before step 5.2 and 5.4, and stop where they differ.
- **A test that is red with no mutation drifts every row of its file, not one** (4.3-0; rows IN13 and IN12 run): the table
  compares whole red sets and makes no run without a mutation first, so a row whose set lacks that test prints DRIFT and one
  whose set holds it still prints "caught", for the wrong reason. Before placing a changed asset: grep the tests for its words,
  and run the suite on a crude copy — the grep alone was read past once (`resume.sh` in `test_install_command.py`).
- **A fixture that edits "somewhere in a text" says WHERE, or a mend moves what the test sees** (step 4.3's build): when
  `the-block-by-its-whole-text` took its word from the text instead of a literal, the FIRST word left it green under a check that
  compares the block's first lines alone, and the LAST one is blind to a check of its last line alone; the literal had caught
  both, and the middle word does too. The sampled mutation rows were caught under all three. When a fixture's input is
  re-derived, try the partial drifts the test's NAME claims to catch, from both ends, on the old fixture and on the new one.
- **One home, two installers of one skill** (measured 2026-12-23, `4.1-M2v-0`; holds until the last v11 repository migrates):
  `~/.claude/skills/session-handoff/SKILL.md` is written by the overlay installer (`user_files`) AND by `st-tracking install`.
  A user-level overlay install in ANY v11 repository puts the v11 skill back; a migrated repository's `st-tracking install
  --check` then goes from `checked` to `differs`, and a session that follows the v11 skill there runs `run-handoff.sh`, which
  exits 0 and prints nothing where `.claude/handoff/registry.yaml` is absent (its guard — read, not run end to end): a handoff
  that writes nothing and says nothing. The other way round, a v11 repository's `--verify` cannot see the replacement when its
  skill line was already `DIFF`: the line reads the same, word for word. Both programs back up to `SKILL.md.bak`, and the
  second overwrites the first's.
- **Calling the install's check from Python** (`4.1-M2v-0`): `install.command.run(Options(mode=CHECK, …), environ, ask=None)`
  returns `(answer, exit code)` and prints nothing; every refusal is RAISED (`status_of(exc)` gives the status and the code,
  `str(exc)` the reason), and a v11 repository and "v11 files, no register" raise the same class and status — only the sentence
  tells them apart. With no harness named, recorded or found it raises BEFORE the register's contract is asked;
  `the_checkout(…)` and `check.register_contract(roots)` need no harness. A caller composes `Options.command` with
  `--repo-root`, as `store/cli` does, or the remedies it prints name no repository.
- **The overlay installer restates two of the package's refusals** (AB-D42): `overlays/lib/layouts.py` decides "v11" by
  `Roots.is_default`, `names_an_external_root`, a schema-1 load and `V11_TRACKING_FILES`;
  `overlays/test_other_layouts.py` pins it to the refusals of `install/tracking.py` that name `OVERLAY_INSTALLER`. A
  change of those two refusals, of the keys of `install.command.run`'s answer, or of `Options` reddens the INSTALLER's
  suite, which `test-session-tracking.sh` does not run. The two part by design where the package stops before it looks
  at the tracking: a target in no work tree, v11 files beside our rules block at home, a `.git` that gives no answer.
- **What `load_register` raises for a damaged file is more than `RegistryError`** (measured 2026-12-23 over about 5,000
  damaged registers, in three rounds that each found one more kind): `ValueError` (an impossible date; bytes that are
  not UTF-8), `KeyError`, `IndexError` and `AttributeError` (a YAML tag on a value it does not fit: `!!bool maybe`,
  `!!int ''`, `!!timestamp soon`), `RecursionError` (deep nesting), `OverflowError` (`"\UFFFFFFFF"`), `OSError`.
  `resolve_roots` raises `RootError`, `UnicodeDecodeError` (a setting that is not UTF-8) and `OSError`; a link loop shows
  in `Roots.is_default` (`RuntimeError`, Python < 3.13). The package's own CLI answers these with `internal_tool_bug`.
  The mend belongs in the loader — wrap every parse failure in `RegistryError` — not in each caller's list.
- **A kept probe builds its v11 world from a seeded `session-log.md`** (`installer_probe.build_v11`, since 2026-12-23): a
  fresh overlay install into an empty project is refused since AB-D42. `build_a8` and world A1 still do that and are
  refused.
- **A pattern in a path git is handed reaches different files from one git command to the next** (cloud review U3,
  2026-12-24; git 2.34.1). `git add` and `status` reach every file it matches; `commit --`, `rm --cached` and the
  work-tree half of `checkout HEAD --` only those that sort, in the index, before the file spelled exactly like it. So an
  arc `w*` beside `work` staged `work`'s edit and committed nothing of it, while `w?rk` beside `w0rk` (`0` sorts before
  `?`) committed it — and a refused handoff's undo destroyed it. **Closed by a name rule (AB-D44):** `*`, `?`, `[` are no
  part of an arc's or a `layout:` folder's name (`schema._NOT_IN_ARC_NAME`). Still handed to git as a pattern on a disk
  that tells letter case apart: a register's `file:` path, and **the tracking root's own folder name** — a configured
  in-repo root `tr?ck` beside `tr0ck` commits the neighbour's edit, and loses it when the commit is refused (the check's
  K-2, re-run by the main session). Test a pattern with one sibling that sorts before it and one after.
- **Narrowing what a name may be makes every reader that meets an old name a refusal** (the check's K-1, 2026-12-24,
  re-run by the main session). One arc folder named with `*`, `?` or `[` — made by hand, or on any ref read — stops every
  `st-resume` summary (exit 2, through `arcviews._sources`) where `resume.yaml` holds `recent_sessions`; the engine before
  the rule printed the summary. When a name rule tightens, run each READER over a hand-made old name, in the tree and on
  a ref.
- **An empty folder is a path git does not know** (U1): `git add -- <empty folder>` is a silent no-op, `git add --
  :(top,icase,literal)<empty folder>` dies (rc 128), and `checkout HEAD -- <empty folder>` aborts the whole restore.
- **`init --fresh-history` leaves out, without a word, a file the lost history tracked and a `.gitignore` rule names**
  (`git add --all`; U5, 2026-12-24): `status` then calls it clean, and `st-arc close` ends in `rollback_failed` (T-264,
  T-265).
- **How git reads a path can be inherited, and a call that hands git path magic says so itself.** Under
  `GIT_LITERAL_PATHSPECS=1`, `git grep -- :/` finds nothing (exit 1 — a silent wrong answer: the key scan passed any key)
  and `git add -- . ':(top,exclude,…)x'` dies (rc 128); both calls state `--no-literal-pathspecs` since AB-D44.
  `--literal-pathspecs` dies (rc 128) beside an inherited `GIT_ICASE_PATHSPECS` or `GIT_GLOB_PATHSPECS` and works beside
  `GIT_NOGLOB_PATHSPECS` (T-267: `install/repository.py`, `resume/arcref.py`, `arcs/elsewhere.py`);
  `--no-literal-pathspecs` with `:(top,literal)<path>` works beside all four, for `status`, `add`, `commit --`,
  `checkout HEAD --`, `rm --cached` and `log`. Two limits of that spelling: `:(top,…)` is read from the work tree's TOP,
  not from the folder git runs in — an adapter rooted below it gets an empty `status`, exit 0, so a changed file reads
  clean (`:(literal)<path>` is read from the folder git runs in) — and `gitio.pathspec_for`'s plain answer goes beside
  `--literal-pathspecs` (`install/repository._status_of_a_link`): magic put into it would be read there as a file's name.
- **`Uncommitted.paths` is read for emptiness alone** (T-232, 2026-12-24): since the sentence prints git's own names
  (step 4.2, C4), how `gitio.paths_listed` matches a path — part by part, the letter case folded — can change without
  any command answering otherwise. `tests/test_gitio_names.py` asks the function itself.
- **"The world as it was" is a claim about what the helper lists** (T-232): `test_handoff_draft.the_world_as_it_is`
  lists files, so an empty `local/` left by a refused `--draft` is unseen, and under a store the run folders are in the
  clone's git folder, which it does not list. `test_handoff_draft_pins.everything_there_is` lists folders and those too.
- **The last block of a payload counts as left as it was only with two blank lines after it** (T-232, 2026-12-24): the
  parser drops the text's last line feed and one more, so an untouched region written LAST by hand reads as edited — it
  commits the same bytes and is named in `regions`. A draft is safe: its regions are followed by another role's header.
  Pinned by `test_handoff_draft_pins.py`, row PA24.
- **A wait loop that greps a run's output for `Traceback` ends early** when a drift's own failure line quotes one: wait
  for the runner's last line alone.

Source / more detail: `docs/plans/overlay-v10-propagation.md`;
`docs/plans/overlay-customizable-regions.md` (`ref:overlay-customizable-acceptance`).
<!-- /ref:session-tracking-hazards -->
