# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–3 BUILT; Phase 4 — 4.1 M1 landed, 4.2's engine slice built and reviewed in a copy (not landed); order now 4.2 → 4.3 → M2's --verify → 5.1 → 5.2 (AB-D38); oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-17 — Session 165: Session-arcs v12 — step 4.2 RULED (AB-D36–AB-D38), its engine slice (`st-handoff --draft`, `st-resume --out`, not tracked) BUILT in a copy and REVIEWED; the review's code mends running; not landed

---
## 2026-12-17 - Session 165: Session-arcs v12 — step 4.2 RULED (AB-D36–AB-D38), its engine slice (`st-handoff --draft`, `st-resume --out`, not tracked) BUILT in a copy and REVIEWED; the review's code mends running; not landed

### Context

A new conversation after `/clear`, on session 164's Next (three rulings on `4.2-proposal.md`). The user's word: subagents do tasks and coding (Opus or Sonnet, not Fable), scoped, told what to read, their memory suggestions judged by the main session; the advisor free to use; Ultracode on.

### What Was Done

- **AB-D36 (user):** `st-handoff --draft` — the engine writes the draft; the two working rules leave the packaged rules text ("next phase", reworded, now in the user's GLOBAL `~/.claude/CLAUDE.md` with two more bullets; "step-by-step configuration" dropped); a session resumes when asked.
- **AB-D37 (user):** `--draft` is SCHEMA 2 ONLY — every schema-1 command answers byte-identically; draft and `--out` file in `<root>/local/`; `--draft` WARNS on uncommitted tracking files and the STAGE refuses (T-227 (a)); a pending run refuses `--draft`, a second draft overwrites only an untouched one; one "not tracked" sentence for every `st-*` command. Amended after the review (Claude's, told).
- **AB-D38 (user):** llm keeps handing off on schema 1 until it migrates; order 4.2 → 4.3 → M2's `--verify` part → 5.1 → 5.2, then the rest of Phase 4.
- **Measured first** (one agent + a cross-checker, `reports/4.2-1-*`): a crude draft round-trips every real region of the five repositories; nothing compared a block with its region (an EMPTY region was rewritten as a blank line); T-148 reproduced; a `## role:` line inside a region cuts it silently. Kept oracle: `tools/draft-oracle-4.2-1/`.
- **Built in a copy** (`/mnt/i/workspaces/tmp/st-42b.EGfybw/work`, base `e70cf16`): contract 1 (`handoff/draft.py`, left-out rule at stage and promote, T-227 (a)–(e), T-217) and contract 2 (`st-resume --out`, `roots.check_tracked`), two mend rounds. On the frozen candidate: suite 3379 passed, 23 skipped; the whole table 1436 of 1436; schema 1 byte-identical in every replay.
- **Reviewed** (four reviewers by question, a verifier each, a critic; `reports/4.2-4-*`): the core holds; about twenty small defects of the change and weak tests (26 drifts, many unseen). Part 1 of the mends (code, `briefs/4.2-5-mend-code.md`) was RUNNING at this handoff.

### Decisions Made

- **Claude's, told:** two roles on one span WARN; the register-changed clause drops the schema version; argparse's usage text is the one schema-1 difference; a register named only by `resume.yaml`'s `registry:` key is "not tracked" (the old `st-handoff` could not hand off there); T-227 (g) and (h) stay filed.

### Next

- **Read `reports/4.2-5-mend-code-report.md`** (part 1 may still be running or finished), then launch part 2 (`briefs/4.2-6-mend-tests.md`), then ONE checker on the closed mend list — the real-text draft checkpoint (K1) and the schema-1 replay with a BASE×BASE control (K11) — then freeze, suite and whole table, the changed-sentences list for the user from the final tree's diff, and the landing on the user's word.
- Then 4.3 (rules text) and the two skills' text, M2's `--verify` part, 5.1, 5.2.

### Gotchas

- **Every agent broke "one tool call per response" and "foreground only"** despite briefs restating it — none was stopped.
- **Parallel Edits to one file** are a risk: verify both landed (done three times, all landed).
- **A guard redefines old fixtures:** "not tracked" turned 37 older tests' register-less worlds into refusals; giving them a register kept what they prove.
