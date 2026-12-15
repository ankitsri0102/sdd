# Audit: <Feature name>

Verdict: <PASS | FAIL>
Auditor: <subagent model | self (no subagent tool)>
Spec-Hash: <from --stamp>
Tasks-Hash: <from --stamp>
Date: <YYYY-MM-DD>

## Coverage
| Requirement | Task(s) | Tested? |
|-------------|---------|---------|
| FR-001 / AC1.1 | T003 | yes |

## Findings and resolutions
| # | Severity | Finding | Resolution |
|---|----------|---------|------------|
| 1 | Important | T005 consumes `load_policy`, T004 produces `parse_policy` | Renamed in T005 |

## Spec defects
- <none | issue → routed to Stage 1>

## Risks to watch during implementation
- <risk: mitigation>
