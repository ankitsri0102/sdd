# Stage 3: Implementation

**Announce:** "Stage 3: implementing `<phase>` of `<feature>` in `<mode>` mode."

**Goal:** execute `tasks.md` exactly, one phase per invocation. Prove each task with a test you
watched fail and then pass, and leave a ledger that survives your own forgetting.

```
THE PLAN ALREADY DID THE THINKING. EXECUTE IT; DON'T REDESIGN IT.
NO TASK IS [x] WITHOUT A PASSING `sdd-task.py done` RUN.
```

## Checklist (one todo per item)

1. Read the handoff, the spec, the header of `tasks.md`, and the current phase (`assess` names it)
2. Workspace isolation (`disciplines/workspace-isolation.md`)
3. Baseline: `sdd-task.py baseline` before the first task (a new project records "none" by itself)
4. Resume check: the ledger and `git log` beat memory
5. Pre-flight: check interfaces across this phase's tasks
6. Execute each task of the phase (loop below)
7. Phase checkpoint
8. Hand off

Load `disciplines/test-driven-development.md` and
`disciplines/verification-before-completion.md` **before the first task**.

## Setup

- **Branch first.** If you are on main or master, create a feature branch or worktree before
  the first edit. "Implement it" and "go ahead" are requests to do the work; they are not
  consent to commit to main.
- **Baseline.** Before the feature's first task, record how the suite behaves on the untouched,
  committed code:
  ```
  python3 $S/sdd-task.py baseline <feature>            # runs project.md's Test command
  python3 $S/sdd-task.py baseline <feature> --test "<full suite>"
  ```
  In a repository with code, `start` and `fork` refuse until a baseline exists. The baseline
  is recorded once, before the first task; it can't be re-taken later on changed code.
  - **Green:** logged in the ledger. Every failure from here on is yours.
  - **Red:** assess reports `implement / baseline_red`, a gate. Stop and show the user the
    failing output. Never build on a red baseline without their consent. If they agree, record
    it with `baseline <feature> --accept-red --reason "<their words>"` (the hook asks them
    first). The ledger gets a ruling, and Stage 4 compares every failure with the baseline log.
  - **New project:** with no code yet, `start` records the baseline as **none** by itself.
    That is not a red baseline. Phase 1 Setup creates the runner and a passing smoke test; from
    the Phase 1 checkpoint on, the normal rule applies.
- **Resume.** If `progress.md` exists, the first unchecked task with no `Task T###: complete`
  line is where you start. Trust the ledger and `git log` over your recollection.
- **Pre-flight.** Read the Interfaces blocks of the phase's tasks. If two tasks disagree on a
  name or type, make a ruling before starting and record it:
  `sdd-task.py ruling <feature> "T005 uses parse_policy (not load_policy) — matches T004 — rename if wrong"`.

## Task loop

```
start ──▶ implement (TDD) ──▶ verify ──▶ review ──▶ fix loop? ──▶ done ──▶ next task
```

All commands run from the repository root, with `S=<skill-dir>/scripts`.

1. **Start**: `python3 $S/sdd-task.py start <feature> T00N`. This writes the brief and records BASE.
2. **Implement**, according to the mode. Either way, the first step is the failing test, recorded with
   `python3 $S/sdd-task.py red <feature> T00N --test "<the new test's command>"`. It refuses a
   command that passes. `**Check:**` tasks skip it; any other exception the user agreed to is
   recorded with `--waive "<reason>"`. With the SDD hooks installed, production code edits are
   blocked until this RED record exists.
   - **Pinning behavior (existing code).** A task that pins an AC-R criterion, or a `**Pin:**`
     task, first writes a characterization test of what the code does *today* and records it:
     `python3 $S/sdd-task.py pin <feature> T00N --test "<cmd>"`. The pin must **pass** on the
     untouched code; the script refuses it if production code already changed since BASE.
     Assert what the code does, even when it looks wrong; a wrong-looking behavior is a
     question for the spec, not something to fix quietly. `done` re-runs every pin and fails if
     the behavior moved. For a `**Pin:**` task the pin replaces RED; for any other task RED is
     still required.
   - **subagent**: dispatch a **fresh** implementer with `prompts/implementer.md`. Pass:
     - the brief path;
     - interfaces produced by earlier tasks;
     - the rulings relevant to this task;
     - the report path.

     **Never paste session history.** Pick the model explicitly: a cheaper model for
     mechanical 1–2 file tasks, the standard model for integration, the most capable model
     for design-heavy tasks. Run implementers one at a time, except for a parallel batch
     (see **Parallel lanes** below).
   - **inline**: do it yourself, following the steps in order under TDD. Compare each
     `Expected:` line against the real output.
