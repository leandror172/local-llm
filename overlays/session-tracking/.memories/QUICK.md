# session-tracking overlay — Quick Memory

*Working memory. Current-state only, keep under ~30 lines — chronology lives in
`.claude/archive/session-tracking-handoff-history.md`; concepts in `KNOWLEDGE.md`.*

*(Measured 2026-12-10: about 200 lines against that rule — the session-arcs v12 build has appended its
state here since November. A compaction is owed; until then the newest bullets are the truest.)*

## Current State (v11 as of 2026-07-09, session 111; the session-arcs v12 bullets run to 2026-12-10)

- **Version:** v11 — **R-D9 packaging flip.** Code ships as the `session-tracking` Python
  package; the overlay installs config + docs only. `always_user_files:` is gone.
  Installed in four repos; **llm runs schema 2 on `.tracking/` since 2026-12-29 (step 5.2)** — `overlays/session-tracking/files/`
  is the four's layout, no longer llm's.
- **Engine:** `uv tool install --editable overlays/session-tracking` → entry points
  `st-handoff` / `st-resume` / `st-harvest` / `st-rotate`. **`st-harvest` and `st-rotate` exist
  only on `feat/session-arcs` until it merges (5.1)** — on master their launchers fail to import.
  `st-rotate` has no launcher until `uv tool install --editable` is re-run. Since step 0.7 the
  source `SKILL.md` calls `st-harvest` and the two `.sh` are thin wrappers — none of it propagated
  until 5.4 (AB-D13), so `--verify` shows exactly three DIFFs everywhere. **The PACKAGE is not
  held back by AB-D13** — it is live in all five repos whenever llm has this branch checked out:
  since step 1.3 the verifier counts `arc:` block markers as well as `ref:`, so a handoff payload
  that spells either marker literally (comment syntax and all) in its prose is refused; and since
  step 1.4 `st-resume --region <role>` prints one region under a `base:` hash (not yet used by the
  skill — 4.2); since step 1.5 a payload block may carry that base, on its role header
  (`## role: <name> base: <hash>`), and the handoff refuses a stale one — optional under
  register schema 1. Shim order: `st-handoff` → source tree → legacy
  `~/.claude/tools/handoff/` (dormant fallback). **PR #71 is MERGED and `src/` is on
  master** (verified 2026-07-21), so the editable install is safe on any branch — the
  old "checking out master breaks `st-resume` in four repos" hazard is resolved.
  The legacy `~/.claude/tools/handoff/` copy still exists on disk and is now deletable.
- **Layout:** `src/sessiontracking/{register,handoff,resume}`. `register/` = `registry_io`
  + `locator` — the primitive both products import; products never import each other.
  `pyproject.toml` at the overlay root; tests in `tests/`.
- **resume is config-driven (R-D1/R-D2):** `files/resume.yaml` (ships via
  `manual_if_exists`) lists steps — `text` / `region` / `log_next` / `git_log` /
  `git_status` / `run`. `region:` names a **register role**, resolved through the SAME
  `locate()` the handoff writes with. A step earns a fixed kind when the overlay owns the
  invariant it depends on; `run:` is the escape hatch. `resume.sh` is a thin shim.
- **Every repo invokes the handoff identically** — no `--registry`. The engine resolves
  `$SESSION_TRACKING_ROOT` → `git config sessiontracking.root` → `<checkout>/.tracking/` when
  `handoff/registry.yaml` is a file there → `<checkout>/.claude/` (AB-D26; the T-171 bullet below). The
  home repo is not special; it holds a register copy like any consumer. `--registry` survives for a register living elsewhere.
- **Schema guard:** `load_register` refuses an unrecognised `registry.yaml: version:`
  (exit 2); an absent version means schema 1. Three version facts, never conflate: package
  `--version` (machine-global) ≠ `registry.yaml: version:` (per-file contract) ≠ CLAUDE.md
  `<!-- overlay:session-tracking vN -->` (per-repo config generation).
- **Tests:** 3226 passed, 23 skipped on a COPY of the package (2026-12-17, `st-tracking install` as it landed) — a
  copy outside the checkout runs two fewer and skips two more than the checkout, so compare a copy with a
  copy; on a machine with no case-insensitive scratch folder about 22 more skip. Plus 9 ref-indexing and 73
  installer (`overlays/scripts/run-all-tests.sh`, verified 2026-12-11). **Mutation table 1372 rows, 1372
  caught exactly (2026-12-17, `st-tracking install`):** one whole run after the last change of `src/`, eight groups side by side,
  in the background on a frozen copy (each row works in a copy of its own). Run it WHOLE after the last change to `src/`: only that finds a row whose red set changed
  without its anchor going stale (TI14 and CF56, 2026-12-14). On 2026-12-12 it gave 927/928: XR25 had been
  broken since T-190 (its mutation called `subprocess`, which `resume/cli.py` no longer imports: a NameError that
  reddened 11 tests too many) and is mended — the mutation imports what it calls; re-run alone, 22 red as predicted.
  TI1–TI17 were run again on T-196's test file: 17/17, their sets unchanged. Before that the whole table had last
  run on step 3.2 as built (781/781, 2026-12-11, 82 minutes)
  (`overlays/scripts/mutate-goldens.sh`: about 3 s a row, but the XR and XU rows each run a
  30–50 s test file — over the foreground cap: run ONE copy in the
  background and do not edit `src/` or `tests/` while it runs). The root `make test-overlays` does NOT forward `ARGS` —
  narrow with `overlays/scripts/test-session-tracking.sh -k …`.
- **Schema-2 tasks and `--amend` exist since step 1.7** (AB-D21): `handoff/tasks.py`,
  `tests/test_register_tasks.py`, `test_handoff_v2_tasks.py`, `test_handoff_v2_amend.py`.
