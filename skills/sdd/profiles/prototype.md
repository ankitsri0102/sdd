# Profile: Prototype (time-boxed, greenfield-friendly)

Use when the user wants a **working prototype inside a fixed time box**, for example "take this
enterprise problem from idea to a working prototype in 4 hours", often in an empty folder.
It is selected by `/sdd new <feature> --timebox 4h` or when the user asks for a time-boxed
prototype, and it is recorded in `spec.md`:

```
Profile: prototype
Timebox: 4h
Started: 2026-12-14T09:00      # when /sdd new ran; `assess --stamp` prints Now
```

The four stages, the gates and the Iron Laws are unchanged. **The ceremony scales down, the
evidence does not.** A prototype still has an approved spec, an audited plan, tests for its
logic, and a validation verdict backed by evidence.

```
CUT SCOPE, NEVER EVIDENCE. A SMALLER PROTOTYPE THAT WORKS BEATS A BIGGER ONE THAT MIGHT.
```

## Budget

`assess-sdd-state.py` reports elapsed and remaining minutes, and warns when the current stage
runs past its share of the box. The shares (cumulative, at the end of each stage):

| Stage | Share of box | In a 4 h box | Ends by |
|-------|--------------|--------------|---------|
| 0 Bootstrap + 1 Spec | 15% | ~35 min | 0:35 |
| 2 Tasks & audit | 10% | ~25 min | 1:00 |
| 3 Implementation | 60% | ~2 h 25 min | 3:25 |
| 4 Validation + finish | 15% | ~35 min | 4:00 |

When the script says **"Behind the time box"**, cut scope at the next checkpoint (see
Descoping). When it says **"Time box spent"**, stop building and validate what exists.

## Stage 0: Bootstrap (empty folder, ~5 min)

Do this before Stage 1 when the folder has no git repository or no commits. The spec-approval
commit needs it.

1. Ask once: "This folder isn't a git repository. Initialise one here?" (Creating a repo in the
   user's folder is their call.)
2. `git init -b main`, then write `.gitignore` with `.sdd/` and `.worktrees/`, then make the
   initial commit (`chore: initialise repository`).
3. Create `docs/sdd/<feature>/` and copy `templates/spec.md` with the Profile, Timebox and
   Started lines filled in.

No scaffolding, no dependencies, no stack yet: the stack is decided in Stage 1, and building
starts only after approval.

## Stage 1 changes: Spec

- **Ground in the problem, not the code.** There is no code to read. Establish: the users and
  their job, the core workflow, the data, the systems it would integrate with, and the
  enterprise constraints (identity, compliance, audit, data residency).
- **Size to the box, don't split.** A Large idea is not split into several cycles. Pick the
  thinnest end-to-end slice that proves the idea: P1 stories are **must-have**, P2+ are
  **stretch**. Everything else goes under Non-Goals.
- **Batch clarifying questions.** One message with at most 5 numbered multiple-choice questions,
  each with a recommended default. "Defaults are fine" is a complete answer. This replaces the
  one-question-per-message rule.
- **Approaches include the stack.** Offer 2–3 approaches, each naming the language, framework,
  storage, and how it runs locally. Prefer what the user knows and what scaffolds fastest.
  The pick is recorded under **Constraints** as `Stack:` and `Architecture:`.
- **Fake the enterprise edges, on purpose.** Name each one in a `## Mocked for the prototype`
  section: auth (a fixed demo user), external systems (stubs with canned responses), data
  (seed fixtures). Each entry says what the production version needs.
- **Write a `## Demo Script`.** 3–8 numbered steps a stakeholder would watch, each mapped to
  acceptance criteria. Validation walks this script.
- **Review:** do the spec review yourself as a separate pass in the spec-reviewer's role
  (`prompts/spec-reviewer.md`), instead of dispatching a subagent.
- **Approval** is one message: the summary, the stack, the mocks, the demo script, and the
  must-have / stretch split.

## Stage 2 changes: Tasks & audit

- **Cap the plan at about 12 tasks.** More than that won't fit the box: cut stretch scope.
- **Phase 1 Setup scaffolds the project** from the spec's `Stack:`: generator or skeleton, the
  test runner, one passing smoke test, and a run command. This phase creates the baseline.
- **Mark stretch phases** in the heading: `## Phase 5: US3: Export (stretch)`. Approving the
  plan approves that these may be descoped if time runs out.
- **Audit:** run the plan audit yourself as a separate pass in the auditor's role and write
  `Auditor: self (prototype profile)`. Coverage of must-have criteria is still Critical.
- **Mode:** recommend `inline`.

## Stage 3 changes: Implementation

- **Run every remaining phase in one invocation**, without stopping between phases.
- **TDD applies to domain logic, rules, data transformations and integration stubs.** UI glue
  and scaffolding tasks state a check instead (a smoke test, a `curl`, a page that loads), as
  the approved plan says.
- **At each phase checkpoint, check the time** (`assess --format text`). If you're behind, descope.
- **Inline mode has no per-task reviewer.** Keep the fix-loop and 3-fix limits for failures.

### Descoping

Only **stretch** tasks may be descoped without asking:

```
python3 <skill-dir>/scripts/sdd-task.py descope <feature> T009 "time box: 40 min left, US3 is stretch"
```

This marks the task `[-]` and writes a `Descoped:` ledger line. The audit stays valid.
Descoping a must-have task is a scope change: ask the user first, and the script warns if you
didn't stay in a stretch phase.

## Stage 4 changes: Validation

- **Automated gates:** the test suite and the run/build command. Lint and type checks are run
  only if the scaffold configured them.
- **Review:** a self-review pass in the final-reviewer's role, limited to Critical findings:
  secrets in code, data loss, a broken demo path, security holes the mocks don't explain.
- **Acceptance evidence:** walk the Demo Script for real and record each step's evidence. Every
  **must-have** criterion needs PASS; UNVERIFIED still counts as FAIL. Descoped stretch
  criteria are listed as `DESCOPED`, not FAIL.
- **Production gaps:** fill `## Production gaps` in `validation.md`: every mock, shortcut,
  descoped item and deferred finding, each with what production needs.
- **Finish:** the menu is unchanged. On a fresh repo, "merge" means merging `sdd/<feature>`
  back to `main`.

## Red flags

| Thought | Reality |
|---------|---------|
| "It's a prototype, skip the spec" | A 20-minute spec is what keeps 3 hours of building aimed at the right thing. |
| "It's a prototype, skip the tests" | Logic without tests is a demo that breaks on stage. Test the logic; check the glue. |
| "We're behind, I'll skip validation" | Descope a stretch phase instead. A validated small prototype beats an unvalidated big one. |
| "Real SSO would be more impressive" | Mock it, list it in Production gaps, and spend the time on the core workflow. |
| "I'll quietly drop this must-have story" | Must-have scope is the user's call. Ask. |
