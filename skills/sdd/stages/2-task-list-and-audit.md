# Stage 2: Task List & Audit

**Announce:** "Stage 2: writing and auditing the task list for `<feature>`."

**Goal:** a `tasks.md` precise enough that an engineer with **no context and questionable
taste** could execute it task by task, plus an independent audit proving it covers the spec.

```
NO IMPLEMENTATION UNTIL THE PLAN IS AUDITED (PASS) AND THE USER APPROVES IT
```

## Checklist (one todo per item)

1. Read the spec and handoff; confirm `Status: approved`
2. Scope check (split if needed)
3. Map the files
4. Write phases and tasks
5. Stamp `Spec-Hash`
6. Plan self-review
7. Independent audit (a fresh subagent), then `audit.md`
8. Approval and mode (**GATE**)
9. Hand off

## 2. Scope check

If the spec covers several independent subsystems, stop. Propose splitting into separate
features and let the user decide.

## 3. File map (before any task)

List every file you will create or modify, with **one responsibility per file**. Follow the
existing patterns in the code. On a new project, follow the spec's `Stack:` and `Architecture:`
constraints, and copy them verbatim into `Tech stack:` in `tasks.md`. Prefer small, focused files. This locks in decomposition
decisions before the details pile up.

## 4. Phases and tasks

Copy `templates/tasks.md`. Organize the tasks into phases:

1. **Phase 1, Setup**: only what the stories need: config, dependencies, scaffolding. On a new
   project it scaffolds the stack, installs the test runner, and adds one passing smoke test.
   That creates the baseline Stage 3 needs.
2. **Phase 2, Foundations**: shared pieces that block every story. Use the shared pieces
   `cross-cutting.md` names (auth, logging, errors, config) instead of building new ones; if the
   piece doesn't exist yet (the walking skeleton builds them), this phase builds it to that standard.

**Cross-cutting and non-functional work.** Copy the `cross-cutting.md` standards this feature
touches into `## Global Constraints`, so every task brief carries them. Each `AC-N` criterion in
the spec gets a task whose **Done when** measures it (a load test, a timing assertion, an a11y
check) and records the number; `assess` warns about an AC-N no task names. Each concern the spec's
`## Cross-cutting` lists is covered by a task that tests it (an unauthenticated call is refused, an
audit row is written), not only by a reviewer's eye.

**Tools for evidence.** Pick the tool each check needs from the spec's `Tooling:` line or the
environment (a browser driver for UI criteria, a load tool for latency and throughput, a container
or sandbox for untrusted inputs, the CI run for "passes on push"). The first task that needs a tool
installs it with the documented command and adds it to the README's setup.

**Reusable artifacts.** A spec with `## Reuse` gets a task per `AC-U` criterion in the last
must-have phase (`profiles/prototype.md`, "Reusable artifacts"), and copies `Artifact-Dir:`, the
model-access variables and the cost budget into `## Global Constraints`.
3. **Phase 3 onward**: one phase per user story, in priority order. Each phase ends at a
   **Checkpoint**: a demo-able, independently testable increment.
4. **Final phase, Polish**: docs and hardening. Keep it small; fold most docs into the tasks that need them.

**Release cut-line (optional).** When the user wants the MVP shipped before the rest (the spec
says so, or they ask), put a `## Release: MVP` line after the last MVP phase. Usually that's after
the P1 story phase, or after a short polish phase for it. Everything above the line is
one increment:

- Stage 3 finishes the increment, then stops. Stage 4 validates just that increment into
  `validation-mvp.md`, and the user picks how it ships (merge, PR, or keep going on the
  branch). Only then do the phases below the line start.
- The increment must work on its own: no task above the line may consume an interface produced
  below it.
- More cut-lines are fine (`## Release: v1.1`). The last increment is the whole feature and is
  validated into `validation.md` as usual.
- The cut-line is part of the audited plan. Moving it changes scope, so the plan is re-audited
  and re-approved.

Without a cut-line, the feature ships in one go, as before.

A **task** is the smallest unit that has its own test cycle and is worth a reviewer's gate.
Usually that means 1–3 files.

Every task contains these parts:

```markdown
- [ ] **T004: Parse retry policy from config**
  - **Covers:** FR-003, AC2.1
  - **Files:** Create `src/retry/policy.py` · Test `tests/retry/test_policy.py`
  - **Interfaces:** Consumes `Config.get(key) -> str` (T002) · Produces `parse_policy(raw: str) -> RetryPolicy`
  - **Steps:**
    1. Write failing test `test_parse_policy_rejects_negative_attempts` (asserts `ValueError`).
    2. Run `pytest tests/retry/test_policy.py -q`. Expected: FAIL, `ImportError: parse_policy`.
    3. Implement `parse_policy` in `src/retry/policy.py` (max_attempts 1–10, backoff ms ≥ 0).
    4. Run `pytest tests/retry/test_policy.py -q`. Expected: PASS (3 passed).
    5. Commit `feat(retry): parse retry policy`.
  - **Done when:** `pytest tests/retry -q` exits 0
```

How to write each part:

- **Steps** are each one action with a checkable result. Each command step has an `Expected:` line.
- **Test steps** name the test and the behavior it asserts.
- **Code steps** give the signature, the file, and the spec-pinned values, *not the body*. Include
  the body only when the algorithm itself is the decision.
