---
handle: P3#1
title: P3-D10 frozen, and build step 1 — the locator graduates to production (work of 2026-09-08)
written: 2026-12-29T15:41:55-03:00
summary: |-
  The session of 2026-09-08, which ended without a handoff, recorded here from its four commits. It froze P3-D10 (who chooses the response shape: derive, with an override), wrote P3's build steps 0 to 7, and built step 1: the unit locator is production code (`oficina/units.py`), with `LanguagePack` member 5. The mcp-server suite went from 416 to 437 tests, and `make accept-p4` was green with its live run. Step 2 is next. Nothing of it was on `master` when this arc was opened.
---

### Context

Written after the fact, when this branch became the first adopted arc (session-arcs step 5.3): the facts are from the commit messages and the plan, not from a memory of the session. Its documents called it "s141"; on `master` that number is another session's, so they now say `P3#1`.

### What Was Done

- docs(P3-D1): record step 1 — the span/text uniqueness gap, measured where it lands
- feat(P3-D1): graduate the locator to production — units.py + LanguagePack member #5
- docs(P3-D10): amend the frozen coordinate — the ceiling resolves 24 lines AFTER it
- docs(P3-D10): FROZEN on derive-with-override — and the Go case is the same case

### Decisions Made

- **P3-D10 frozen: derive, with an override.** An explicit `deliverable.output_shape` wins; otherwise the shape is derived from the window; a shape that cannot be derived is `whole_file` — an unknown ceiling and a language with no locator are the same case, so Go does not change.
- **The ceiling is resolved before the shape.** The frozen coordinate read the ceiling 24 lines before it is set, so the feature would have been off on every run with a green suite; the T-112 block is hoisted above the resolvers, and the test must assert that a resolvable ceiling gives the symbol-addressed shape.
- **The locator is duplicated, not moved:** `benchmarks/lib` and `mcp-server` stay independent, and the module that produced the published numbers is untouched.
- **What graduates includes re-indentation:** `patch_file` does not re-indent, so the harness's indentation contract goes with the locator.
- **When detection fires, the run falls back to whole-file and records an event** — neither a loud failure nor a result landed with a flag.

### Gotchas

- **A unique span is not a unique text:** 5 of 899 units resolve by path while their text occurs twice, all five in `intake.py`; the replacement widens its old text until it is unique.
- **`make test` cannot see build steps 3 and 4** — the suite fakes the model; `make accept-p4` is the check that reads the payload.
- **Two deferrals in the plan had already fired** (its Acceptance section, and `context.callers`): a deferral whose trigger has passed reads the same as one still waiting.
