# Discipline: Test-Driven Development

Applies to every task that adds or changes behavior: features, bug fixes, refactors.

**Exceptions require the user's say-so.** There are two ways to get it:

- **In the approved plan.** Setup scaffolding, generated code (framework generators, codegen),
  pure config and docs tasks marked `**Check:** …` in `tasks.md` are covered when the user
  approves the plan. Keep generated code; don't delete it for lacking a prior test. Run the
  stated check, and test-drive any behavior you add on top.
- **Explicitly.** Anything else, such as a throwaway spike or a behavior task the plan didn't
  mark, needs the user to agree in chat.

```
NO PRODUCTION CODE WITHOUT A FAILING TEST FIRST
```

If you wrote code before its test, **delete it** and start over. Don't keep it "as reference",
don't "adapt" it, don't peek at it. Delete means delete.

If you didn't watch the test fail, you don't know whether it tests the right thing. Breaking
the letter of this rule breaks its spirit too.

## Red → Green → Refactor

1. **RED.** Write one minimal test for one behavior.
   - Give it a clear name that states the behavior (`rejects_negative_attempts`, not `test1`).
   - Use real code. Mock only at true boundaries: network, clock, filesystem when unavoidable.
2. **Verify RED.** Run it with `sdd-task.py red <feature> <task> --test "<cmd>"`. It must **fail,
   for the expected reason**: a missing function or a wrong value, not a syntax error in the test.
   The script refuses a passing command and records the run for the ledger and the reviewer.
   For an exception the user agreed to, use `--waive "<reason>"` instead.
   - It passes immediately? Then you're testing existing behavior, or the test is wrong. Fix the test.
3. **GREEN.** Write the simplest code that passes. No extra features, no speculative options,
   no refactoring of other code.
4. **Verify GREEN.** Run the project's **whole** suite, not only your file. The output must be
   clean: no new warnings.
5. **REFACTOR.** Only while green. Remove duplication and improve names. Re-run after every change.
6. Commit.

## Characterization tests (changing existing code)

When code already exists, the first question isn't "what should it do?" but "what does it do
now, and who relies on that?". Pin that before you change anything:

1. Write a test that asserts today's behavior: the output, the error, the format, the side
   effect. Call the real code. Assert what it *does*, even if it looks wrong.
2. Record it: `sdd-task.py pin <feature> <task> --test "<cmd>"`. It must **pass** on the untouched
   code. A failing pin means the test describes what you *wish* the code did. Fix the test.
3. Now change the code. `done` re-runs the pin: if the behavior moved, the task isn't done.

A pin is not a RED. It proves nothing about new behavior, so a task that adds or changes
behavior still needs a failing test first. Only a `**Pin:**` task (behavior-preserving, marked
in the approved plan) may change production code on a pin alone.

If a pin locks in something that looks like a bug, don't "fix" it on the side. Someone may
depend on it. Raise it as an open question; the spec decides.

## Bug fixes

1. Write a test that reproduces the bug, and watch it fail.
2. Fix the root cause (`systematic-debugging.md`). Watch the test pass.
3. Regression check: revert the fix, see the test **fail**, then restore the fix and see it pass.

## Good tests

| Quality | Meaning |
|---------|---------|
| Minimal | One behavior. An "and" in the name means you should split it. |
| Clear | The name and assertion state intent. A reader learns the rule from the test. |
| Real | It asserts observable behavior, not which mocks were called. |
| Killable | You can name the production change that would make it fail. If you can't, it asserts nothing. |

## When stuck

| Symptom | Meaning |
|---------|---------|
| You have to mock everything | The code is too coupled. Inject the dependencies. |
| The test is huge to set up | The unit is doing too much. Split it. |
| You can't think of the test | You don't yet know the behavior. Re-read the spec's acceptance criterion. |

## Rationalizations

| Excuse | Reality |
|--------|---------|
| "Too simple to test" | Simple code breaks too. The test takes 30 seconds. |
| "I'll add tests after" | Tests-after answer "what does it do?". Tests-first answer "what should it do?" |
| "Tests after reach the same goal" | They pass by construction, so they prove nothing. |
| "I already tested it manually" | Manual testing isn't repeatable and isn't in CI. |
| "Deleting hours of work is wasteful" | Sunk cost. Unverified code is the expensive part. |
| "The code already exists, so I'll recommend a waiver" | A waiver is for a task with nothing to test, not for code written before its test. Set the code aside with `git stash push -u -- <files>` (recoverable, so nothing is destroyed), write the test, record it with `sdd-task.py red`, then implement to green. `red` refuses a test that passes, so it cannot run while the old code is in the tree. |
| "It's a refactor, nothing to test" | A refactor promises no change in behavior. Pin the behavior, then refactor. |
| "The legacy code has no tests, so TDD doesn't apply" | That is when it matters most. Pin first, then change. |
| "It's about the spirit, not the ritual" | The ritual *is* how the spirit gets enforced. |
| "Just this once" | That's how every skipped test began. |

## Checklist before marking a task done

- [ ] Every new behavior has a test that I saw fail first, for the right reason.
- [ ] Each test failed before the code existed and passes now.
- [ ] The whole suite is green, with no new warnings.
- [ ] No production code exists without a test that exercises it.

Can't tick every box? You skipped TDD. Go back.