- **An arc that has moved on elsewhere is refused (AB-D23)** — by a schema-2 arc handoff and, since
  T-154 (a), by `st-arc close` and `bind`: another ref closed or re-bound it in a commit HEAD lacks.
  The rule is `arcs/elsewhere.py` (`news_elsewhere`): the arc's ONE file read on every ref in two
  git processes, never fetched (0.27 s on 34 refs; `scan_arcs` took 1.4 s). **A leftover of a
  rebase or squash-merge is NOT news (AB-D24):** its record's text is in HEAD's history of the file
  and it never saw a later state; a ref that undid a move (bind away and back) still is.
- **`st-resume ARC` exists since step 2.1** (`resume/cli.py`, `steps.py`, `arcref.py`,
  `arcwhere.py`): resume.yaml's v1 step list under a schema-2 register — a `scope: arc` role reads
  the named arc's file (skipped when no arc is named), `log_next` reads the newest session ENTRY.
  An arc not in the working tree is read from the ref that names itself as its branch (local
  before remote-tracking; none or several is refused). The summary opens with the arc and where
  the checkout stands, plus a `!` line per ref of the arc's branch holding commits HEAD lacks.
  `resume/arcref.py` imports `handoff.gitio` — a known layering exception.
  **Under an ARC `log_next` shows the arc's Next REGION** (2026-12-09, user ruling): an arc's
  handoff refuses a `next` slot (`handoff/payload.py`, `_entry_errors` — the arc keeps its Next in
  its context file), so the step's `role:` names the `scope: arc` role that holds it, and the step
  prints the newest entry's heading, `### Next`, then that region. A `role:` the register lacks,
  or one that is not arc-scoped, is a config error whether or not an arc is named — a schema-1
  `role: log-entry` carried over fails loudly. With no `role:`, an arc's section says its Next is
  not shown and what to add. Schema 1 is untouched (`tests/test_resume_arc_next.py`).
- **The split dry run** (`overlays/scripts/split-dryrun.sh --split docs/plans/session-arcs-split.yaml`;
  `tests/split_dryrun.py`, 30 tests in `tests/test_split_dryrun.py`) is the Phase 2 Exit's
  measurement and step 5.2's rehearsal: a schema-1 repository rendered into a scratch schema-2
  one through the real launchers, the guide rows counted in `st-resume`'s OUTPUT. It fails closed —
  exit 2 on a guide row with no entry in the table, or an entry with no row. **Run it after any
  change to the guide's rows.** It refuses the live repository until "Session arcs — build v12" is
  split in three in the live guide — the handoff of 2026-12-09 does that (user ruling). Measured
  that day on a split copy:
  P3 25 rows, session-arcs 18, any other arc 16, no arc 16; 53–60 KB against 96,808 bytes.
