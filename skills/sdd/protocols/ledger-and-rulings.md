# Protocol: Ledger, Rulings, and Stop Conditions

## Ledger (`docs/sdd/<feature>/progress.md`)

The ledger is an append-only record that survives compaction, new sessions, and `git clean`,
because it is committed. **When it disagrees with your memory, the ledger and `git log` win.**

Lines are appended **only** by `scripts/sdd-task.py`:

| Line | Written by | Meaning |
|------|------------|---------|
| `- Task T004: complete (commits a1b2c3d..e4f5a6b, red: \`cmd\` → exit 1, tests: \`cmd\` → exit 0 — 12 passed) review clean` | `done` | Verified completion, with evidence. `red:` is the failing run recorded by `sdd-task.py red` (`waived` or `none` otherwise) |
| `- Ruling: T004 has no failing-test step — <reason> — …` | `red --waive` | A TDD exception the user agreed to |
| `- Task T004: complete (…, red: none (behavior pinned), pinned: \`cmd\` → exit 0, …)` | `done` | A `**Pin:**` task: its characterization test passed before and after the change |
| `- Baseline: green at a1b2c3d — \`cmd\` → exit 0 — 212 passed` | `baseline` | The suite on the untouched code, before the first task |
| `- Ruling: baseline red at a1b2c3d accepted by the user — <their words> — …` | `baseline --accept-red` | The user chose to build on a failing suite; Stage 4 compares failures with `baseline.log` |
| `- Task T004: complete (commits a1b2c3d..e4f5a6b (lane sdd-lane/<feature>-T004), …, failed runs: 2, review rounds: 1)` | `done` | The same line for a task built in a parallel lane (the range is the lane's own commits) or after fix loops |
| `- Ruling: T004 escalated to <model> after 3 failed runs — <reason> — …` | `escalate` | The one model escalation a task's loop budget allows |
| `- Ruling: T004 loop budget extended by the user — <their words>` | `unblock` | The user chose to keep going after the budget ran out |
| `- Ruling: <decision> — <why> — <cost if wrong>` | `ruling` | A judgment call made without asking |
| `- Deferred: <minor finding>` | `defer` | A Minor review finding left for later |
| `- Descoped: T009 — <reason>` | `descope` | A stretch task dropped to fit a time box (prototype profile); the box becomes `[-]` |

`assess-sdd-state.py` cross-checks the ledger against `tasks.md`. A `[x]` task with no ledger
line is flagged as **checked without evidence**.

## Rulings, not stalls

Between gates you will hit small ambiguities: a name mismatch between tasks, a path that moved,
an unspecified log message. **Decide, record the decision, and continue.** Don't stop to ask.

A good ruling states:
1. the **decision**;
2. **why** (the evidence or principle behind it);
3. **what it costs if it's wrong**, so the user can audit cheaply.

```
python3 <skill-dir>/scripts/sdd-task.py ruling <feature> \
  "T006 returns [] on empty input instead of raising — matches existing list_* helpers — callers needing an error must check length"
```

Every ruling is listed back to the user at the end of Stage 4 under "Rulings I made".

## Stop conditions

Stop and ask the user **only** for these:

1. **Irreversible or destructive** operations: deleting data, migrations on shared data,
   `--force`, `rm -rf` outside scratch.
2. **Security-sensitive** actions: secrets, permissions, auth, external exposure.
3. **Side effects outside the workspace**: pushing shared branches, publishing, deploying,
   sending messages.
4. **Broken foundations**: the plan or spec is wrong badly enough that every path is a guess.
   Route back through the handoff.
5. **A gate**: spec approval, plan approval and mode, or the integration choice.

Anything else gets a ruling and you continue. "Should I continue?" between tasks is a stall.

## Narration

Between tool calls, write at most one short line. Write full reports at handoff time, not in
between.
