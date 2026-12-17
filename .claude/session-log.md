# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs) — Phases 0–3 BUILT; Phase 4 — T-171, row 4.7 and `st-tracking install` (4.1 + 4.6, slice M1) landed; 4.2 and 4.3 measured, not ruled; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-17 — Session 164: Session-arcs v12 — `st-tracking install` LANDED — steps 4.1 and 4.6, slice M1 (AB-D35) — reviewed, mended three times, checked; steps 4.2 and 4.3 measured, three rulings open; the mutation table 1372 of 1372

---
## 2026-12-17 - Session 164: Session-arcs v12 — `st-tracking install` LANDED — steps 4.1 and 4.6, slice M1 (AB-D35) — reviewed, mended three times, checked; steps 4.2 and 4.3 measured, three rulings open; the mutation table 1372 of 1372

### Context

A new conversation after `/clear`, on session 163's Next. The user's word: subagents do the tasks and the coding (not Fable), scoped, told what to read, their memory suggestions judged by the main session; the advisor free to use; Ultracode on. Last words: land it, commit, hand off when the runs end clean.

### What Was Done

- **`st-tracking install` LANDED (`5fbd461`):** the package `sessiontracking/install/` (14 modules) with four test files and rows IN1–IN192: it places the rules block, the two skills and, in a repository with no register, a new `.tracking/`, for both profiles and both harnesses, and commits nothing. The texts it places are STAND-INS until steps 4.2 and 4.3.
- **How it went:** three reviewers split by question (the checkout; the rules files over a SEQUENCE of installs; what the tests see) on a frozen copy, a verifier each — three serious defects, about eight moderate, 57 one-line drifts no install test saw; two builders one after the other; four checkers and a verifier, who found six more to mend; a third builder and two last checkers. The builder of the last session was in none of it. Baselines ran beside every step, and the suite and the whole table once more on the version that was judged: 3226 passed with 23 skipped (a copy), 1372 of 1372.
- **One cause under most of it:** the command checked the files it WROTE, while what counts is what a harness READS. `install/reads.py` is now the one answer to that, and the placements, the check, `recorded` and the warnings start from it.
- **Steps 4.2 and 4.3 MEASURED** (four agents, a cross-check; `reports/4.2-0-*.md`): today's handoff skill holds word for word in 14 of 59 statements across the four layouts, and its own example payload is refused on every arc; of 297 recorded handoffs 20 were refused, 16 of them for two causes; 62 % of what is written into the replaced regions is the previous text typed again; Claude Code shows about 30,000 characters of a command's output and llm's resume is 150,753 bytes. The proposal with draft texts: `4.2-proposal.md`.
- **T-208's cause named:** `ref-lookup.sh` itself — a single key, a glob and `--list` lack the two rules `--paths` has, so `ref-lookup.sh current-status` answers from a review report; three of 221 keys land on the wrong file. The entry says where to mend it; nothing is mended.
- The 14 commits of sessions 160 to 163 were pushed at the user's word.

### Decisions Made

- **The user's (AB-D35), two:** a `CLAUDE.md` the install makes beside an `AGENTS.md` starts with `@AGENTS.md`; an install in a work tree whose branch lacks a register another branch holds is refused, the remedy a merge.
- **Claude's, told, not ruled:** what a check calls `same` an install leaves; with the home folder already holding the rules, an install in an untracked repository with no `--profile` stops and asks which is meant (a second clone of a company repository would have been written to); a branch already merged here does not count as "another branch"; what Codex will not read is warned of, never refused.
- **Open, three (asked 2026-12-16, not answered):** a command that writes the handoff's draft, `st-handoff --draft`; the two working rules leave the packaged rules text; a session resumes when asked, not at every start.

### Next

- **The three rulings on `4.2-proposal.md`** (`.claude/local/session-arcs-phase3/`), then step 4.2's engine piece, the two skills and 4.3's rules text.
- **Slice M2:** the overlay installer recognizes a schema-2 repository and calls `st-tracking install`, reading its JSON; `agent_targets` deleted; T-225 decided with it.
- **Do not run `st-tracking install` on a real project before 4.2 and 4.3:** the rules text and the `session-resume` skill it places are stand-ins.
- **Before 5.2:** the ruling on lines of work already open (T-224).
- **Not pushed:** this session's commits.

### Gotchas

- **A probe with no arm that must say the opposite is no probe:** three worlds answered NONE, the control too — a `claude -p` started inside a session loads no instruction file of its folder (T-228).
- **The disk ignores letter case for helper files too:** a file `FINAL` beside a folder `final/` is the folder.
- **A list called closed is a claim:** a reviewer's 98 decisions left out seven, a checker's 55 left out six of ten tried.
- **What a tool prints as the remedy is run as printed:** two of the last six defects were in a sentence, not in a write.
