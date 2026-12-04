# Session Log

**Current Layer:** Layer 5+ — session-tracking v12 (session arcs): Phase 1 in progress on feat/session-arcs (1.1–1.2 built, unpushed), 1.3 next on the user's go-ahead; oficina P3 parked on feat/p3-d10-freeze until adopted as the first arc
**Current Session:** 2026-12-04 — Session 144: Session-arcs v12 Phase 1 begun — 1.1 arc.yaml, 1.2 register v2 fail-closed, AB-D14 + AB-D15

---
## 2026-12-04 - Session 144: Session-arcs v12 Phase 1 begun — 1.1 arc.yaml, 1.2 register v2 fail-closed, AB-D14 + AB-D15

### Context

Resumed s143's Next: session-arcs Phase 1, which needed the user's go-ahead — given for 1.1, then "proceed" for 1.2. The session paused 2026-12-01 and resumed 2026-12-03/04.

### What Was Done

- AB-D14 decided by the user and recorded (`922cd6b`): `arc.yaml` has no `worktree`, keeps `phase`, and `name` becomes an optional display title — built as `title`
- Step 1.1 contract + 233 red tests (`c0a76b5`), proved passable against a throwaway reference before delegation; bodies by the local coder (oficina `L04E8Tx-WUyBJGIk3VITSg`, verdict 1) — 7/233 red, each fixed inline with a test red on the delivery (`b1a4c35`)
- 1.1 review fix: a null required field (`branch:`) was accepted and dumped unloadable — now refused (`40a8800`); mutation rows A1–A20
- Step 1.2: register schema 2, loaded fail-closed — `register/schema.py`, `load_register(schemas=)` default `(1,)` (`73b08d8`); mutation rows V1–V12, 82/82
- 1.2's claim narrowed after enumerating by the defining property — the gate covers three consumers, not every one; owner clauses on 1.4 / 1.6 / 4.1 (`2ae0159`)
- CLAUDE.md's register pointer fixed — stale since `241d69ff` (2026-07-09); the integer-`version:` v11 change recorded as kept by the user (`e0988ce`)
- AB-D15 decided and recorded: no-arc sessions in `sessions/` with a `LATEST` merge guard (`e02968d`)
- Repo suite 1168 → 1494, all six suites green; `--verify` shows exactly AB-D13's three DIFFs in all five repos

### Decisions Made

- AB-D14 (user): no `worktree` in `arc.yaml` — an arc binds a branch (ARC-D11), git derives the worktree; `phase` kept (ARC-D6 item 4); `name` a free display title — built as optional `title`, since `<name>` already means the folder in ARC-D11's commands
- AB-D15 (user): (A) a shared `sessions/` folder plus a `sessions/LATEST` = `<N>-<slug>` merge guard — over (B) keeping `session-log.md` (two entry formats for good) and (C) requiring an arc (would reverse ARC-D5 / ARC-D11)
- The integer `version:` rule kept (user) — a v11 behaviour change; none of the five registers affected
- s143's open choices (user): the bash shims convert with Phase 4; the `uv tool install` re-run, not now
- 1.2 gates schema 2 in the LOADER, not per CLI — a per-CLI gate would have missed the installer's `--verify`

### Next

- Session-arcs step 1.3 — `arc:` markers (locator prefix parameter; the verifier counts `arc:` markers; negative control) — Phase 1 approved, but the user confirms each step
- Read the 1.1 / 1.2 Done notes and the "Owns from 1.2" clauses on 1.4, 1.6 and 4.1 first
- P3 stays PARKED on `feat/p3-d10-freeze`: adopted as `P3` at 5.3, or its next handoff takes `s145` by hand — this session is `s144`

### Gotchas

- YAML 1.1 retypes unquoted values: keys `NO ON YES OFF TRUE FALSE NULL` load as bool/None, `0123` as 83, and an invalid date like `2026-13-01` raises `ValueError` from inside `safe_load` — not a `YAMLError`
- A path that starts with `{arc}` must be quoted in YAML — unquoted, it opens a flow mapping
- `version: true` passed an `== 1` check (`True == 1`), and `2.0 in (1, 2)` is True — check `type(v) is int`
- A round-trip test that starts from a constructed valid object cannot reach states only hand-written text produces
- A mutation table proves existing tests can fire, never that a guard exists — and a row lost to a failed Edit still leaves a green run: count the rows that ran
- `grep '^ *DIFF'` on `--verify` output matched only the summary line — the item lines read `[DIFF]`
- The persona registry is also named `registry.yaml` — enumerate by path, not basename
