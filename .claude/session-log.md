# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–3 BUILT; Phase 4 — 4.1 M1 landed, 4.2's engine slice landed (its two skill texts left); order 4.2 → 4.3 → M2's --verify → 5.1 → 5.2 (AB-D38); oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-22 — Session 166: Session-arcs v12 — step 4.2's engine slice LANDED (`5869561`) — `st-handoff --draft`, `st-resume --out`, one "not tracked" sentence, AB-D39's init guard — checked by agents in four rounds, the whole table 1525 of 1525

---
## 2026-12-22 - Session 166: Session-arcs v12 — step 4.2's engine slice LANDED (`5869561`) — `st-handoff --draft`, `st-resume --out`, one "not tracked" sentence, AB-D39's init guard — checked by agents in four rounds, the whole table 1525 of 1525

### Context

A new conversation after `/clear`, on session 165's Next. The user's word: subagents do tasks and coding (Opus or Sonnet, not Fable), scoped, told what to read, their memory suggestions judged by the main session; the advisor free to use; Ultracode when it makes sense. Session 165's part-1 builder had stopped at 01:07 on 2026-12-18 with its report half written — the machine had been shut down then (`journalctl --list-boots`), not a safeguards stop.

### What Was Done

- **Part 1 finished by the main session:** the candidate saved as a patch (`.claude/local/session-arcs-phase3/candidates/4.2-engine-slice/`), its 153 unrun mutation rows run, GP28's expected set restored (mend 9 prints git's own names).
- **A round of five agents, then three verifiers:** two test builders in copies of their own, three checkers on a frozen copy. **Both TEST builders were stopped by safeguards** (6b: `reasoning_extraction`, request `req_011CiFEktnGk3vwTrgwyLLfm`; 6a: a classifier, no category) — not relaunched, their copies untouched. The checkers ran through: 30 findings, every one reproduced by its verifier, 7 more found; K1 held (the built `--draft` over the five repositories' real text: 15 worlds, 105 one-region edits, each written alone); K11 held (schema 1 identical but for argparse's text and traceback line numbers).
- **Three mend rounds, each checked by an agent who had not read the builder's report:** 4.2-10 (six fixes — "commits came since" by the seed's own rule and `is_ancestor` first, every engine `!` line repeated by `--out` via `EngineWarning`, "not tracked" outside a work tree, T-217 offering only what runs, `--draft --amend` with no task block, git's status failure a refusal — and AB-D39's guard), 4.2-12 (the guard only where the clone has no pointer yet; two sentences), 4.2-14 (the guard's refusal names both ways on). No agent was stopped after the advisor was taken out of the briefs.
- **The final gate on the last tree:** suite 3531 passed, 23 skipped (89 files); the whole mutation table 1525 of 1525, run only after the last change of `src/` (a 599-row run on the copy before was stopped and restarted); schema 1 again byte-identical in five repositories — the handoff sequence, `st-harvest` with its git processes, `st-resume`, `st-arc`, `st-rotate` — against a two-run and two changed-engine controls; the traceback differs in line numbers only.
- **Landed** by a script that refused unless every live file was as committed (40 files: 9 new, 31 changed): `5869561`; docs `dfe9150` (plan row 4.2, AB-D39, the lessons in the package's KNOWLEDGE.md); memories `1c99d86`. The changed sentences, all 59 (19 a schema-1 repository can see), are listed for the user in `.claude/local/session-arcs-phase3/reports/4.2-17-sentences.md`.

### Decisions Made

- **AB-D39 (user):** `st-tracking init --external` refuses when ANOTHER WORK TREE of a clone with no pointer yet holds an in-repo register, naming two ways on, both the user's choice (remove that work tree; or set the pointer by hand, then init again). No scan of branches: the user asked whether it was overengineering, and the cost was the code and tests, not the 0.5–8 s it ran; the "not tracked" sentence tells an old branch to merge the newer one.
- **Tests the review asked for and nobody wrote:** a task (T-232), before 5.2 — the user's word, after the two stops.
- **The checks' pre-existing or corner findings:** one task (T-233), each with the report that holds its run.

### Next

- **Step 4.2's two texts** — the `session-handoff` and `session-resume` skills (drafts: `.claude/local/session-arcs-phase3/4.2-proposal.md` § "Draft texts"), on the user's word; then 4.3, M2's `--verify` part, 5.1, 5.2.

### Gotchas

- **A whole mutation table is valid only after the LAST change of `src/`:** every row copies all of `src/`, so a change in `roots.py` can move a row over another test file.
- **A queue of one job per test file and per row, slowest first** (`/mnt/i/workspaces/tmp/st-166.xPE1vz/ntools/gate.py`) ran the suite in 5.2 minutes and 1525 rows in 86; ten fixed groups of rows had idled behind their slowest file.
- **`xargs` cannot run `command`** (a shell builtin): `find … -exec sed -i … {} +` instead.
