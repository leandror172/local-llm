# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–2 built; Phase 3 (the external store) under way, step 3.1 (st-tracking init --external) and step 3.4 (the handoff, st-arc and st-resume against an external store) built and pushed on feat/session-arcs; next what is left of 3.2 (the usable-store check in st-resume, with T-185), then 3.3 and the Exit, with T-177 before the Exit; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-11 — Session 153: Session-arcs v12 — step 3.4 slice C — st-resume against an external store, built and reviewed; row 3.4 built; replay tools kept; T-181 to T-189 filed

---
## 2026-12-11 - Session 153: Session-arcs v12 — step 3.4 slice C — st-resume against an external store, built and reviewed; row 3.4 built; replay tools kept; T-181 to T-189 filed

### Context

Resumed on feat/session-arcs after session 152 with "let's continue the session tracking changes work", Ultracode on and the model set to Fable. Mid-turn the user said: free to use the advisor; use subagents for the tasks and the coding, the model the main session's choice, Fable included; scope them and tell them which files to read (local-model-conventions.md, the code standards, the .memories files); part of their output is suggestions for .memories, which the main session judges and applies; GPU and local models available. Later, shown the review's result and two open choices: "after this, commit, handoff, push".

### What Was Done

- feat(session-tracking): st-resume runs against an external store (step 3.4, slice C) — 40b87d2: keys.refs_hold_arcs asked once per schema-2 summary in resume/cli._build_context and carried as a keyword to three readers (arcviews._scan_and_refs, arcviews._ref_holding_its_entries, arcref.arc_on_a_ref); the folder alone read under an external root; "0 ahead", never "merged", at zero commits ahead there; tests/test_resume_external.py (34 tests, both layouts); rows XR1–XR26
- docs(session-arcs): step 3.4 slice C, its review, tasks T-181 to T-189 — 1609d9b: plan row 3.4 (slice C's note), the status line, row 3.2 (what is left of it and the case it must pin); package QUICK.md and KNOWLEDGE.md (nine new hazards, the pipeline map, two new QUICK bullets, a header that no longer claims 30 lines); an index row for tests/test_resume_external.py; tasks T-181 to T-189
- docs(memories): session 153 in the repo's quick memory — 452f979
- The order of work: the baseline (2063 passed, 21 skipped) and the brief's premises checked against the tree; workflow 1 — three kept measuring tools under .claude/local/session-arcs-phase3/tools/ built by one Opus agent, attacked by an independent checker in two rounds, fixed after each (the second fix ran beside the build); the main session's own positive control; workflow 2 — one Fable builder on session 152's brief plus dispatch addenda; the main session re-derived the delivery; workflow 3 — three Fable reviewers on a frozen snapshot, none shown the builder's report, and six Opus reproducers; workflow 4 — one Opus fix agent, nine items; the main session's runs after the last edit; the docs; three commits
- Verified by the main session, not taken from any report: the package suite four times (2063; 2092 twice; 2097 — 21 skipped each); the whole mutation table once after the last edit (766/766, 56 minutes) and 66 rows after the build; a staleness scan of every row twice (0 stale, no duplicate label); the scope diff; the body-line count (no function grew, none new over 15); the new test file against d8901d2 twice (14 red and 15 green, then 16 and 18 after the fix round); both replays three times (two copies of d8901d2; after the build; after the fix round — every line IDENTICAL, the world unchanged); all 48 src files compiled with docstrings stripped against the pre-fix snapshot (no code object differs); run-all-tests.sh exit 0
- Memory suggestions judged: about seventeen from six agents merged into nine hazards and one corrected hazard in the package KNOWLEDGE.md and into QUICK.md; the reviewers' purely operational tips (scratch-folder speed, shell habits) left out
- 26 local-coder verdict blocks relayed in the main session's final messages: the tools' 4, the builder's 14, the reviewers' 3, the fix round's 5 — the first 21 confirmed captured in calls.jsonl before this handoff
- Not done: nothing of step 3.2; the hf-space context copy of the package KNOWLEDGE.md not refreshed; the LTG index not refreshed (the post-commit hook says 14 changed, 25 added)

### Decisions Made

- The user: the advisor is free to use; subagents do the tasks and the coding, the model the main session's choice, Fable included; briefs name the files to read; a subagent's report carries memory suggestions and the main session judges and applies them; local models are to be used; "after this, commit, handoff, push"
- Claude's, NOT ruled — the user was shown both and answered with the commit instruction: (1) under an external root zero commits ahead prints "0 ahead of origin/main" and "merged" is never claimed (the builder's alternative: zero ahead and the arc has a session entry → "merged"); (2) an in-repo root configured by an absolute path, seen from a linked work tree, is left to step 3.2 (T-185) although the slice turned its crash into a quiet wrong answer
- The measuring tools were split from the builder and built first: an instrument written by the builder it measures is not independent (the advisor's advice, taken)
- No third adversarial round on the tools: round 2's eight findings were closed by one agent and checked with the checker's own reproductions
- The stop rule for the review: only what is confirmed against the slice changes the commit; what is pre-existing on both engines becomes a task (T-181 to T-184)
- Context.refs_hold_arcs keeps its default, because three older test helpers build a Context without it and the slice changed no existing test; it is pinned by a test and becomes required with T-186
- st-harvest --arc was not rebuilt for slice C: two existing tests run it under an external root (test_handoff_external.py — test_harvest_lists_exactly_the_project_commits_made_after_the_handoff; test_arc_external.py — test_a_started_arc_takes_a_handoff_and_harvest_follows_its_last_handoff_head); outside an arc it has no boundary there (T-166)
- Models: Fable for the builder and the three reviewers, Opus for the tools, the reproducers and the fix round; effort high, pinned on every agent() call

### Next

- Step 3.2 — what is left of it: the usable-store check in st-resume — on the user's go-ahead; write its brief first (plan row 3.2; .claude/local/session-arcs-phase3/reports/3.4-C-report.md section 9; T-185; T-175); the day's baseline: 2097 passed, 21 skipped; 766 rows
- Then 3.3 (the conflict-copy check), the Exit — with T-177 (an inherited GIT_DIR) before the Exit
- Ask the user to rule: slice C's zero-ahead wording; T-185 left to 3.2; refuse or warn for each kind of unusable store in st-resume, and whether --region adopts the check; T-173, T-174, the proposed row 4.7, the in-repo bind answer
- T-164 and T-165, with T-186: the test-style ruling's backlog
- st-tracking is not on PATH until uv tool install --editable overlays/session-tracking is re-run — the user's call

### Gotchas

- A forced-answer control reaches only the readers before the first crash: "refs hold arcs" forced under an external root raised in the scan, so two readers further on were never reached and a path-derived second definition survived 29 of 29 tests — add the mirror control
- A case on a "not this slice" list is excused only while it fails the same way: the old engine crashed on a configured in-repo root seen from a linked work tree, the slice made st-resume answer it as a store (T-185)
- An adversarial checker has no natural last round: two rounds on the measuring tools cost about 1.3M subagent tokens, more than twice the build — set the stop rule before dispatch
- The builder ran the in-repo replay while that tool was still being hardened (24 commands where its first version had 9, then 23): its evidence was against a tool state that no longer existed — the main session re-ran both replays on the final tools
- A fix round that adds tests to a file mutation rows already run re-derives every row of that file first: 9 of the 18 XR sets changed
- The whole mutation table now takes about 56 minutes: the 26 XR rows each run a 30–50 s test file
- One reproducer ran a relative rm -f inside its own scratch copy, against the no-delete rule, and said so in its report (3.4-C-review-repro-C1.md); by its account nothing outside that copy was touched
- Still blind, said in the reports: the two "no repository" tests do not snapshot the plain folder --repo-root names; a key in the STORE's own git config is unseen by "nothing was written"; the tools' hardening lost one reach (log_next with no entry outside any arc) and lists it in inrepo_replay.py's docstring
- A cd inside a Bash call moves the session's working directory for later calls: use absolute paths in every call
- Scratch folders left in place under /mnt/i/workspaces/tmp: st-34c-main.0U7xCf (the main session's archives and logs), st-34c-snap.7DtDOl (the frozen snapshot), st-34c.* (the builder's), st-34c2.* (the fix round's), st-34c-rev.*, st-34c-A1.*, st-34c-A2.* and st-34c-repro-c1-logs (the reviewers'), st-34c-tools.*, st-34c-check.*, st-34c-fix.* and st-34c-fix2.* (the tools')
