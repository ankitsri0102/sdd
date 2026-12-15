# Discipline: Receiving Review Feedback

Applies when findings arrive from a subagent reviewer, the plan auditor, the final reviewer,
the user, or a PR comment.

```
VERIFY BEFORE IMPLEMENTING. TECHNICAL CORRECTNESS OVER SOCIAL COMFORT.
```

## Response pattern

1. **Read** every item before you act on any of them.
2. **Understand** each one. Restate it in your own words. If **any** item is unclear,
   implement **nothing** yet: ask about the unclear ones first.
3. **Verify** each item against the code. Is it true here? Does it break something else? Is
   there a reason the code is the way it is?
4. **Evaluate**: real defect, wrong reviewer, or YAGNI? For a suggested "professional" feature,
   grep for actual usage; if nothing uses it, propose removing it instead.
5. **Respond** with a technical acknowledgment or a reasoned pushback.
6. **Implement** one item at a time, with a test for each, in this order: blockers (breakage,
   security), then simple fixes, then complex fixes.

## Severity triage in SDD

| Severity | Meaning | Action |
|----------|---------|--------|
| Critical | Broken, insecure, data loss, spec violated | Fix now (fix loop). Blocks progress. |
| Important | This change can't be trusted until fixed: swallowed errors, duplicated logic, tests that assert nothing | Fix before moving on. |
| Minor | Polish, naming, broader coverage nice-to-haves | `sdd-task.py defer`. Never fixed in this branch. |

Re-grade by **effect on the user**. A reviewer calling something Critical doesn't make it so,
and calling it Minor doesn't make it so either. Record every re-grade as a ruling.

## When to push back

- The suggestion breaks existing behavior or tests.
- The reviewer lacks context: a constraint in the spec, a platform limitation.
- YAGNI: nothing uses it.
- It conflicts with a decision the user made (spec, plan, or ruling).

Push back with evidence: "Checked `X`: it is used by `Y`, so removing it breaks `Z`."

## Forbidden responses

"You're absolutely right!", "Great point!", "Thanks for catching that!", or "Let me implement
that now" before verifying. Instead, say what changed: "Fixed: `parse_policy` now rejects 0
(test added)." If you were wrong to push back: "You were right: I checked X and it does Y."
