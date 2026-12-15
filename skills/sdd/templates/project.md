# Project context: <project name>

<!-- docs/sdd/project.md. Written once, when /sdd first runs in a repository that has code, then
     read by every stage of every feature. Describe what the code IS, from the code; the spec
     says what a feature should change. Keep it to 1–2 screens. -->

Mapped-At: <commit sha, from assess-sdd-state.py --stamp>

## System
<What it does and for whom, in 2–5 lines. The runtime shape: service, CLI, library, monorepo.>

## Architecture
- <component or module path>: <responsibility; who calls it>
- <data store>: <what lives there; who owns the schema>
- <external system>: <how we talk to it; the contract (API version, event names)>

## Decisions
<Where this project's architecture decisions live (docs/sdd/adr/, or an existing docs/adr/), and
the accepted ones every feature must respect, one line each.>
- <ADR-0001: Use PostgreSQL for orders>

## Conventions
- <language and version, framework, layout>
- <error handling, logging, configuration, dependency injection, naming>
- <test framework, where tests live, fixtures and test doubles in use>

## Commands
<Each one exactly as CI runs it. `sdd-task.py baseline` runs Test; Stage 4 runs all of them.>
- Test: `<full suite, e.g. pytest -q>`
- Lint: `<cmd or none>`
- Types: `<cmd or none>`
- Build: `<cmd or none>`

## Protected paths
<Paths whose edits need the user's OK every time (the SDD hook asks): generated code, vendored
code, migrations already applied, code another team owns, regulated modules. One per line, as a
glob in backticks; `dir/` covers the folder.>
- `<glob>` — <why>

## Hard rules
<Rules every feature must keep, as checkable statements: public API stability, data compatibility,
security or compliance requirements. The final review checks every one. Removing or rewording a
rule needs the user's OK (the SDD hook asks); adding one doesn't.>
- <e.g. Endpoints under /api/v1 never change shape; breaking changes go to /api/v2.>

## Known risks
- <fragile areas, flaky tests, missing coverage, slow suites: what a newcomer would trip over>
