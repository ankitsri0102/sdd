# Stage 4: Validation

**Announce:** "Stage 4: validating `<feature>` against its spec."

**Goal:** prove, with fresh evidence, that what was built satisfies the **spec**. Not the plan,
not the tests, not the implementer's report. Then integrate.

```
NO PASS VERDICT WITHOUT FRESH EVIDENCE FOR EVERY ACCEPTANCE CRITERION
```

## Checklist (one todo per item)

1. Read the spec, handoff, ledger, and `tasks.md`
2. Automated gates: the full test suite, lint, type check, build
3. Whole-branch review (a fresh subagent)
4. Acceptance evidence matrix
5. Non-goals and constraints check
6. Verdict and `validation.md`
7. On FAIL: route. On PASS: the finishing menu (**GATE**)
8. Hand off

**An increment (release cut-line).** When `assess` says `increment_pending`, validate only the
increment above the cut-line, but run every check below in full. The gates and the regression
check cover the whole suite. The review covers the increment's diff. The evidence matrix covers
the acceptance criteria of the stories in it, plus every AC-R criterion. Write
`validation-<name>.md` (the file `assess` names) with `Increment: <name>`. The final
`validation.md` re-proves the whole feature: every criterion, including the increment's.

Load `disciplines/verification-before-completion.md` now. **Prototype profile:** read the
Stage 4 changes in `profiles/prototype.md`: a lighter review, the Demo Script as the evidence
walk, and a `## Production gaps` section.

**Reusable artifact** (the spec has `## Reuse`): the AC-U criteria go in the evidence matrix, run
on the final commit: the held-out target (with a `grep` of the artifact for the build target's
names), the cold start from a fresh clone and the README alone, and the cost report (model, tokens,
time, no key in the output). If CI runs on push, record that run too. Any of them failing is a
FAIL (`profiles/prototype.md`, "Reusable artifacts").

## 2. Automated gates

Run every check the project has: tests, lint, types, build. Use the commands in
`docs/sdd/project.md` when it exists, since those are what CI runs. Run each fresh, in this session.
**Read the full output and the exit code.** Record each command and its result line verbatim.
Warnings that appeared during this branch are findings.

**Compare with the baseline** (`.sdd/<feature>/baseline.json` and `baseline.log`):
- **Green baseline:** any failure now is a regression this branch caused.
- **Accepted red baseline:** list each failing test now and find it in `baseline.log`. Any
  failure that isn't there is a regression. Record the comparison in `validation.md`.
- **None (new project):** the suite Phase 1 created must be green.

## 3. Whole-branch review

1. Find the branch base, usually with `git merge-base origin/main HEAD` (with no remote, as on a
   new project: `git merge-base main HEAD`).
2. Run `python3 <skill-dir>/scripts/sdd-task.py review <feature> --base <merge-base>`.
3. Dispatch a **fresh** reviewer with `prompts/final-reviewer.md`, on the most capable model.
   Pass the spec path, the tasks path (for its Review Focus section), and the diff file.

Triage what comes back (see `disciplines/receiving-review.md`):

- **Re-grade by effect on the user**, not by whether the spec happens to name the input.
- **Critical and Important findings** go into the verdict as failures.
- **Minor findings** are recorded with `sdd-task.py defer`; they don't block.
- **Reviewer wrong?** Push back with evidence and record a ruling.

Without a subagent tool, do this review as a separate pass in the reviewer's role and write
`Reviewer: self (no subagent tool)`.

## 4. Acceptance evidence matrix

For **every** acceptance criterion in `spec.md`:

1. Exercise it for real: a named test, a CLI invocation, an HTTP request, a UI step.
2. Record the criterion, the exact command or action, the observed output, and the result.
3. Mark the result PASS, FAIL, or UNVERIFIED. **UNVERIFIED counts as FAIL.**

"The tests pass" is not evidence for a criterion unless you name the test that asserts *that*
criterion and you saw it run.