- **Interfaces** spell out exact names and types, so a task can be built in isolation. Later
  tasks must use the same names (no `clearLayers` in one task and `clearAllLayers` in another).
- **TDD is the default.** The failing test comes before the code in every task that produces
  behavior. Setup scaffolding, generated code, pure config and docs tasks are marked
  `**Check:** <command or observable result>` in place of a failing-test step. Approving the
  plan is the user's say-so for those exceptions (`disciplines/test-driven-development.md`).
- **Prototype profile:** mark lower-priority story phases `(stretch)` in their heading, and keep
  the plan to about 12 tasks (`profiles/prototype.md`).
- **Done when** is a command that exits 0, or an observable result. `sdd-task.py done` runs it.
- **Global Constraints** (in the header) copy the spec's project-wide values verbatim: limits,
  formats, versions. Every task brief includes them, plus the Hard rules and Protected paths
  from `project.md`.
- **Existing code: pin before you change.** Every AC-R criterion gets a task, ordered *before*
  the tasks that modify that code, that writes a characterization test of today's behavior and
  records it with `sdd-task.py pin`. A pin must pass on the untouched code, and `done` re-runs
  it, so the behavior is held through every later change in that task.
  - A **behavior-preserving** change (a refactor, a move, a dependency swap) has no failing test
    to write. Mark that task `**Pin:** <behavior held>` instead of a RED step. Its pin then
    unlocks production edits, the way RED does for other tasks. Approving the plan is the
    user's say-so, as with `**Check:**`.
  - A task that *changes* behavior still needs RED. A pin there is extra protection, not a
    replacement.
- **Protected paths:** a task that must edit one says so in its **Files:** line
  (for example, Modify `vendor/x.py` (protected: <why>)), so the user sees it at plan approval. The hook
  still asks at edit time.
- **Review Focus** (in the header) lists 3–5 failure modes the spec implies but no single task
  tests: concurrency, partial failure, large input, unicode. Give each one a test in its owning task.

## 5. Stamp

```
python3 <skill-dir>/scripts/assess-sdd-state.py --stamp --format text
```

Copy `Spec-Hash` into the header of `tasks.md`. Leave `Mode:` as a placeholder until step 8.

## 6. Self-review (fix inline)

- [ ] **Coverage**: every FR and acceptance criterion (AC-R included) appears in some task's
  `Covers:` line. Each AC-R is pinned before the first task that changes that code.
- [ ] **Placeholder scan**: no "TBD", "add appropriate error handling", "similar to T003", or
  "write tests for the above".
- [ ] **Name and type consistency** across tasks and the Interfaces blocks.
- [ ] **Ordering**: no task consumes something produced later. Mark a task `[P]` only if it
  lists **Files:**, shares none with the `[P]` tasks next to it, and consumes nothing from
  them. `assess-sdd-state.py` warns about every `[P]` that breaks this, and `sdd-task.py lanes`
  shows the batches that subagent mode will run in parallel.
- [ ] **Proportion**: a plan many times longer than the spec has become a transcript of the
  code. Cut the bodies.

## 7. Independent audit

1. Re-stamp, since the self-review edited `tasks.md`.
2. Dispatch a **fresh** subagent with `prompts/plan-auditor.md`, giving it the paths to `spec.md`
   and `tasks.md`. Use the most capable model you have.
3. Write `audit.md` from `templates/audit.md`, using the auditor's findings and your
   resolutions:

- **Critical or Important** findings: fix `tasks.md`, re-stamp, and re-audit. A scoped
  re-check is enough after the first round.
- **The spec itself is wrong or incomplete**: `Verdict: FAIL`. Explain in the handoff and route
  to Stage 1. Do not patch the spec here.
- **All clear**: `Verdict: PASS`. Stamp `Spec-Hash` and `Tasks-Hash` into `audit.md`.

Without a subagent tool, run the audit yourself as a separate pass, strictly in the auditor's
role, and write `Auditor: self (no subagent tool)`.

## 8. Approval and mode gate

Present the following:

- the phase list with task counts;
- the checkpoints;
- the risks from the audit;
- a mode recommendation:
  - **subagent**: a fresh implementer per task plus a task reviewer. Recommended when tasks
    are independent and quality matters most.
  - **inline**: you implement in this session, with one whole-branch review at the end.
    Cheaper; suits tightly coupled or small plans.

Ask: **"Approve this plan, and which mode?"** Record the answer as `Mode: subagent` or
`Mode: inline` in `tasks.md`. The Mode line is excluded from the hash, so the audit stays valid.
Then commit with `docs(sdd): plan for <feature>`.

## 9. Hand off

Write `handoff.md` with `From: tasks` and `To: implement`. Include:

- the first phase;
- the parallel batches (`sdd-task.py lanes <feature>`), if the mode is subagent;
- the audit risks to watch;
- the test command for the project.

## Red flags

| Thought | Reality |
|---------|---------|
| "The implementer will figure out the details" | They have no context. Vague steps produce wrong code. Be exact. |
| "I'll write the full code in the plan" | Then the plan is the code, unreviewed. Give signatures and values, not bodies. |
| "Tests can be a final task" | Tests-last tests nothing. Put the failing test first, in every behavior task. |
| "My own review is enough; skip the auditor" | Authors don't see their own gaps. Use a fresh context. |
| "Audit found a spec gap; I'll fix the spec quickly" | Spec changes need user approval. Route to Stage 1. |
