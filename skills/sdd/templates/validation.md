# Validation: <Feature name>

Increment: <whole feature | MVP: the release name, for validation-<name>.md>
Verdict: <PASS | FAIL>
Route: <none | implement | spec>
Reviewer: <subagent model | self (no subagent tool)>
Spec-Hash: <from --stamp>
Tasks-State: <from --stamp>
Commit: <from --stamp>
Integration: <pending | merged | pr | kept | discarded>
Date: <YYYY-MM-DD>

## Automated gates
| Command | Result (verbatim) |
|---------|-------------------|
| `<test cmd>` | <N passed, 0 failed, exit 0> |
| `<lint cmd>` | <0 errors> |
| `<type/build cmd>` | <exit 0> |

## Acceptance evidence
| Criterion | Evidence (command / action → observed) | Result |
|-----------|----------------------------------------|--------|
| AC1.1 | `pytest tests/x::test_y -q` → 1 passed | PASS |
| AC1.2 | `curl -s :8080/items?limit=-1` → 400 `{"error":"limit"}` | PASS |
| AC-N1 | `k6 run load/orders.js` → p95 143 ms at 50 rps (target < 200 ms) | PASS |
| AC-U2 | fresh `git clone` → README setup + `./run.sh sample` → exit 0, `out/report.md` written | PASS |

## Cross-cutting
| Concern | Check | Result |
|---------|-------|--------|
| <Authentication> | <`pytest tests/test_auth.py::test_orders_requires_login` → 1 passed> | PASS |

## Non-goals and constraints
- <non-goal X: confirmed absent (how)>
- <constraint p95 < 200 ms: measured 140 ms (how)>

## Final review
- Critical: <none | list>
- Important: <none | list>
- Minor: <deferred to progress.md>

## Failures and routing
- <none | finding → FIX task T0NN | spec question>

## Build cost
<Only when the submission asks: the coding agent's model and token use for the build, from its usage view.>
- Build cost: <model, input/output tokens, from where>

## Production gaps
<Prototype profile only: every mock, shortcut, descoped item and deferred finding, with what production needs.>
- <none | item: what production needs>

## Residual risks
- <none | list>
