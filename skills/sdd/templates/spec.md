# Spec: <Feature name>

Status: draft
Approved-Hash: <set at approval: Spec-Hash from assess-sdd-state.py --stamp>
Profile: standard
Owner: <who approves>
Date: <YYYY-MM-DD>
<!-- Prototype profile only: Profile: prototype · Timebox: 4h · Started: <YYYY-MM-DDTHH:MM> -->

## Problem
<Who has what problem today, and the evidence for it. 2–5 sentences.>

## Goals
- <Outcome that defines success, measurable where possible>

## Non-Goals
- <Explicitly out of scope; things a reasonable person might assume are included>

## User Stories

### US1 (P1, MVP): <title>
As a <role>, I want <capability> so that <benefit>.

**Acceptance criteria**
- AC1.1: Given <state>, when <action>, then <observable result>.
- AC1.2: Given <invalid input>, when <action>, then <error behavior>.

### US2 (P2): <title>
...

## Functional Requirements
- FR-001: The system MUST <testable behavior>. (US1; AC1.1)
- FR-002: The system MUST NOT <forbidden behavior>. (US1; AC1.2)

## Non-functional criteria
<Each NFR this feature must meet (from discovery.md, ADRs or Constraints) as a measurable criterion,
with the id it comes from and how it is measured. Delete if none apply.>
- AC-N1 (NFR-02): Given <load or state>, when <action>, then <measured result, e.g. p95 < 200 ms>,
  measured by <command or tool>.

## Cross-cutting
<Which concerns in docs/sdd/cross-cutting.md this feature touches, and what it does for each (a new
endpoint: authentication, authorisation, validation, logging, metrics, audit). A deviation from the
standard says why; the user approves it with the spec.>
- <concern: what this feature does>

## Edge Cases
- <Empty / invalid / huge / concurrent / dependency-down: the expected behavior for each>

## Impact
<Existing code only; delete in a new project. From reading the code, not from memory.>
- Touches: <modules, endpoints, tables, events, config the change will modify>
- Depends on it: <callers, public API consumers, other services, jobs, reports: who notices a change>
- Must not break: <current behavior that has to hold, each with an AC-R id below>
- Data: <existing data the change reads or migrates; backward compatibility; rollback>

**Regression criteria**
- AC-R1: Given <current state>, when <existing action>, then <today's result, unchanged>.

## Constraints
- <Performance: e.g. p95 < 200 ms at 50 rps>
- <New project only: Stack: <language, framework, storage, test runner> · Architecture: <one line> (ADR-NNNN, …)>
- <Any decision this spec rests on: ADR-NNNN. assess holds the spec until each cited ADR is accepted.>
- <Compatibility, security, platform, dependency limits>
- <Test-Env: where hostile or exhausting tests may run, e.g. Codespace or CI only (prototype, Reuse)>

## Mocked for the prototype
<Prototype profile only; otherwise delete. Each fake edge and what production needs.>
- <Auth: fixed demo user. Production: SSO via the company IdP>

## Demo Script
<Prototype profile only; otherwise delete. 3–8 steps a stakeholder watches, each with AC ids.>
1. <step> (AC1.1)

## Reuse
<Only for an artifact other people install and run (a CLI, skill, plugin, MCP server, API); otherwise
delete. See profiles/prototype.md, "Reusable artifacts".>
- Artifact-Dir: <folder the artifact lives in, e.g. artifact/; code outside it is only read>
- Build target: <the app, data or environment it is developed against>
- Held-out target: <another of the same kind, or unseen input variants, kept out of the build loop; where it comes from>
- Run: <the one command, after the README's setup>
- Forms: <how people use it: HTTP API, CLI or client, MCP server, skill or plugin; the core first, the rest thin wrappers>
- Model access: <environment variables for endpoint, key and model | n/a>
- Cost: <what each run reports (model, tokens, time) and the budget; with no model calls, latency or overhead>
- Ships from: <main after each green phase | at finish>

**Reuse criteria**
- AC-U1: Given the held-out target, when <the Run command>, then <the same bar as on the build target>, with no
  change to the artifact and nothing in it keyed to the build target.
- AC-U2: Given a fresh clone and only the README's setup (for every form in Forms), when <the Run command>, then it completes with no
  human step and writes results to <the results folder>.
- AC-U3: Given a run, then it reports <the Cost measures> within <the Cost budget>, and no key appears in
  code, logs or output.

## Assumptions
- <Decisions made without asking, marked (assumed), so they are visible at approval>

## Open Questions
- [NEEDS CLARIFICATION: <question>]