- **`st-tracking init --external F` exists since step 3.1** (`src/sessiontracking/store/`: `layout`
  pure, `init`, `cli`; `tests/test_store_layout.py`, `tests/test_tracking_init.py`; rows XS1–XS43).
  Absent or empty F → a store (`git init -b main --separate-git-dir=<data>`, a `.gitignore`
  and the starter's files, one commit); a store with its data → adopted (never `git init`; an omitted
  `--git-data` means the store's own); data gone → `history_missing` in step 3.2's sentence
  (`layout.history_missing_message`), and `--fresh-history` replaces the dead pointer and commits
  every file. Every refusal runs before the first change; nothing is undone; the clone's pointer
  is set LAST; a failed run is completed by the same command. **Adopt takes only git data that is
  a store's own** — a linked work tree (git dir ≠ common dir) or git data with `core.worktree` set
  is refused: before that check `--fresh-history` on an unborn linked work tree committed its
  files into the other repository.
  **Since row 4.7 (2026-12-16) a store init CREATES works at once:** its first commit holds the starter —
  `handoff/registry.yaml` (schema 2), `resume.yaml`, `context.md`, `tasks.md`, from `assets/starter/` through
  `store/starter.starter_files()`, THE list and the bytes — never a store it adopts, never a fresh history. An
  unborn store holding only `.gitignore` and files with the starter's own bytes is a creation to finish, by the
  same command; anything else there is refused (every starter path is compared on disk: `git status` lists neither
  an ignored file nor an empty folder). JSON `seeded`; `next` is chosen by what the store holds (T-216). A NEW
  `.gitignore` says `!*.md`, `!*.yaml` first — a repository's own rules outrank a global ignore, which otherwise
  stops `init`, `st-arc start` and the handoff — then `local/`, `*.st-tmp`; one that is there gets the last two
  alone. A handoff refuses an uncommitted hand edit only in a file it WRITES. `tests/test_store_starter.py`, rows
  SD1–SD28. `git_log` / `git_status` run without a shell (`Context.run_git`, T-183); `ref_lookup` still does not.
  **Since step 3.4 slices A and B the schema-2 HANDOFF and `st-arc` run against an external root** —
  `st-resume` runs there since slice C (its own bullet, below). The handoff asks TWO git adapters
  (`handoff/cli.Repositories`): the project's for the branch guards and an arc's
  `last_handoff_head`, the store's for the clean check, commit, rollback and the run's trailer;
  in-repo they are one object. Its run directories live in
  `<git-common-dir>/session-tracking/handoff-runs/` (`runlog.runs_folder`).
  `store/usable.check_usable_store` refuses — before anything is staged — a missing folder
  (naming the setting), lost git data (3.2's sentence), a non-store, another repository's work
  tree, a root inside another work tree of this clone, and a detached store HEAD. The launcher is on PATH only after
  `uv tool install --editable` is re-run.
- **`st-arc` under an external root (step 3.4 slice B):** `lifecycle.Checkout` holds two adapters,
  `project` and `store` (the same object in-repo). Branch and worktree steps, the branch point and
  `last_handoff_head` ask the PROJECT; the clean checks, the commit and its undo ask the STORE.
  The project never gets a commit or a file; a store commit rejected by a hook undoes the
  project's branch, switch and worktree too. `adopt` and `bind` take the branch from ONE call,
  `_current_branch_with_a_commit` — a detached HEAD and an unborn branch are refused before HEAD
  is asked anything else (in-repo, `bind` after `git checkout --orphan` answers `branch_error`:
  `test_bind_on_an_unborn_branch_is_refused`, row SB24). `close` still runs on an unborn branch
  whose NAME the arc records (probed 2026-12-10, not changed — T-174). **`keys.refs_hold_arcs(roots)` is the ONE answer to
  "can a ref hold an arc"** — under an external root the folder is the only place read, AB-D23 is
  not asked (`lifecycle._news_elsewhere`), and `keys.check_new_arc(…, roots=, project=, store=)`
  greps the `KEY-N` ids in the project AND the store. `start --worktree` is allowed there (refused
  only for a configured root INSIDE the project). Detail: KNOWLEDGE.md, `handoff-pipeline-map`.
  Open decisions: T-173 (a store switched to another branch hides its arcs), T-174.
- **`st-resume` under an external root (step 3.4 slice C):** `resume/cli._build_context` asks
  `keys.refs_hold_arcs(roots)` ONCE per schema-2 summary and carries the answer as the keyword
  `refs_hold_arcs=` — to `arcref.arc_on_a_ref` (an arc the store's folder lacks is refused there, "is
  not in the tracking store", and no ref is read) and on `steps.Context` to the two views. There the
  arcs and every arc's entries are read from the FOLDER alone (an open arc bound to another project
  branch is NOT read from that branch's ref — `arcviews._ref_holding_its_entries`); the derived state
  still asks the PROJECT (the branch exists, N ahead of `origin/HEAD`'s branch). **Zero ahead is said
  as "0 ahead of origin/main" there, never "merged"** (`arcviews._state`; Claude's choice, not ruled):
  the scaffold commit is the store's, so a new branch and a merged one both stand at zero.
  `gitio.StoreError` is caught nowhere in `resume/`, on purpose. `Context.refs_hold_arcs` defaults to
  `True` (the in-repo answer) only because three older test helpers build a `Context` without it —
  pinned by a test, to become required (T-186). **Since step 3.2 (2026-12-11; AB-D27, the user's
  rulings) it asks whether the store can be used** — `store.usable.store_finding`, the chain the
  writers refuse with, ONCE per command before anything loads (`resume/cli._store_finding_for_a_reader`).
  With a finding: a `resume.yaml` or register that fails to LOAD is refused in the store's sentence
  (any failed load — ruled (a)); a schema-1 register keeps "schema 1"; a root inside ANOTHER work
  tree (T-185) is refused; any other finding prints the summary whole under ONE first line
  `! a handoff would be refused here — <the sentence>` (`cli.WARNING_LEAD_IN`; the sentence's line
  breaks folded by `console.on_one_line` — ruled (g)). `--region` refuses ANY finding (the register loads,
  schema 1, then the finding — not even the `base:` line), each time under `REGION_LEAD_IN` (T-175). A store the chain cannot even ask (a
  symlink loop, a root that can be searched but not listed, a branch name that is not UTF-8) is read
  as before 3.2: the reader catches `OSError`, `RuntimeError` and `UnicodeDecodeError` from the chain
  and goes on with no finding (ruled (f)) — the writers still crash there (T-191). +7 git processes
  under an external root, none in-repo. `tests/test_resume_store_check.py` (98 tests), rows
  XU1–XU25; the kept probe `unusable-store-probe.sh` gives the 20-state table before and after.
  Known tracebacks, both layouts: an unborn project branch under `st-resume <arc>` (T-181), an
  `origin/HEAD` naming a ref that is gone (T-182). `tests/test_resume_external.py` (34 tests,
  every story in both layouts, executable-spec style), rows XR1–XR26.
- **`st-harvest --arc` asks whether the store can be used (AB-D32 (2), 2026-12-15) — as `st-resume` does.**
  `handoff/harvest._the_register_as_the_store_allows` asks `store_finding` ONCE, after the roots and before
  the register loads, through harvest's OWN copy of the reader (`handoff` never imports `resume`; T-218
  extracts it). Any failed register load → the store's sentence, exit 2; schema 1 keeps "schema 1"; a root
  inside ANOTHER work tree (T-185) is refused; any other finding → ONE `!` line, the FIRST on stderr, word
  for word `st-resume`'s, then the list, or harvest's own note or refusal, as before. A chain that raises
  is no finding. Without `--arc` nothing is asked, whatever the store. +3 to +7 git processes under an
  external root, none in-repo. The two commands' first lines still differ where `st-resume` refuses first
  (an arc the store lacks, a missing `resume.yaml`) and for a conflicted copy, of which harvest says
  nothing. `tests/test_harvest_store_check.py` (43 tests, about 55 s), rows HS1–HS19.
- **The folder a command is given decides which repository git answers for (T-177, built 2026-12-12,
  `14d225e`):** `gitenv.git_environment()` — the process's environment without the variables that name a
  repository — is the `env=` of all 18 processes the engine starts (`run:` steps included). **Every new
  process start passes it**, spelled as that call: `tests/test_process_environment.py` scans the source
  (rows GE1–GE4). What a command then DOES under another repository's variables has no test (T-200).
- **A sync tool's conflicted copy (`context-LAPTOP.md`) is refused or warned of (step 3.3, 2026-12-12, `ff4241a`; AB-D28):**
  `conflicts.py` says what one is (an owned file's stem, a separator, more, the same extension; not what git
  tracks) and whom it stops (`partition`: a copy refuses a command that USES its original). Schema 2 only. A
  handoff uses the shared files, its own arc's (no arc: `sessions/`) and any task file it ticks a task in;
  `bind` the `arc.yaml`; `close` the arc's files, and the shared task file when tasks move; `--region` its own
  file. `start` and `adopt` use none and only warn. Every other copy is one sentence in `warnings`, or a `!` line.
  One git process, and only when a name matches. `init --fresh-history` leaves copies out and names them (T-201).
  `tests/test_conflicts.py`, `test_conflicted_copies.py` (about 30 s), `test_fresh_history_copies.py`; rows CF1–CF110, FH1–FH6.
- **What the commands SAY under an external store (T-175, the wording slice; AB-D30) — LANDED 2026-12-13:** twelve
  sentences reworded there, in the user's words, plus item 2b (the arcs view's `!` line). In-repo nothing moved but
  `list`'s help line, two phrasings that leave deleting a branch to the user — **and `--region`'s lead-in on the
  T-185 refusal** (a configured in-repo root seen from another work tree; found by the review, kept by the user's
  ruling of 2026-12-13). `keys.note_of_what_was_read(on_refs=)` and `keys.printed_places(where, on_refs=)` are THE
  note and THE printed name of a place — the folder prints as `tracking store` there, while its identity stays
  `keys.WORKING_TREE` in every comparison; `on_refs` is `refs_hold_arcs`' answer, handed on. `st-arc close` prints
  `Closed.headline`, chosen before the transaction. `console.on_one_line` folds a STORE's sentence (git's two
  lines, where `store/usable` makes it; the summary's `!` line); an unreadable record's reason is still folded by
  `split()` (T-203). `--region` opens every store refusal with `the region is not printed: a handoff would be
  refused here — ` (`resume/cli.REGION_LEAD_IN`); the summary's own refusals keep the plain sentence.
  `tests/test_wording_external.py` (40 tests, about 35 s, every story in both layouts), rows WD1–WD42;
  `tests/test_wording_external_2b.py` (2 tests), rows WDB1–WDB2. **Its pins (T-205, landed 2026-12-13):**
  `tests/test_wording_pins.py` (32 cases, about 23 s; it imports nothing of the package, so the engine before the
  slice runs it — 12 red, 20 green) and rows WP1–WP17. They pin, each in both layouts: a record only the working
  tree holds, printed by the LAYOUT (both refusals, SEEN, `seen`); an empty listing's note, by the layout; the JSON
  of `start` / `bind` / `adopt` / `close`, by literal; a DISAGREEING record's place (`disagree[].seen`, both sides of
  the `!` line); and the NAME refusal's note where no arc can be read. Of the 18 calls under `src/` that print a
  place or the note, each is reddened by a row or a sibling test but one, an equivalent mutant (the key refusal's
  note): the table is in `.claude/local/session-arcs-phase3/reports/T-205-pins-review-2.md`. The kept probes
  `.claude/local/session-arcs-phase3/tools/wording-probe.sh` and `wording-probe-inrepo.sh <src>` print what the
  commands SAY in each layout, paths and ids masked: two runs of one engine are identical, so two engines are
  compared with `command diff` (after T-175: 26 differing places under a store, three in-repo).
- **T-190 — BUILT 2026-12-11, REVIEWED 2026-12-12, its defects FIXED 2026-12-14 (T-194, T-195, T-196 — the
  bullet after this one): every command's project is its work tree's TOP, and a path the user can spell is
  compared by IDENTITY.** The doors listed next hold.
  `roots.work_tree_top`
  (git asked once; the given spelling kept when it already names the top — `~/workspaces/…` stays;
  a path in no work tree, or one that does not exist, taken as given), `roots.same_folder` /
  `roots.relative_parts` (`(st_dev, st_ino)` of the nearest existing folder, the absent tail by
  spelling), used at every derivation site (each CLI's `--repo-root` or cwd; the consumer copies in
  `handoff/cli`, `harvest` and `st-arc start --worktree`) and every comparison (`Roots.is_default`,
  `is_external`, `store/init._within` / `_same`, `gitio._pathspecs`, harvest's relative root).
  Costs one git process per command where `--repo-root` is given; nothing else moved in the five
  repositories, the in-repo replay or step 3.2's probe (216/216 captures). Closed T-184 as a side
  effect. `tests/test_project_identity.py` (42 tests, about 160 s — since T-196's test half, 2026-12-12, its "the world is as it was" also asks git what each index holds, and `work_tree_top` / `same_folder` have direct tests), rows TI1–TI17; the 13 letter-case tests need
  a case-insensitive folder — here `/mnt/i/workspaces/tmp` — and each removes the one folder it made,
  passed or failed (T-193, user 2026-12-12); `$ST_TEST_CASE_INSENSITIVE_DIRS` names another. Measured first: `.claude/local/session-arcs-phase3/
  reports/T-190-0-*`; the kept probe `tools/path-identity-probe.sh`.
- **What git is handed, and how an arc is named (T-194, T-195, T-196; AB-D31) — LANDED 2026-12-14 (`d931bc9`).**
  Identity says WHERE a path lies; what git is handed is the adapter's to spell. On a disk that ignores letter case
  (asked once per adapter by identity, `gitio.ignores_letter_case`: `<root>/.git` and `.GIT` are one entry, a `.git`
  FILE counts) every pathspec call goes through `SubprocessGit._pathspec_call` and `gitio.pathspec_for`:
  `:(top,icase,literal)<path>` in any spelling, `--no-literal-pathspecs` before the subcommand, the root a plain `.`;
  a part holding a character outside ASCII is first spelled as the disk lists it (`outside_ascii_as_the_disk_lists`,
  through `name_on_disk` — git's magic folds ASCII letters only). A read on a ref's tree (`cat-file`, `ls-tree`) is
  asked under the given spelling AND the index's (`spellings_on_a_ref`; ONE `git ls-files -z` per adapter, forgotten
  before a switch), in one process, and hands on the spelling it FOUND. On a disk that tells letter case apart nothing
  moves: the same git processes, argument for argument (`st-harvest --arc` starts one fewer). **An arc is named by
  its FOLDER** (`keys.arc_name_as_its_folder_spells`, once per command: `lifecycle._open_checkout_for` for `bind` and
  `close`, `handoff/cli`, `resume/cli`, `region.fetch_region`, `harvest`): `--arc ALPHA` commits and prints `alpha`; a
  name no folder answers to, or a FILE of that name, stays as typed. A path git PRINTED is read by
  `roots.path_git_printed` (one newline off, nothing else); a top that is not UTF-8 and a given `..` work. The message
  of a FAILED git step echoes git's real arguments (ruled: kept). **Left as it is:** a path absent from disk is asked
  on a ref under the given spelling alone (D2, awaiting a ruling); one FILE the index holds under two spellings reads
  dirty until its index is mended; a ref holding a third spelling; T-211 to T-215. Cost on this drive: nothing
  measurable for `st-resume` and a staged handoff, about 50 ms for `st-arc list`. `tests/test_paths_git_is_handed.py`
  (89 cases, about 190 s; its letter-case worlds need a case-insensitive folder) and `tests/test_paths_not_ascii.py`
  (7), rows GP1–GP52 and GN1–GN5. The kept probes `.claude/local/session-arcs-phase3/tools/git-multipath-probe.sh`
  and `git-multipath-extra-probe.sh` measure git itself (index against disk, every call the engine makes, git 2.34
  and Git for Windows): run them before changing what git is handed. The whole run of that session, in order:
  `.claude/local/session-arcs-phase3/reports/T-190-fixes-state.md`.
- **The Phase 3 Exit — MEASURED as one sequence (2026-12-14), ruled (AB-D32), TESTED (2026-12-15).** A cycle
  against a store whose path has spaces; the folder moved (every command refuses naming
  `sessiontracking.root` and `st-tracking init --external <new path>`; after that one command the summary is
  byte for byte the one from before and a run staged BEFORE the move is promoted — the user's ruling of what
  "still works" means); the git data gone, put back, or replaced by a fresh history; a planted conflicted
  copy. `tests/test_store_exit.py`: 63 tests over six worlds, each built once by `built_once` and read as a
  frozen record (70–150 s); the cycle runs on two disks, and an arm SKIPS where its kind of disk is not
  there. Rows EX1–EX32. Two halves of its claims are recorded and NOT asserted — the comment after the
  old-path test says what was measured and where each is caught. Filed, not fixed: T-216 (`init`'s "holds no
  register yet"), T-217 (`--payload` of a file that is gone). The kept probe:
  `.claude/local/session-arcs-phase3/tools/exit-probe.sh --arm D --near <a new empty folder> --engine <src>
  --clauses 1,2`, then `3,4` (about 110 s each); its table: `reports/3-exit-0-measure-report.md`.
- **A checkout finds its own `.tracking/` (T-171; AB-D26, AB-D33) — LANDED 2026-12-16.** With no setting the root is
  `.tracking/` when `.tracking/handoff/registry.yaml` is a file, else `.claude/` (`roots.in_repo_roots`, THE answer;
  no git process). `Roots.source` is `None` for either, so `start --worktree` works and each work tree finds its
  own; `Roots.is_default` still means `.claude/` alone — AB-D10 rests on it. **A folder that cannot be opened is
  refused by every command that resolves a root**, and no folder is chosen (`_holds_a_register`: yes, no, or a
  `RootError`). **Two registers in one checkout** are said in one line, first, where the conflicted copies' warnings
  are (`roots.unread_register_warnings`): the summary, a handoff's stage and promote, `start` / `adopt` / `bind` /
  `close` — NOT by `list`, `--region`, harvest or `--abort` (ruled), not where a setting names the root, not for one
  register under two names (a symlink), and not when another register was named (`--registry`, resume.yaml's
  `registry:`): a loaded `Register` knows its file (`.loaded_from`). AB-D10's refusal has three wordings — a
  setting's, the found root's, a named register's. `init --external` refuses a clone that tracks in either folder;
  resume's two config messages name the files loaded (`steps.LoadedFiles`; T-161). **An UNCOMMITTED register makes
  `.tracking/` the root only in the checkout that holds it:** other work trees read `.claude/` with no warning, so a
  migration commits the register with the files (plan row 5.2). Left: T-221 (what lies under the other folder on a
  ref, or in a staged run), T-222. `tests/test_tracking_folder_found.py` (140 tests, about 17 s), rows LF1–LF55. The
  kept probe: `.claude/local/session-arcs-phase3/tools/layout-probe.sh --part A|B|C|D --base <src> --crude <src>
  [--rows …]` — the same sequence under both folders, and which folder wins.
- **`st-tracking install` (steps 4.1 + 4.6, slice M1; AB-D34, AB-D35) — LANDED 2026-12-17 (`5fbd461`), and still NOT to be run at user level on this machine
  before 5.2: a user-level install would replace the schema-1 `session-handoff` skill llm hands off with until then** (it keeps a
  `.bak`). The rules text and the two skills are the real texts since 2026-12-23 (`assets/rules/`, `assets/skills/`; AB-D40,
  AB-D41). The launcher of this machine runs the checkout. `src/sessiontracking/install/`: `command` (the order of the questions, the exit table in its doc),
  `harnesses` (THE table of paths, files and limits), `reads` (which files a harness READS; the rules placements, `recorded`, the check and
  the warnings all start from it), `placements`, `steps` (one comparison for check and install: what a check calls `same` an install
  leaves), `rules` (the block, imports, one reading of Markdown's code), `repository` (what git is asked; `next` names per file what is not
  committed, as `git -C <top> add …`), `notices`, `tracking`, `profile`, `choose`, `check`. Refused: a v11 repository (the overlay
  installer's), git that gives no answer where a `.git` lies (exit 2 — never "no repository"), a setting that names a folder of the
  repository with no register, a new `.tracking/` git ignores, another branch that holds a register (merge it here), a later block, a
  marker inside quoted code; and, with the home folder already holding the rules, a run in an untracked repository that names no `--profile` (a
  second clone of a company repository would have been written to). Every install command it prints names `--repo-root`. A `CLAUDE.md` it makes beside an `AGENTS.md` starts with `@AGENTS.md`. Tests `tests/test_install_*.py` (four
  files), rows IN1–IN192. The overlay
  installer calls its CHECK in its own process (`install.command.run`; AB-D42, `8b9fa67`); calling the install is the rest
  of M2, after 5.2.
- **The replay tools (step 3.4 slice C; kept, git-ignored, this machine only):**
  `.claude/local/session-arcs-phase3/tools/` — `resume-replay.sh <old-src> <new-src> [--date D]` (the
  five-repository `st-resume` comparison plan row 3.4 owes for any change under `resume/`),
  `inrepo-replay.sh <old-src> <new-src>` (the in-repo SCHEMA-2 proof: one world built by the OLD
  engine — 8 arcs, a session outside any arc, a detached and a `broken` work tree, a `field` role,
  `recent_sessions` capped below its entries — 24 commands under both engines from an empty hashed
  `cwd/`, stdout + stderr + exit code, plus "world unchanged" over the whole world, `.git/` and HOME
  included), `make-external-world.sh <src> [--out <folder outside any repository>]` (one
  external-store world; prints the exact `st-resume` line). Pin the old arm with
  `git archive <sha>` (src + pyproject.toml + tests/conftest.py), never HEAD. Exit 0 only when every
  pair is IDENTICAL, each arm ended as expected and imported its own src, and the two arms imported
  DIFFERENT packages. **A traceback in BOTH arms reads as IDENTICAL** — the replay proves "did not
  move", not "is right". What the world does not reach is listed in `inrepo_replay.py`'s docstring —
  read it before trusting a green. Controls: `reports/3.4-C0-replay-tools-report.md`, beside the tools.
  **`unusable-store-probe.sh <src> [--out F] [--only ids]`** (step 3.2's measurement, 2026-12-11):
  one fresh world per unusable-store state — what `classify_folder` and `check_usable_store` answer,
  each sub-check asked ALONE (git processes counted by a logging shim), and four `st-resume`
  commands per state; exit 1 and `NOT THE STATE IT NAMES` for a state whose builder broke nothing.
  About 4 minutes for the 20 states. Its table is step 3.2's BEFORE: run it again after the build.
- **Two generated views since step 2.2** (`resume/arcviews.py`), as resume.yaml step kinds —
  `arcs` (open arcs on every ref, with N ahead of `origin/HEAD`'s branch / merged / no current
  branch) and `recent_sessions` (`count:`, default 5; newest entries across arcs from this checkout
  plus each open arc's bound branch). Neither is in the shipped `files/resume.yaml` yet (AB-D13).
  `keys.scan_arcs` now costs three git processes whatever the number of refs (0.3 s on 34).
- **Two counting step kinds since step 2.3** (`resume/counts.py`), new kinds of resume.yaml
  `version: 1` — `open_tasks` (`role:` + `line:`; an append role counts its block, a checkoff role
  its whole file) and `ref_keys` (`line:`; ref blocks of git-TRACKED markdown, an opening marker
  alone on its line, one `git grep`). A `line:` is filled by literal replacement of `{count}` and
  `{key}` and checked at load. They replace the two bash `run:` steps, but NOT in the shipped
  `files/resume.yaml` before 5.4 (user ruling). An absent block prints the step's `fallback:`,
  not 0 — and NOTHING when the step has no fallback, so give each one.
- **The watch list is configuration, not code** (step 2.4): two register roles (one shared, one
  arc-scoped, `replace`) and two `region` steps; pinned end to end by `tests/test_watch_list.py`.
  **Rule (user, 2026-12-09), for the skill and the migration, not enforced:** an arc's handoff
  writes the arc's own list; the shared list changes only for what concerns every arc.
- **New test files use the executable-spec style** (user, 2026-12-09, from step 3.4 on;
  `docs/patterns/test-authoring-executable-spec.md`): per test, a story that varies a sequence
  reads `given_ / when_ / then_`; a state-to-verdict family is builder nouns plus one verdict
  predicate; a structural one-off stays imperative and says so. The vocabulary stays INSIDE the
  test file (the mutation tool copies one test file plus `conftest.py`), and a helper must FAIL,
  not ERROR. The 60 older files — and step 3.1's two — are not converted yet.
- **`tests/mutate_goldens.py` constants and row labels share ONE namespace** — a reused name
  silently points rows at another test file (`TW`, step 2.4), a reused label hides a row in the
  output (`CC1`–`CC6`, step 2.3). Grep the file for the name before adding one.
- **A whole-file oficina edit can BREAK a module docstring, not only delete it** (step 2.3): the
  opening quotes became a comment mark in both iterations, so nothing compiled and the loop never
  saw a test. What worked: ask for the part of the file BELOW the frozen header and assemble it.
- **`st-arc` is complete since step 1.8** (`src/sessiontracking/arcs/`, AB-D22): `start
  [--worktree]`, `adopt`, `bind`, `close`, `list`, schema 2 only, each writing subcommand ONE
  commit or nothing. Its launcher is on PATH only after `uv tool install --editable` is re-run.
  Phase 1's exit test is `tests/test_arc_exit.py`. Fixtures use the key `ZZ`: never write an id of
  a live arc key (`P3`) in tracked text — `tests/test_live_key_examples.py` pins it.
- **Key files:** `pyproject.toml`, `src/sessiontracking/`, `tests/`, `manifest.yaml`,
  `files/handoff/run-handoff.sh` (shim), `files/registry.yaml`, `files/resume.yaml`,
  `files/resume.sh` (shim), `files/rotate-session-log.sh`,
  `files/handoff-harvest.sh` (boundary `^chore(session-handoff): session `),
  `files/session-handoff/SKILL.md`.
- **Gotcha (recurring):** never run the installer to "just refresh the engine" without
  `--dry-run` + diff-review — it also reconciles project-level files.
- **Gotcha (SKILL shadow):** a user-level install never touches a project-level `SKILL.md`, so a
  **project-level copy shadows the global and silently stops updating** (`user_files` is NOT
  skip-if-present: a differing copy at the level installed is overwritten, with a `.bak`). llm's was three
  versions stale (documented a `stage_failed` status the CLI never emits). Removed session
  111. Do not create one unless the repo genuinely needs a different skill.
- **Step 4.2's engine slice LANDED 2026-12-22 (`5869561`):** `st-handoff --draft [--arc] [--amend]` (schema 2 only; schema 1
  refuses in one sentence), `st-resume --out` (schema 1 too), one "not tracked" sentence in every reading command, and `init
  --external` refusing another work tree's in-repo register when the clone has no pointer yet (AB-D39). The engine's `!` lines are
  `resume/engine_warning.EngineWarning`. Tests the review asked for and nobody wrote are a task before 5.2. Suite 3531 / 23 skipped;
  table 1525 of 1525.
- **Step 4.2's two texts PLACED 2026-12-23 (`67c8809`; AB-D40):** `assets/skills/session-handoff/SKILL.md` and
  `session-resume/SKILL.md` are the real texts (frontmatter `name` and `description` alone). The handoff text gained one sentence
  the same day (AB-D41 (2)): a project that is not tracked — say so and stop, start no tracking unasked. Before placing, each draft sentence was
  FOLLOWED as worded against the landed engine (`.claude/local/session-arcs-phase3/reports/4.2-18-draft-texts-check.md`):
  the stage takes the `--arc` and the `--amend` its draft was made with; an uncommitted tracking file only warns at the draft; the
  entry needs `session_title`, `summary` and, outside an arc, `next`; a project file already in the index rides into an in-repo
  handoff's commit (T-150). The texts are opaque bytes to the engine and to every test: no test reads their words.
  Suite 3531 passed, 23 skipped, equal file by file to a base copy's; mutation table 1524 of 1525 in the whole run at ten workers — XU12 showed one test red beyond its set, once, and was caught by exactly its set in four re-runs on the candidate (three alone, one ten-wide with the 25 other rows of its test file) and one on the base copy; the cause was not found, a row's log keeping no pytest output.
- **Step 4.3's rules text PLACED 2026-12-23 (`b1fa62f`; AB-D41), reworded after its draft was measured by running, by reading,
  and cross-checked** (`.claude/local/session-arcs-phase3/reports/4.3-0-crosscheck.md` § 5 = the facts; `4.3-0-run-report.md`, `4.3-0-read-report.md`). The DRAFT was false as
  worded on who writes the tracking files and on the skills it names, in a clone under another home; incomplete on where the files are.
  The handoff skill HAD no "not tracked" sentence (it has one now, AB-D41 (2)): followed literally, the refusal's advice installed
  tracking in a repository nobody asked to track. An older block, the stand-in's or v11's, is replaced where it stands and the bytes around it stay.
  **The rules text was NOT opaque to the tests as the two skills are:** `test_install_command.py`'s `and_the_block_edited` renamed
  the literal `resume.sh`, so a text without that word reddened `the-block-by-its-whole-text` (run: 3530 passed, 1 failed on a crude
  copy) and drifted the rows of that file whose set lacks it — MENDED with the landing: `and_the_block_edited` takes its word from
  the text it is given, the middle one of those that stand once in the block, so **no test names a word of the rules text any
  more**. A rewording that puts that word on the text's first or last line (one very long last line) fails the case, in a
  sentence that says so. Suite 3531 passed, 23 skipped, equal file by file to a base copy's; mutation table 1525 of 1525, run whole after the last change.
- **The cloud review of slice A, its mends LANDED (2026-12-24, the session after 169; AB-D44).** U1: the archive folder
  is named to git only while it holds a file (`orchestrator._holds_a_file`). U4: the key scan's `grep` and the fresh
  history's `add` state `--no-literal-pathspecs`. U3, by the user's NAME RULE: `*`, `?`, `[` are no part of an arc's or a
  layout's folder name. New: `tests/test_cloud_review_mends.py` (21 tests, rows CR1–CR13) and, T-232's ground A,
  `tests/test_handoff_draft_pins.py` (33 cases, about 30 s) and `tests/test_gitio_names.py` (8), rows PA1–PA54. Suite 3593
  passed, 23 skipped; mutation table 1592 of 1592 (the candidate, whole). Checked by an agent who had not written the
  mends: no defect; **open from it:** one hand-made or older arc folder named with `*`, `?`, `[` stops every `st-resume`
  summary, and `install --check` then answers `internal_tool_bug` (a task that does not gate step 5.2 — user,
  2026-12-24); the tracking root's own folder name is under no name rule; three tests check less than their names
  and three sentences are not true as worded (one follow-up task).
- **Ground B's rows-only part LANDED the same day (T-262; `3c56312`).** 46 rows — `PBN1`–`PBN12`, `PBO1`–`PBO10`,
  `PBH1`–`PBH11`, `PBK1`–`PBK13` — for 35 decisions a test saw and no row recorded (33 as measured, and `h6` and `h12`,
  which the draft's pins now see); **the table holds 1638 rows.** Written by four small agents, one family each, put
  together and run by the main session: 46 of 46 caught by exactly their sets, stale scan 0, the 1592 older rows
  unchanged row for row. Leads: `h9`, `h10` and `h11` share ONE catching test; `PBO3` goes red by an exception inside
  its test, not by an assertion; `h21`'s row (`PBK10`) uses a drift of its builder's own, run over
  `test_harvest_arc.py` alone.
- **Ground B's TESTS LANDED the same day (T-262; `8c2a9ba`): 21 of the 22 decisions no test saw.** Six new files, one
  small agent each — `test_resume_out_listing.py` (o5 o7 o8 o11 o12), `test_resume_out_refusals.py` (o1 o3 o15b o16
  o17; its `o1` test needs a disk that ignores letter case and SKIPS without one, and `PBF1` then reads as a drift),
  `test_harvest_seed.py` (h1 h2 h3), `test_harvest_notes_reach.py` (h7 h8), `test_not_tracked_pins.py` (r3 r6 r7),
  `test_tracked_by_setting_pins.py` (a3 t2 t4) — 26 cases, and 21 rows (`PBL`, `PBF`, `PBS`, `PBG`, `PBU`, `PBV`);
  **the table holds 1659 rows.** Each agent first showed its decisions still unseen (the unchanged copy green, a
  known drift red). Checked by two agents who wrote none of it, with 58 drifts of their own: every decision pinned on
  its own assertion; four small findings mended by the builders. **Still owed:** `a1` (a cost — one git process less;
  it needs the whole list of processes). **Found on the way, to be filed:** `st-arc` says "not inside a git
  repository" below a broken `.git` and beside a `.git` that is a link to nowhere, where the other commands say "not
  tracked" (beside T-270); `test_harvest_arc.py`'s `Repo.git` runs `git` with the inherited environment whole, and
  `conftest.py` clears the tracking-root variable alone; `test_harvest_seed.py`'s in-process call still inherits an
  exported `XDG_CONFIG_HOME`. **How it was built is a pattern now:** `docs/patterns/small-agent-delegation.md`.
- **Step 5.1 DONE (2026-12-28; `70d6154`): pull request 95 merged — this engine is on `master`.** At the merged
  commit the repository's six suites gave 4,526 passed (this package 3,621 passed, 21 skipped, in the checkout).
  **Then the ten candidates of T-263 that llm's migration meets through its own commands were RUN** — three small
  verifiers in scratch worlds, a read-only checker after each, every row run again by the main session: all ten
  reproduce, and none is met by the migration itself. **Until their mends** (T-282 to T-284, ONE slice after step 5.2
  and before 5.4 — the user): **nothing but entries goes into a `sessions/` folder** — a file named
  `2026-12-24-notes.md` there makes the next entry number 2027, for good, with no message (outside an arc the handoff
  is refused, and the remedy its refusal prints brings the same number); **a `checkoffs` value keeps its brackets** —
  `checkoffs: T-1`, or a comment after the list, is dropped without a word under `committed` (look for `done` among the
  answer's `regions`); and a slip in a hand-written register or `resume.yaml` (a misspelled `locator:`, a checklist
  role in a step, `count: "5"`, an empty `filters:`), or an empty `--title`, is answered by a traceback or by "report
  this", nothing written. **Also shown:** "merged into origin/main" said of an OPEN arc that lives on the default
  branch, after every push (T-285); on a branch cut before tracking began `install --check` says to move
  `.tracking/local/` out — which strands a staged handoff — or to merge the first ref by name (T-286; step 5.3 merges
  master first and meets neither); the file of a read-only role counts as one the handoff uses, so an untracked
  look-alike beside it refuses every handoff (T-287, a ruling). **The tools** (git-ignored, this machine):
  `.claude/local/session-arcs-phase3/tools/T-263-repro/` — `world/mkworld.sh <src>` builds a schema-2 IN-REPO world
  over the kept `worldlib` in about 11 s and prints the copy it imported; each `repro.sh <id>` prints one row per
  command and never asserts. Their `SRC` names the tree of `70d6154` in a scratch folder: re-point a COPY at a mended
  tree to close a finding.
- **Deferred:** local-model Placer (E1–E2) fills the value-only payload schema;
  Increment-4 separate-window synthesis (documented only); **T-83** install-time baseline
  (`docs/plans/overlay-install-baseline.md`).

## Deeper Memory → KNOWLEDGE.md

Concept-organized semantic memory: pipeline map, the register (safety boundary +
customization seam), invariants, payload contract, CLI + failure taxonomy, storage
topology, distribution, operational hazards. Each section is `ref:`-keyed and ends with
"Source / more detail" pointers.
