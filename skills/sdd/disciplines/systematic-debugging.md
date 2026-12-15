# Discipline: Systematic Debugging

Applies to any bug, test failure, build break, or unexpected behavior. It applies *especially*
under time pressure, when a "quick fix" looks obvious, or after one fix has already failed.

```
NO FIXES WITHOUT ROOT-CAUSE INVESTIGATION FIRST
```

Fixing a symptom counts as a failure. Finish Phase 1 before you propose any fix.

## Phase 1: Root cause

1. **Read the whole error**: the full stack trace, line numbers, and every message.
2. **Reproduce it reliably.** If you can't, gather more data (logs, inputs, environment). Don't guess.
3. **Check what changed**: `git diff`, `git log -5`, dependency bumps, config, environment.
4. **Multi-component systems.** Instrument each boundary: log what goes in and comes out of
   every layer. Run once and see *where* it breaks before asking why.
5. **Trace backward.** Follow the bad value from the symptom back to its source.

## Phase 2: Pattern

1. Find similar code in this codebase that works.
2. Read the working example fully.
3. List **every** difference between the working and broken code, however small.

## Phase 3: Hypothesis

1. State exactly one hypothesis, as: "I think **X** is the root cause because **Y**."
2. Make the smallest change that tests it. Change one variable at a time.
3. If it's wrong, discard it fully and form a new one. Don't stack fixes.
4. If you don't know, say **"I don't understand X"** and gather more data. That is a legitimate result.

## Phase 4: Fix

1. Write a failing test that reproduces the bug (`test-driven-development.md`).
2. Make a single fix at the root.
3. Verify it (`verification-before-completion.md`).
4. If the fix failed, **count your attempts**. In Stage 3 the scripts count for you: each failed
   `sdd-task.py done` run and each review round (`sdd-task.py fix`) is one, kept in
   `.sdd/<feature>/<task>/loop.json`.
   - Fewer than 3: go back to Phase 1 with what you've learned.
   - **3 or more: stop.** This is not a bad hypothesis; the architecture is wrong. `done` and
     `fix` now refuse. You may escalate the model once (`sdd-task.py escalate`); if that fails
     too, write it up in the handoff and discuss with the user. Never work around the counter.

## Red flags: STOP, go back to Phase 1

- "Quick fix for now, investigate later."
- "Let me just try changing X and see."
- "One more attempt" after two have already failed.
- Each fix reveals a new problem somewhere else.
- Adding sleeps, retries, or try/except to make a failure go away.

The user saying any of "stop guessing", "is that actually happening?" or "we're going in
circles" is the same signal.

## Rationalizations

| Excuse | Reality |
|--------|---------|
| "It's obviously X" | Then Phase 1 takes a minute and confirms it. |
| "No time to investigate" | Guessing costs more time. Systematic is faster. |
| "It's a flaky test" | Flaky means nondeterministic. Find the nondeterminism. |
| "It works on my machine" | Then the difference between environments is the bug. List the differences. |
| "There's no root cause" | About 95% of those are incomplete investigations. |