3. **Handle the implementer's status**:
   - `DONE`: continue.
   - `DONE_WITH_CONCERNS`: read the concerns. Either rule and continue, or fix first.
   - `NEEDS_CONTEXT`: answer from the spec or plan, then resume the same agent. If the answer is
     not in the spec, record it as an open question and route to the spec stage.
   - `BLOCKED`: diagnose (`disciplines/systematic-debugging.md`). Re-dispatch with more context
     or a stronger model, or stop and report.
4. **Review**, in subagent mode only. Inline mode is reviewed once, in Stage 4.
   1. Run `python3 $S/sdd-task.py review <feature> --task T00N` to produce the diff file.
   2. Dispatch a fresh reviewer with `prompts/task-reviewer.md`. Pass the brief, the report,
      the diff file, and the Global Constraints verbatim.
   3. **Do not pre-judge.** If your dispatch says "don't flag X" or "at most Minor", delete that line.
5. **Fix loop.** It triggers on any spec ❌, any Critical or Important finding, or a gap you
   confirmed.
   - Count the round first: `python3 $S/sdd-task.py fix <feature> T00N --finding "<summary>"`.
   - Send the findings to the *same* implementer.
   - After each round, re-review only the fix range.
   - **The budget is enforced.** 3 review rounds, or 3 failed `done` runs, per task. Then `fix`
     and `done` refuse (exit 3). Escalate the model once with
     `sdd-task.py escalate <feature> T00N --model <m> --reason "<what kept failing>"` for 3 more
     (subagent mode only: inline has no implementer to escalate, so it goes straight to stuck).
     If that fails too, assess reports `implement / stuck`: stop and report to the user (what
     you tried, your hypothesis, the options). Only the user can extend it; record their
     decision with `sdd-task.py unblock … --reason "<their words>"`, and the hook asks them first.
   - **Minor** findings are recorded with `sdd-task.py defer`. They are never fixed now.
6. **Done**:
   ```
   python3 $S/sdd-task.py done <feature> T00N --test "<Done-when command>" --note "review clean"
   ```
   It runs the command. On exit 0 it checks the box and appends the ledger line. On failure
   the task stays open: debug it, don't edit the box by hand.
7. Next task. **Don't ask "should I continue?" between tasks.**

### Parallel lanes (subagent mode)

`[P]` tasks that are adjacent in the plan, touch disjoint files and don't consume each other can
run at the same time, each in its own git worktree. Inline mode stays sequential.

1. **Plan the steps:** `python3 $S/sdd-task.py lanes <feature>` prints the current phase as
   `{"run": T}` and `{"parallel": [T, T]}` steps, in plan order. Work through them in order.
2. **Fork a batch:** `python3 $S/sdd-task.py fork <feature> T004 T005`. The tree must be clean
   (commit first). It creates `.worktrees/<feature>-T00N` on branch `sdd-lane/<feature>-T00N`
   for each task and starts each one. The brief names its worktree.
3. **Dispatch the implementers in one message**, one per lane, each with its own brief. They
   `cd` into their worktree, run `red`, implement and commit there. The hooks keep each lane
   to its task's **Files:** and away from `docs/sdd/`; RED evidence still lands in this
   checkout's `.sdd/`.
