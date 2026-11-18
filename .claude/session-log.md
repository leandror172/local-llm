# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): design + build plan done, Phase 0 next; oficina P3 parked on feat/p3-d10-freeze (P3-D10 frozen there) until adopted as the first arc
**Current Session:** 2026-11-18 — Session 141: Session arcs — design complete (17 decisions) and the v12 build plan (7 more), all user-decided; no code

---
## 2026-11-18 - Session 141: Session arcs — design complete (17 decisions) and the v12 build plan (7 more), all user-decided; no code

### Context

Opened 2026-10-08 on `feat/p3-d10-freeze` with: discuss changes to the session handoff — tracking multiple sessions, different folders, compatibility with other agent harnesses like Codex. It became one long design session across seven resumes (2026-10-08 → 2026-11-18) on a new `feat/session-arcs`, cut from master: the whole design decided question by question by the user, then a build plan. No code written; the tracking files had stood at s140 since 2026-08-20.

### What Was Done

- docs(session-arcs): design plan — arcs, .tracking, per-arc numbering (ARC-D1–D15)
- docs(session-arcs): Codex facts — verified from source at 780d7ab and live on 0.162.1
- docs(session-arcs): close the unverified set — .agents/skills, TUI hook trust, merge=union measured unsafe
- docs(session-arcs): ARC-D6 + ARC-D7 decided — the shared/arc split, measured
- docs(session-arcs): ARC-D8/D11/D12/D13 decided — an arc outlives its branches
- docs(session-arcs): design complete — ARC-D9, D10, D14–D17 decided (17/17)
- docs(session-arcs): build plan — v12 in six phases; T-142 filed
- docs(session-arcs): AB-D1..D5 decided — harvest uses --first-parent --no-merges
- `feat/p3-d10-freeze` pushed to origin — its 4 commits from 2026-09-08 had no remote copy; `feat/session-arcs` pushed after each round
- latent-topic-graph: `L-34` filed and pushed (`3c52d9f`) — verify whether `arc:` blocks should become LTG anchors once v12 lands
- Codex CLI 0.162.1 installed by the user; every probe ran against an isolated `CODEX_HOME` and throwaway repos under `~/workspaces/tmp/` — the user's real `~/.codex` untouched
- Harvest also listed `PR: P3-D1 FROZEN…` (`71c1fa0`) — s140's PR merge, merged after s140 handed off; dropped by hand, a live instance of AB-D1

### Decisions Made

- **Arcs, not sessions:** a named line of work spanning harness sessions. It outlives its branches (P3 already used four merged PRs), so it binds to its *current* branch — `start` / `adopt` / `bind`, no worktree conversion, and the tools never create branches (Codex app worktrees are detached HEADs: detect and explain)
- **Per-arc keys, no allocator** (`HR#3`, `HR-7`) — every id minted by its only writer; legacy `sN` / `T-NN` continue outside arcs
- **Storage:** in-branch by default; an external folder (OneDrive) is its own git repo with its git data in a separate local folder, found through `git config sessiontracking.root`; one machine writes; conflict copies refused; temp-and-rename for every write
- **Harnesses:** Claude Code + Codex chosen at install through a live `agent_targets`; one skill file copied per harness; a `session-resume` skill instead of a SessionStart hook (today's resume is ~17,300 tokens); the rules injected per harness
- **v1 is bash-free** (the work laptop is native Windows) and **ships from GitHub at a tag**, with skills and rules bundled in `src/sessiontracking/assets/`
- **Build order:** Phase 0 changes nothing for v11 repos; the code PR precedes llm's migration PR; history is never moved

### Next

- Session-arcs build, Phase 0 step 0.1: characterize `rotate-session-log.sh` + `handoff-harvest.sh` (three merge shapes, git via `subprocess`) — `docs/plans/session-arcs-build.md`
- P3 is PARKED on `feat/p3-d10-freeze`: its next handoff waits for arcs (adopt as `P3`, first entry `P3#1`) — or takes `s142` by hand, since this session is `s141`
- Housekeeping: LTG index stale; delete `~/workspaces/tmp/codex-src-2026-10-08` and `codex-e2e-2026-10-10` once no longer needed

### Gotchas

- **Measurement reversed more leans than reasoning did:** `merge=union` looked safe until a two-branch fixture showed silent task resurrection; `.codex/skills` looked trust-gated until the live probe; "Open deferred tasks" looked like a copy of `tasks.md` until a one-fact spot check (T-132's "SIX sessions behind" exists only in the status block)
- **`rtk git log` drops merge commits** — it hid a merge during the AB-D1 measurement until a graph view exposed it; verify history with `command git`
- **`rtk` rewrote `wc -c` to print 0** for a 1,035-byte file — `stat -c %s` measured it
- **Two ideas sharing one word cost the most:** "external" vs "versioned", "about oficina" vs "who reads it", "resume" vs "change git state" — each split removed a problem rather than solving it
- **A check that could never fire nearly became a design decision** — ARC-D12's "refuse if the entry number is taken" (the pipeline mints at write time); caught by tracing it, not by a test
- **A side agent caught a plan-level blind spot:** the work laptop has no checkout to install from — a case the repo's own publish trigger had already named
