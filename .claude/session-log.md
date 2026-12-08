# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phase 1 built and pushed on feat/session-arcs (steps 1.1–1.8, AB-D23); Phase 2 (the read side) waits for the user's go-ahead; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-07 — Session 147: Session-arcs v12 Phase 1 BUILT — step 1.7 (per-arc tasks, the schema-2 amend), step 1.8 (st-arc, the exit test); AB-D21, AB-D22, AB-D23

---
## 2026-12-07 - Session 147: Session-arcs v12 Phase 1 BUILT — step 1.7 (per-arc tasks, the schema-2 amend), step 1.8 (st-arc, the exit test); AB-D21, AB-D22, AB-D23

### Context

Resumed at step 1.7. The user took all six leans for it, asked that Opus subagents do the coding from scoped briefs and return memory suggestions, then had the amend boundary fixed, went ahead with 1.8, and agreed a guard for a stale arc branch.

### What Was Done

- Step 1.7 in three slices: the register's task key and task files by property; the id check on filed tasks and the checkoff across every task file; the schema-2 amend
- Harvest no longer takes an amend's commit as its boundary — on every path, schema 1 included
- Step 1.8 in three slices: the key checks and the register-derived arc folder; `st-arc start`, `adopt`, `bind`, `list`; `close` and Phase 1's exit test
- AB-D23: a schema-2 handoff reads the other refs and refuses an arc closed or bound onward by a commit HEAD lacks
- The live key's example ids renamed to a key no arc will take, pinned by a test
- The uv tool reinstalled — `st-arc` and `st-rotate` are now on PATH; the gitignored context copy re-synced
- Measured by the main session: overlays suite 1202 to 1672 (16 skipped), mutation table 204 to 466 re-run whole (472 after AB-D23 is the subagent's run), schema 1 unchanged across the five repos — resume, harvest, the checkoff locator on 631 real ids

### Decisions Made

- AB-D21 (user, six choices): the author writes the task id and the pipeline checks it; the key outside an arc is the register's; a task file is a checkoff role's file; a checkoff reaches every task file; an arc with no task file refuses a filing; amend is a regions-only handoff
- AB-D22 (user, five choices): every writing `st-arc` subcommand makes one commit; the arc folder is derived from the register; `close` closes and then prints; a worktree defaults to a sibling folder; examples that use a live key are renamed
- AB-D23 (user): the handoff consults the other refs — the rule's wording is Claude's
- Left open by the user: whether closing after a merge-back should take one command
- Claude's build choices are listed in each Done note and in AB-D22 — they were not put to the user as questions

### Next

- Phase 2, the read side — only on the user's go-ahead; read the 1.7 and 1.8 Done notes first
- Before it: T-154 (the stale `st-arc close`, the rebase false alarm, the scan's cost) and the one-command close
- The branch is pushed with this handoff; no PR is open; P3 stays parked on feat/p3-d10-freeze

### Gotchas

- A design rule about real files must be measured before it is worded — the task extent was worded first and was wrong on 6 real tasks
- Examples written to test an id scheme used the one live key, so the key no longer passed its own scan
- With a failing post-checkout hook, `git switch` and `git worktree add` take effect and still exit 1 — register the undo before the step and judge by state
- A subagent's test count is a claim — re-run the suite and the mutation table yourself; the table now takes about 20 minutes and must run alone in the background
- A status check that filters out untracked lines cannot see what an agent left behind
- An agent that stops "waiting on its own background work" may still be running a mutation table — do not start the next slice until it reports
- A verdict written inside a subagent's report is not captured — repeat the block in the main session's final message
- `rtk` distorts git counts — use `command git` for any measurement
- The mutation tool copies `src/` per row but its pytest reads the live `tests/` — no edits there while it runs