4. **Review each lane** as usual: `sdd-task.py review <feature> --task T00N` diffs only that
   lane's commits. Fix loops run per lane, with the same budget.
5. **Join:** `python3 $S/sdd-task.py join <feature>` merges the lanes one by one with
   `--no-ff`, then removes each worktree and branch (never forced). On a conflict it aborts
   that merge, keeps the lane, and stops: the plan's Files were wrong. Record a ruling, then
   rebase the lane onto the feature branch (or redo the task after the others) and join again.
6. **Done, on the merged result:** run `sdd-task.py done` for each joined task here. It refuses
   a task whose lane isn't joined, so every Done-when command runs on the integrated code.

Without a parallel subagent tool, run the same steps as `{"run": T}` one at a time; don't fork.

**Release cut-line:** phases below a `## Release: <name>` line wait until the increment above it
is validated and shipped; `assess` stops implementation at the line and hands off to Stage 4.

**Prototype profile:** run every remaining phase in this invocation (up to the next cut-line). Check the time box at each
checkpoint, and descope stretch tasks with `sdd-task.py descope` when behind
(`profiles/prototype.md`). Never descope a must-have task without asking.

### When reality disagrees with the plan

| Situation | Action |
|-----------|--------|
| The output matches `Expected:` | Next step. |
| Your code is wrong | `disciplines/systematic-debugging.md`. Fix the root cause, not the symptom. |
| The plan is slightly wrong (a typo, a wrong path, a missing import) | Make the smallest change that works, record a ruling, and continue. |
| The plan is fundamentally wrong (every path is a guess) | Stop. Record it in the handoff and route to `tasks`. |
| You need to edit a Protected path from `project.md` that the plan didn't list | The hook asks the user. Say why in one line; if they refuse, record it in the handoff and route to `tasks`. |
| A pin fails after your change, and the old behavior looks like a bug | The behavior changes only if the spec says so. Open question in the handoff, route to `spec`. Don't edit the pin. |
| The spec is wrong or silent on something that matters | Stop. Add an **open question** to the handoff and route to `spec`. **Never edit `spec.md` here.** |

## Phase checkpoint

When every task in the phase is `[x]`:

1. Run the **full** suite, plus the lint and type checks.
2. Perform the phase's Checkpoint demo.
3. Record the result in the handoff.

A failing checkpoint means the phase is not done. Debug it.

## Stop conditions (everything else: rule and continue)

1. An irreversible or destructive operation: data deletion, migrations on shared data, force-push.
2. A security-sensitive action: credentials, permissions, external exposure.
3. A side effect outside the workspace: pushing a shared branch, publishing, deploying.
4. A plan or spec broken badly enough that every path is a guess.

## Hand off

Write `handoff.md` with `From: implement`. Use `To: implement` if phases remain, otherwise
`To: validate`. Include:

- the phase completed and its tasks, each with commit ranges;
- the rulings made;
- the deferred minors;
- deviations from the plan;
- new helpers or names the next phase will use;
- blockers.

## Red flags

| Thought | Reality |
|---------|---------|
| "I'll write the code, then add tests" | Delete it. Test first. See the TDD discipline. |
| "The test passed on the first run, great" | It's testing nothing new, or the wrong thing. Fix the test. |
| "I'll run the full suite at the end instead" | Per-task runs show which task broke what. |
| "The subagent said it's done" | A report is a claim. The diff and the test run are the evidence. |
| "I'll quickly tidy this unrelated code too" | Not in the plan, so not in this branch. Note it as deferred. |
| "Third fix attempt, this one will work" | 3 failed fixes means the architecture is wrong. Stop and discuss. |
| "I'll reset the loop budget and keep going" | The budget is the user's call after one escalation. Report; `unblock` records *their* decision. |
| "These two tasks are basically independent, I'll fork them" | Only `lanes` decides. Shared files or a Consumes edge means one after the other. |
| "I'll tick the box, it obviously works" | Only `sdd-task.py done` ticks boxes. |
| "The hook blocked me, I'll write the file another way" | The block is the rule speaking. Do the step it names. |
