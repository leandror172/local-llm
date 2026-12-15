# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–3 BUILT (Phase 3, the external store, its Exit tested and landed 2026-12-15; AB-D32); next Phase 4 (install and harnesses) on the user's go-ahead, T-171 first; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-15 — Session 161: Session-arcs v12 — the Phase 3 Exit LANDED, Phase 3 is BUILT — `st-harvest --arc` asks whether the store can be used, the Exit has its own test; both reviewed, mended and checked; the mutation table 1097 of 1097

---
## 2026-12-15 - Session 161: Session-arcs v12 — the Phase 3 Exit LANDED, Phase 3 is BUILT — `st-harvest --arc` asks whether the store can be used, the Exit has its own test; both reviewed, mended and checked; the mutation table 1097 of 1097

### Context

A new conversation after `/clear`, continuing the session-tracking work from session 160's Next: two agents had been cut off by a network drop. The user's word mid-task: subagents do the tasks and the coding (model and effort the main session's choice, NOT Fable), each scoped and told what to read, their `.memories` suggestions judged by the main session; the advisor is free to use; ultracode was switched on part-way.

### What Was Done

- **The Phase 3 Exit LANDED (`4c00c1d`; the plan and the package's memories `93b1aef`; the root quick memory `97400da`) — Phase 3 is BUILT.** Landed in one step by a guarded script, after the user's "yes"; both new test files, the live-key scan and the other harvest tests then passed in the checkout.
- **Step 0b reviewed** by a fresh Opus agent on the same contract plus an addendum, the cut-off reviewer's tools given as leads (`.claude/local/session-arcs-phase3/reports/3-exit-0b-harvest-review-2.md`): 43 states of a store and 36 spellings of the project on both engines, 19 drifts — no defect of the change, nothing else moved. Three blind verdicts of its test file, each re-run by the main session.
- **Step 0c — those three mended** (`briefs/3-exit-0c-harvest-tests-mend.md`; an Opus mender, then a checker who had not read its report): "nothing was written" now lists the whole scratch world, `.git` folders included; two stories and a control added; 43 tests, rows HS1–HS19. The checker found one hole (an `index` in `.git/logs/` was left out), fixed by the main session in its own candidate and shown.
- **The Exit's test finished** by an Opus builder in the cut-off one's copy — `tests/test_store_exit.py`, 63 tests over six worlds each built once — and **reviewed by a workflow of seven Opus agents**: three reviewers split by question, a verifier each, a critic. Thirteen findings, all about the test file, none refuted. Ten mends decided by the main session (`briefs/3-exit-2-test-mend.md`), applied by one agent, checked by another; four sentences put right by the main session. Rows EX1–EX32.
- **The numbers, all the main session's own runs:** the suite on a copy of the tree that landed 2768 passed, 23 skipped; the mutation table 1097 of 1097 — the 1046 older rows in one whole run (six groups, 93 minutes), the 51 HS and EX rows on the final files, `src/` byte-equal between the two; the in-repo replay 24 of 24 and the five repositories 5 of 5 identical.
- **Nine local-coder verdicts of the builder recorded** by feeding its `verdicts.md` to `.claude/hooks/verdict-capture.py` as a one-message transcript (540 → 549 records).

### Decisions Made

- **The user's:** land it, with the five choices told: the test pins mended BEFORE the landing (s157 had landed without such pins); two halves of the Exit's claims recorded by its test and not asserted; harvest still silent on a conflicted copy, its first line unlike `st-resume`'s for an arc the store lacks and for a missing `resume.yaml`; the rename of an older test left to T-218; the stale-base finding filed (T-219).
- **The user's, for every later session:** subagents run on Opus or Sonnet, not Fable (it replaces the word of 2026-12-10).
- **Claude's:** the readers' expected sentence is spelled from the record (the git data's path, the mending command), not taken from `--region`'s answer as the review proposed — that only moves the coupling; no assertion for the half no one-edit drift can redden, its comment names where it is caught.

### Next

- **Phase 4 — install and harnesses — only on the user's go-ahead.** First **T-171** (AB-D26: the root resolver looks for `<checkout>/.tracking/` holding a register), its own slice before step 4.1, with the previous-engine replay and the five-repository comparison: every repository on this machine runs that resolver.
- **The ruling Phase 4 needs: the PROPOSED row 4.7** — should `st-tracking init --external` seed a starter register and files into a store it CREATES? Claude's lean is yes: a new store is empty today and every other command answers "File not found" there, which is how the work laptop would start (5.5).
- **Not pushed:** session 160's handoff commit, this session's three and this handoff's.

### Gotchas

- A workflow's notification cuts its result: read a checker's `must_change` from its REPORT, whole — I acted on the first item of a cut list and the advisor caught it (there was no second, by luck).
- A driver that captures with `contextlib.redirect_stdout` in threads loses results (the redirect is process-wide): of four drifts run side by side one block came out, with no name on it. One process per drift, and count the answers first.
- `tests/conftest.py`'s launchers are POSIX shell scripts, so no test that drives the commands runs on native Windows (review B, read not run) — Phase 4.5 and 5.5 meet it.
- `A=$(command ls -t … | head -n 1)` hands back the file name WITH a size after it: the rtk hook rewrites `ls` inside a command substitution in spite of `command` (the same call outside one is exact). Use `printf '%s\n' <glob>`.
