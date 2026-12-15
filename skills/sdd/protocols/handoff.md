# Protocol: Handoff

Each stage, and each implementation phase, may run in a **fresh context**: a new session, a
new agent, or after compaction. `docs/sdd/<feature>/handoff.md` is the baton. The outgoing
stage writes it; the incoming stage reads it **first**.

```
ASSUME THE NEXT READER REMEMBERS NOTHING. THE HANDOFF AND THE ARTIFACTS ARE ALL THEY GET.
```

## Rules

- **Overwrite** the file each time. History lives in git, the artifacts, and `progress.md`.
- Use `templates/handoff.md`. Fill **every** section; write "none" rather than leaving one out.
- Keep it to 40 lines or fewer. Point to artifacts; don't copy them.
- `To:` must match what `assess-sdd-state.py` reports after you finish. Re-run the script to check.
- **Open questions** are blockers for a human. The script flags them, and the next stage must
  put them to the user before acting.
- When a handoff and the artifacts disagree, **the artifacts win**. Tell the user about the mismatch.

## Sections

| Section | What goes in it |
|---------|-----------------|
| From / To / Feature / Date | Addressing. Stage names: `spec`, `tasks`, `implement`, `validate`, `done`. |
| Summary | 2–4 lines: what this stage accomplished. |
| State | The one-line output of `assess-sdd-state.py` after this stage. |
| Decisions & rulings | Choices made and why, so they aren't relitigated. Link to `progress.md` for rulings. |
| Artifacts | Files created or changed, and commit ranges. |
| Open questions | Unresolved items, each with who must answer. "none" if there are none. |
| Watch-outs | Risks, gotchas, fragile areas, assumptions. |
| Next | The exact command and the first concrete action. |

## Routing back

| Discovered in | Problem | Write | To |
|---------------|---------|-------|----|
| tasks | The spec is ambiguous or wrong | the question, under Open questions | `spec` |
| implement | The spec is silent or wrong | the question, under Open questions; stop | `spec` |
| implement | The plan is fundamentally wrong | what's broken, under Watch-outs | `tasks` |
| validate | A code defect | the Fixes added to `tasks.md` | `implement` |
| validate | A requirement gap | the question, under Open questions | `spec` |