## 5. Non-goals and constraints

- Confirm that nothing listed under non-goals got built.
- Confirm the quantified constraints hold. Measure them; don't eyeball them. Every `AC-N`
  criterion is in the evidence matrix with the measured number and how it was measured
  (`assess` warns about one that's missing). A target missed is a FAIL, like any criterion.
- **Cross-cutting:** for each concern in the spec's `## Cross-cutting`, name the test or check
  that shows the standard in `cross-cutting.md` holds (unauthenticated → 401, no personal data in
  the logs, an audit row per change).
- **Existing code:** every AC-R criterion is in the evidence matrix like any other criterion,
  with its pin named. Check each Hard rule in `project.md` against the diff, and list every
  file changed under a Protected path with the user's OK that allowed it.

## 6. Verdict

1. Write `validation.md` from `templates/validation.md`.
2. Stamp `Spec-Hash`, `Tasks-State` and `Commit` with `assess-sdd-state.py --stamp`.
3. Set the verdict:
   - `Verdict: PASS`: every gate is green, every criterion PASSES, and there are no open
     Critical or Important findings.
   - `Verdict: FAIL`: anything else. One failure is enough.

## 7a. FAIL: route

| Cause | Route | Action |
|-------|-------|--------|
| A code defect | `Route: implement` | Add `- [ ] **T0NN: FIX <finding>**` tasks under `## Fixes` at the end of `tasks.md`. For an increment, add them under `## Fixes: <name>` directly above its `## Release: <name>` line, so they are done before later phases. Each one needs a failing-test step. The audit stays valid because Fixes sections are excluded from its hash. |
| The requirement is missing, wrong, or contradictory | `Route: spec` | List the questions for the user in the handoff. Stage 1 sets `Status: draft` before revising, and the user re-approves. |

Run **one** fix wave per validation. Re-validate after it.

## 7b. PASS: finish (GATE)

Follow `disciplines/finishing-the-branch.md`. Present the menu, execute the user's choice, and
record `Integration: merged`, `pr`, `kept` or `discarded` in `validation.md`.

**An increment** offers merge, PR, or keep (keep going on the branch, and ship it later with
the rest). There is no discard. Keep the branch and its worktree either way, because the next
increment continues on them. For a PR, cut a release branch at the validated commit
(`git branch <feature>-<name> <Commit>`) and open the PR from it, so later increments don't
land in it. Record the choice as `Integration:` in `validation-<name>.md`; `assess` then moves
to the next phase.

**A new project's first feature.** If the repository had no code when this feature began and
`docs/sdd/project.md` doesn't exist yet, write it now from `templates/project.md`, while you
still know the commands, layout and conventions you just chose (`assess` warns about it at
`done`). The next feature lands in existing code and starts from it. Propose the Protected paths
and Hard rules; the user confirms them, as in `stages/1-spec-generation.md`, "Map the project".

## 8. Hand off and report

Write `handoff.md`: `From: validate`, `To: done` / `implement` / `spec`. Your final message to
the user includes:

- the verdict;
- the evidence summary;
- **"Rulings I made"**: every Ruling line from `progress.md`;
- **"Deferred items"**: every Deferred line;
- residual risks.

## Red flags

| Thought | Reality |
|---------|---------|
| "All tasks are checked, so it's done" | Tasks implement the plan. Validation checks the spec. |
| "The tests passed earlier" | Earlier isn't now. Run them in this session. |
| "This criterion is obviously met" | Then evidence is cheap. Get it. |
| "The reviewer is nitpicking; I'll mark PASS" | Re-grade by user impact, and record the ruling. Don't hide findings. |
| "Small failure; I'll fix it and mark PASS in one go" | Fix through Stage 3, then re-validate. The verdict describes evidence that exists. |
| "Should probably work" | "Should", "probably" and "seems" are banned in a verdict. |
