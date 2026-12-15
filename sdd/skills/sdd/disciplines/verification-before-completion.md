# Discipline: Verification Before Completion

Applies before **any** claim that work is done, fixed, passing, or ready. It also applies
before you commit, check off a task, hand off, open a PR, or tell the user.

```
NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE
```

If you haven't run the verification command **in this turn**, you can't claim it passes.

## The gate

1. **IDENTIFY** the command that would prove the claim.
2. **RUN** the full command, fresh. Not a subset, not a cached result.
3. **READ** the full output and the exit code.
4. **COMPARE** the output against the claim.
5. **ONLY THEN** make the claim, and quote the evidence: a count, an exit code, the last line.

Skipping a step isn't verifying. It's asserting.

## What counts as evidence

| Claim | Requires | Not sufficient |
|-------|----------|----------------|
| Tests pass | This turn's test output showing 0 failures | An earlier run; "should pass" |
| Lint or types are clean | Linter or type-checker output with 0 errors | A partial check, or IDE silence |
| Build succeeds | The build command exiting 0 | Lint passing |
| Bug fixed | The original reproduction now passes | "The code looks right" |
| A subagent finished | The diff exists and tests run by you pass | The agent's report |
| Requirements met | Each criterion checked line by line with evidence | Passing tests |
| A task is complete | `sdd-task.py done` exiting 0 | A ticked box |

## Red flags

- "Should", "probably", "seems to", "I believe".
- Celebrating before checking: "Great!", "Perfect!", "Done!".
- "The output was long, so I skimmed it."
- Moving to the next task before the current one is verified.
- Trusting a tool's or an agent's success message without looking at the result.

## Rationalizations

| Excuse | Reality |
|--------|---------|
| "I just ran it a minute ago" | Since then you changed code. Run it again. |
| "It's a trivial change" | Trivial changes break builds daily. Ten seconds to verify. |
| "The linter passed" | A linter is not a compiler, and it's not your tests. |
| "The agent said it succeeded" | Verify independently. Agents report intent, not outcomes. |
| "I'm confident" | Confidence is not evidence. |

## Reporting

State results with evidence: "`pytest -q` → 142 passed, 0 failed (exit 0)". If something
failed or was skipped, say so plainly, with the output.
