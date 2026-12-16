# Tasks: <Feature name>

> **For agents:** execute with `/sdd` (Stage 3). Each task is `- [ ] **T###: name**`. Only
> `sdd-task.py done` checks a box. Steps are one action each, with `Expected:` output.

Spec: spec.md
Spec-Hash: <paste from assess-sdd-state.py --stamp>
Mode: <subagent | inline: chosen by the user at approval>
Test command: <full suite, e.g. pytest -q>

**Goal:** <one sentence>
**Architecture:** <2–3 sentences: the approach and the key components>
**Tech stack:** <language, framework, test runner>

## Global Constraints
<Project-wide values copied verbatim from the spec, one per line. Every task brief includes these.>
- <e.g. Python 3.11+, no new runtime dependencies>
- <cross-cutting standards this feature touches, from cross-cutting.md, e.g. Logging: structured JSON
  via app.log, request id on every line, no personal data>

## File Map
| File | Responsibility | Task(s) |
|------|----------------|---------|
| `src/<path>` | <single responsibility> | T003 |

## Review Focus
<3–5 failure modes the spec implies but no single task tests. Each one gets a test in its owning task.>
- <e.g. concurrent writers to the same key> (T005)

## Phase 1: Setup
- [ ] **T001: <name>**
  - **Covers:** <FR/AC ids, or "setup">
  - **Files:** Create `<path>`
  - **Check:** <for scaffolding/config/generated code: the command or result that proves it>
  - **Steps:**
    1. <action>
    2. Run `<cmd>`. Expected: <output>
  - **Done when:** `<cmd>` exits 0

## Phase 2: Foundations
- [ ] **T002: <name>**
  - ...
- [ ] **T00N: Pin <existing behavior> before changing it**  <existing code: AC-R criteria, refactors>
  - **Covers:** AC-R1
  - **Files:** Test `<test path>` (· Modify `<src path>` for a behavior-preserving refactor)
  - **Pin:** <the current behavior the characterization test asserts, e.g. "list output format">
  - **Steps:**
    1. Write characterization test `<test_name>` asserting what the code does today.
    2. Run `sdd-task.py pin <feature> T00N --test "<test cmd>"`. Expected: PINNED (it passes on today's code).
    3. <the refactor, if any>. Run `<test cmd>`. Expected: PASS
  - **Done when:** `<test cmd>` exits 0 (and `done` re-runs the pin)

## Phase 3: US1: <title> (MVP)
- [ ] **T003: <name>**
  - **Covers:** FR-001, AC1.1
  - **Files:** Create `<src path>` · Test `<test path>`
  - **Interfaces:** Consumes `<signature>` (T002) · Produces `<name(args) -> type>`
  - **Steps:**
    1. Write failing test `<test_name>` asserting <behavior>.
    2. Run `<test cmd>`. Expected: FAIL, <reason>
    3. Implement `<signature>` in `<path>` (<spec-pinned values>).
    4. Run `<test cmd>`. Expected: PASS
    5. Commit `<type(scope): message>`.
  - **Done when:** `<test cmd>` exits 0
- [ ] **T004: [P] <name>**
  - ...

**Checkpoint:** <how to demonstrate US1 on its own>

## Release: MVP
<Optional cut-line: the phases above it ship first. Stage 4 validates them into validation-mvp.md,
and the user picks how they ship, before Phase 4 starts. Fixes for the MVP go in a
"## Fixes: MVP" section right above this line. Leave the line out to ship the feature in one go.>

## Phase 4: US2: <title> (stretch)
<"(stretch)" only in the prototype profile: may be descoped with sdd-task.py descope.>

## Phase 5: Polish
- [ ] **T00N: <docs / hardening>**
  - ...

## Fixes
<Added by Stage 4 on FAIL (Route: implement). This section is excluded from the audit hash.>
