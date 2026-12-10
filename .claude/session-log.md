# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–2 built; Phase 3 (the external store) under way, step 3.1 (st-tracking init --external) and step 3.4 slices A (the handoff) and B (st-arc) built and pushed on feat/session-arcs; next 3.4 slice C (st-resume, brief written), then what is left of 3.2, 3.3 and the Exit, with T-177 before the Exit; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-10 — Session 152: Session-arcs v12 — step 3.4 slice B — st-arc against an external store, built and reviewed twice; slice C prepared; T-172 to T-180 filed

---
## 2026-12-10 - Session 152: Session-arcs v12 — step 3.4 slice B — st-arc against an external store, built and reviewed twice; slice C prepared; T-172 to T-180 filed

### Context

Resumed on feat/session-arcs after session 151 with "let's continue the session tracking changes work". The user said to do the coding through subagents, to scope each one with the files to read (the convention documents, the memory files), to have them propose memory updates for the main session to judge, and warned that last session's agents had not followed the convention files. Ultracode was turned on mid-session; near the end the usage limit was reached and the user asked for no Fable subagents.

### What Was Done

- feat(session-tracking): st-arc runs against an external store (step 3.4, slice B) — da0ee55: two adapters in lifecycle.Checkout, keys.refs_hold_arcs as the one answer to "can a ref hold an arc", check_new_arc taking the roots as its one input, the KEY-N scan over project and store, start --worktree allowed there, bind sharing adopt's unborn-branch guard
- docs(session-arcs): step 3.4 slice B, its two reviews, tasks T-172 to T-180 — 1ae05a2: plan row 3.4 and the status line, package QUICK.md and KNOWLEDGE.md (five new hazards, one stale line corrected), an index row for tests/test_arc_external.py
- docs(memories): session 152 in the repo's quick memory — a33e992
- Pushed at the user's word: session 151's two local commits (AB-D26 and the amend), early in the session
- The build, in order: the main session read all four convention documents itself before reviewing anything; an Opus subagent built the slice on the brief written in session 151; a Fable reviewer told NOT to read the builder's report found 8 defects and several test gaps, each reproduced; a Fable subagent fixed them (F1–F9); a second review ran as a workflow — three finders on a frozen snapshot, one reproduce-or-refute agent per finding — and found no defect in what ships and four blind verdicts in the new test file; an Opus subagent closed those (G1–G7) and pinned the one in-repo answer that moved (G8)
- Verified by the main session, not taken from any report: the package suite three times (2044, 2056, 2063 passed; 21 skipped each), the whole mutation table three times (715/715, 729/729, 740/740), the in-repo replay twice, the AST body-line count, the first reviewer's 79 probes re-run against the fixed tree, the two existing test files' diffs read for a weakened assertion
- Slice C prepared and not built: a five-agent read-only reconnaissance (Opus) saved as .claude/local/session-arcs-phase3/reports/3.4-C-recon.md, and the brief .claude/local/session-arcs-phase3/briefs/3.4-C-st-resume.md
- Filed in tasks.md: T-172 (mutation tool: row selection and a changed-files-to-rows mapping, toward CI — the user's question), T-173 to T-176 from the first review, T-177 to T-180 from the second; T-174 extended twice
- 14 local-coder verdicts from three subagents relayed in the main session's final messages and confirmed captured in calls.jsonl

### Decisions Made

- The user: push session 151's two commits; file the mutation-tool task; "you may use fable subagents", later "don't use fable subagents for now" (close to the limit); "Commit, handoff, push"
- The main session's, revisitable: the in-repo answer of bind after git checkout --orphan moved from arc_error ("not committed on branch") to branch_error ("has no commit yet") — accepted because bind now shares adopt's guard, pinned by a test and row SB24
- check_new_arc takes the Roots as its one input — the fix agent's shape, kept over the first reviewer's store=None, with which both failure modes stayed writable
- elsewhere.records_on_refs lost the on_refs flag (no caller passed it); the AB-D23 question is asked in one place, lifecycle._news_elsewhere
- The usable-store check in st-resume is NOT slice C: it belongs to what is left of step 3.2 and will invert two existing tests, so it gets its own slice
- In slice C's brief, Claude's choice and not ruled: under an external root zero commits ahead prints "0 ahead of origin/main" and "merged" is not claimed
- Stop rule used for the second review: only a reproduced defect inside the slice's contract changes the commit; everything else becomes a task (T-177 to T-180)
- Under the usage limit: subagents on Opus, no further review workflow without asking

### Next

- Step 3.4 slice C, st-resume against an external store, on the user's go-ahead — dispatch the written brief to an Opus subagent with the day's baseline: 2063 passed, 21 skipped; 740 rows
- Then what is left of 3.2 (the usable-store check and the "!" line in st-resume), 3.3, the Exit — with T-177 (an inherited GIT_DIR) before the Exit
- Ask the user to rule: T-173, T-174, the proposed row 4.7, the in-repo bind answer, slice C's zero-ahead wording
- T-164 and T-165: the test-style ruling's backlog
- st-tracking is not on PATH until uv tool install --editable overlays/session-tracking is re-run — the user's call

### Gotchas

- 45 of 45 mutation rows passed while an unanchored reviewer found eight defects: a row proves one written drift is caught; it cannot say a sentence is false, a verdict is blind, or a call has no row
- A verdict's name is a claim: "changes nothing" compared files only, then "one commit" counted along the current branch only, then an empty folder was invisible to both git and the file list — each was found by a mutation, none by a green run
- The mutation table reads the live files row by row: do not edit src/ or tests/ while it runs; a subagent dispatched meanwhile was told to wait for the log's exit= line before its first edit
- The whole table takes about 45 minutes at 740 rows, about 3 seconds a row
- Workflow agents inherit the session's model AND effort: with effort at xhigh, pin model and effort on every agent() call
- The five-agent reconnaissance cost about 895k subagent tokens, more than the build (495k): three agents built the same scratch worlds — give the measuring to one
- st-resume has no --verify flag (the main session asked the reconnaissance to test one; argparse rejects it) — --verify is the installer's
- The scripts that ran the five-repository st-resume comparison are gone with their session scratchpads; all five repositories are schema 1, so that comparison never reaches the two generated views
- git switch --orphan empties the work tree (in-repo: no register, "File not found"); git checkout --orphan keeps the files and reaches the command's own checks
- A stopped subagent leaves its opening notes in the report file: the next agent was told to overwrite them
- Scratch folders left in place under /mnt/i/workspaces/tmp: st-34b.*, st-34b2.*, st-34b3.*, st-34b-review.*, st-34b-rev2.*, st-34b-snap.uCgQoz (the frozen snapshot), st-34b-replay.*, st-34c-recon.* (slice C's probes)
