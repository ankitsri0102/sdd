# Stage 1: Spec Generation

**Announce:** "Stage 1: generating the spec for `<feature>`."

**Goal:** an approved `docs/sdd/<feature>/spec.md` that an engineer who has never seen this
conversation could build from, and a tester could check against.

```
NOTHING GETS BUILT UNTIL THE USER APPROVES THE SPEC
```

"Building" covers product code, scaffolding, installing dependencies, and writing `tasks.md`.
Reading and exploring the code are fine and expected.

## Checklist (one todo per item)

1. Ground yourself in the code and the request (existing code: map the project once, then trace the impact)
2. Size the work
3. Clarify with the user, one question at a time
4. Propose 2–3 approaches and get a pick
5. Write `spec.md`
6. Spec self-review
7. Independent spec review (a fresh subagent)
8. Present the spec for approval (**GATE**)
9. Hand off

## 1. Ground yourself

- Read the request, the referenced files, the README, CLAUDE.md/AGENTS.md, and the code near
  the change. Read `handoff.md`, or `validation.md` if validation routed back here.
- Note the existing conventions: language, test framework, layout, error handling.
- **Never ask what the code already answers.**
- **Existing code, no `docs/sdd/project.md` yet** (assess says so): map the project first. See
  "Map the project" below. It's done once per repository, not per feature.
- **Existing code:** trace the impact before you design anything. Find what the change touches
  and what depends on it: search for the callers of every function, endpoint, table, event and
  config key you expect to change. Check the public API, other services, jobs and reports. Read
  the tests around the area; untested behavior that callers rely on becomes an AC-R criterion.
  `project.md`'s Protected paths and Hard rules are constraints on every approach you propose.
- **New product from a problem statement:** run `stages/0-discovery.md` first. Once
  `docs/sdd/discovery.md` is approved, it's your grounding: read it, and cite its goals and NFR
  ids in the spec instead of asking again.
- **New project (no code yet):** ground yourself in the problem instead. Establish who the users
  are and what job they're doing, the core workflow, the data, the systems it must talk to, and
  the organisational constraints (identity, compliance, audit, hosting). If there is no git
  repository or no commit, bootstrap first (`disciplines/workspace-isolation.md`, "New project").
- **Prototype profile:** read `profiles/prototype.md` now. It changes steps 2, 3, 4, 7 and 8.

### Map the project (existing code, once per repository)

Write `docs/sdd/project.md` from `templates/project.md`, **from the code, not from memory**:

1. Read the README, the build and dependency files, the CI config, and the top-level layout.
2. Find the real commands: the ones CI runs for tests, lint, types and build. Copy them exactly.
   Don't run the suite here; `sdd-task.py baseline` does that in Stage 3.
3. Sketch the architecture: the main modules and their responsibilities, the data stores, the
   external systems and their contracts. A few lines each; this is a map, not documentation.
4. Note the conventions a new contributor must follow: error handling, logging, configuration,
   test layout, naming.
5. Propose **Protected paths** (generated, vendored, already-applied migrations, code other
   teams own) and **Hard rules** (API stability, data compatibility, compliance) from what you
   found. Then ask the user, one question: "Here is what I'd protect and the rules I'd keep;
   anything to add or remove?" These are theirs. The SDD hook asks before anyone edits a
   protected path (with the editor or from the shell), and before an edit removes or rewords a rule.
6. Stamp `Mapped-At:` with the commit (`assess-sdd-state.py --stamp`) and commit
   `docs(sdd): map the project`.

Later features read it and fix what's out of date. Adding to it is fine; dropping a protected
path or a rule needs the user. If the code has moved on a lot since `Mapped-At`, re-check the
sections the feature touches.

## 2. Size it

| Size | Signal | Spec shape |
|------|--------|------------|
| Small | One component, obvious behavior, under a day | Short spec: Problem, 1–2 stories, FRs, acceptance criteria |
| Medium | Several components, some design choices | The full template |
| Large | Several independent subsystems, or a whole product from a problem statement | A new product: **discovery first** (`stages/0-discovery.md`). Then **write a roadmap** (below), then one `/sdd` cycle per feature on it |

### Roadmap (large work, once)

When the request is bigger than one feature, don't write one giant spec. Write
`docs/sdd/roadmap.md` from `templates/roadmap.md`:

1. **Derive the features from the journeys**, not from a list of screens or components:
   1. Take the user journeys (`J1`, `J2`, … from `discovery.md`; without a discovery, write
      them with the user first: who does what, step by step, to reach which outcome).
   2. Under each journey step, list the capabilities the product needs for that step.
   3. Cut **vertical slices**: a feature is a set of capabilities that a user can see or use, and
      that can be built, tested and shipped on its own through every layer. "Database layer"
      or "all the APIs" is not a feature. Name each in kebab-case; that name becomes its folder.
   4. Note what each feature serves: `(serves: J1, M1)`. With a discovery, every feature serves
      a journey or a metric, and every journey and metric is served by some feature or is
      explicitly left out. `assess` warns about gaps while the roadmap is a draft.
2. **Score and order them.** For each feature: value (1–3: how much of the core journey or a
   metric it moves), effort (S/M/L), and risk (L/M/H: unknowns, external dependencies). Record
   the scores in the roadmap's "How the features were derived" table. The first release is the
   **MVP**: the smallest set of features that makes the `(core)` journey work end to end. Within
   a release, pull high-risk features forward, so surprises come early, then go by value over
   effort. With a discovery, its MVP scope is the first release, its later scope the next ones,
   and its "Not now" the "Not planned" list.
3. **New product: start with a walking skeleton.** The first MVP feature, marked `(skeleton)`, is
   the thinnest end-to-end path through the core journey: deployable through the pipeline to a
   real environment, with sign-in, configuration, logging, error handling and a health check
   built as the shared pieces `cross-cutting.md` names. It proves the architecture before
   features pile onto it; every other feature comes `(after: walking-skeleton)`.
4. Mark real ordering constraints with `(after: other-feature)`. Keep them few; most features
   should only depend on the MVP.
5. Show the user the releases and features in order, with what each one serves and its score, and ask them to approve it, the same way as
   a spec: `Status: approved` plus `Approved-Hash:` (Roadmap-Hash from `--stamp`). Only the user
   approves. `assess` holds new roadmap features until then, and again after any edit.

On a new project, record the architecture decisions (below), then the cross-cutting concerns
(below), before the first feature's spec.

Then run Stage 1 for the first feature. When a feature is done, `assess` moves to the next one
on the roadmap by itself and tells you when a whole release is complete. The roadmap is the
user's: changing priorities, adding a feature or moving one between releases is an edit they
re-approve.

### Architecture decisions (ADRs)

A decision that is expensive to reverse, or that every later feature inherits, is recorded as an
ADR in `docs/sdd/adr/<NNNN>-<title>.md` from `templates/adr.md`, and the user accepts it. A chat
message is not a record: the next session, and the next feature, read the ADR.

**When to write one:**
- **New project, before the first spec** (after the roadmap, if there is one). Cover what applies:
  language and runtime, framework, data store, hosting and deployment, identity and access,
  integration style (sync API, events, batch), multi-tenancy and data residency, and
  observability. Skip what doesn't apply; don't invent decisions to fill the list.
- **Any feature** whose picked approach (step 4) adds a new data store, framework, external
  service, protocol or cross-cutting pattern, or reverses an earlier ADR.
- **Existing code:** the decisions already in the code are facts, mapped into `project.md`. If
  the repository already keeps ADRs elsewhere (`docs/adr/`, `doc/decisions/`), link them from
  `project.md` and treat accepted ones as Hard rules. New decisions go in `docs/sdd/adr/`.

**How:**
1. Ground the drivers first (with a discovery, cite its NFR ids, constraints and risks): the NFRs and constraints (load, latency, availability, compliance,
   data residency, budget), and the organisation's facts (what the team knows, what ops can run,
   approved vendors and licences). Ask the user for the ones you can't find; one question each.
2. Give at least two real options per decision, each judged against the same drivers, with your
   recommendation and its reason. Prefer boring, well-supported technology the team already
   runs, unless a driver rules it out.
3. Put the decisions in one message: per ADR, the drivers, options, pick and consequences. The
   user accepts, changes or rejects each one. For each accepted ADR set `Status: accepted` and
   copy its `ADR-<NNNN>-Hash` from `--stamp` into `Approved-Hash:`. Only the user accepts.
4. Cite them in the spec's Constraints: `Stack: Python 3.12, FastAPI, PostgreSQL 16 (ADR-0001,
   ADR-0002)`. `assess` holds the feature at `spec / adr_pending` until every cited ADR is
   accepted, and again whenever an accepted one is edited.

An accepted ADR is not edited to change its mind. Write a new ADR with `Supersedes: ADR-<old>`,
set the old one's `Status: superseded by ADR-<new>` (the status line is not hashed), and update
the specs that cite the old one; those are spec changes the user re-approves.

**Prototype profile:** the `Stack:` and `Architecture:` lines are enough; write ADRs when the
prototype graduates.

### Cross-cutting concerns (once per product)

Authentication, authorisation, input validation, error handling, logging, metrics and tracing,
health checks, configuration and secrets, audit trail, data privacy and retention, performance,
resilience, API and data compatibility, accessibility, internationalisation, CI and
environments, testing levels: every feature touches some of these. Decided per feature, they come
out different each time. Write `docs/sdd/cross-cutting.md` from `templates/cross-cutting.md`:

- **New product:** after the ADRs. For each concern, the standard every feature follows, the
  shared piece that implements it (built by the walking skeleton), how it is checked (a test,
  a CI step, a review rule), and its source (an ADR, an NFR id, a regulation). A concern that
  doesn't apply says `n/a — <why>`. Show it to the user with the ADRs; the hard-to-reverse
  choices inside it (the identity provider, the tracing stack) are ADRs themselves.
- **Existing code:** when you map the project, or the first time a roadmap or ADR appears, write
  it from the code: how each concern is handled today, and where. Don't invent standards the
  code doesn't follow; mark a gap `gap — <what is missing>` and tell the user.

Later features follow it. Changing a standard is a change to this file the user agrees to; if it
is hard to reverse, it gets an ADR. `assess` adds the file to every stage's reading list.

## 3. Clarify

- **One question per message.** Ask only when the answer would change what gets built.
  Otherwise propose a default and state it out loud.
- Prefer multiple-choice questions with a recommended option, and give your reason.
- Ask about outcomes and constraints first, details last: what problem, for whom, what does
  success look like, what is explicitly out of scope, and what must not break.
- Play your understanding back in chunks of about 200 words and ask "is this right?" before you
  move on.

## 4. Approaches

Put 2–3 genuinely different approaches in a message of their own: a one-line summary, the
trade-offs, and your recommendation with its reason. Get a pick before writing the spec. Skip
this step only if there is a single reasonable approach, and say so.
If the pick adds a hard-to-reverse choice (a new data store, framework, external service,
protocol or cross-cutting pattern), write it up as an ADR for the user to accept (see
"Architecture decisions" above) and cite it in the spec.

## 5. Write the spec

1. Copy `templates/spec.md` to `docs/sdd/<feature>/spec.md`.
2. Fill it in following these rules:

- Write **what and why**, never **how**. No file names, classes or libraries, unless the item is a
  stated constraint.
- **New project:** the approach picked in step 4, including its stack, *is* a stated constraint.
  Record it under Constraints as `Stack: <language, framework, storage, test runner>` and
  `Architecture: <one line>`, each citing the accepted ADRs behind it (`ADR-0001`). Stage 2
  takes the stack from here, so it survives a new session.
- **Requirements must be testable.** Write `FR-###: The system MUST …`. Wording like "fast",
  "user-friendly" or "robust" must turn into a number or an observable behavior.
- **Each user story is independently valuable and demonstrable.** Order them by priority; P1 is the
  MVP. If the user wants to ship the P1 stories before the rest, say so in the spec: Stage 2 puts
  a release cut-line after them.
- **Write acceptance criteria as Given/When/Then.** Every FR maps to at least one criterion.
- **Non-goals must be explicit.** Most scope creep comes from silent non-goals.
- **Existing code: fill in `## Impact`.** List what the change touches, who depends on it, what
  must not break, and the data it reads or migrates (with backward compatibility and rollback).
  Each "must not break" item gets a regression criterion, `AC-R1: Given …, when …, then <today's
  result, unchanged>`. Stage 2 pins each one with a characterization test before the code moves.
  assess warns while the section is missing.
- **Non-functional criteria.** For each NFR this feature must meet (from `discovery.md`, an ADR
  or a Constraint), write a measurable criterion under `## Non-functional criteria`:
  `AC-N1 (NFR-02): Given 50 rps for 5 minutes, when listing orders, then p95 < 200 ms, measured
  by <command>`. Stage 2 gives each one a task that measures it; Stage 4 records the number. A
  quantified Constraint with no AC-N is a target nobody checks.
- **Cross-cutting.** If `docs/sdd/cross-cutting.md` exists, list under `## Cross-cutting` each
  concern the feature touches and what it does for it (a new endpoint: authentication,
  authorisation, validation, logging, metrics, audit). A deviation from the standard says why.
- **Mark every unknown `[NEEDS CLARIFICATION: question]`.** Do not invent answers.
- Leave the status as `Status: draft`.

## 6. Self-review (fix inline, then move on)

- [ ] Every FR is testable and maps to an acceptance criterion; every criterion maps to an FR.
- [ ] No placeholders: no "TBD", no "etc.", no "handle errors appropriately".
- [ ] Edge cases named: empty input, invalid input, concurrency, failure of dependencies, limits.
- [ ] Non-goals listed. Constraints (performance, security, compatibility) are quantified.
- [ ] Every NFR the feature must meet is an AC-N criterion with how it is measured.
- [ ] `## Cross-cutting` names every concern the feature touches, and follows `cross-cutting.md`.
- [ ] Existing code: `## Impact` names the callers and consumers you found, and every "must not
  break" item has an AC-R criterion. No approach breaks a Hard rule in `project.md`.
- [ ] The spec is proportionate: a 3-line change does not get a 3-page spec.

## 7. Independent review

Dispatch a fresh subagent with `prompts/spec-reviewer.md`, giving it the spec path only.
Do not paste the conversation. Sort what comes back into three groups:

- **Answered by the spec.** The reviewer missed it; no change.
- **Minor.** Decide it yourself, fold it into the spec, and note it as "(assumed)".
- **The user's call.** Ask the user, one question at a time, most important first.

Without a subagent tool, do this review yourself as a separate pass, in the reviewer's role.

## 8. Approval gate

Show the user the spec path and a summary of 5–10 lines: stories, key requirements, non-goals,
and the assumptions you made. Ask: **"Approve this spec, or tell me what to change?"**
- Changes requested: revise and ask again.
- Explicit approval:
  1. Set `Status: approved`.
  2. Run `assess-sdd-state.py --stamp` and copy `Spec-Hash` into `Approved-Hash:`. This ties the
     approval to this exact text. Any later edit sends the spec back for re-approval.
  3. Commit (`docs(sdd): approve spec for <feature>`).
- **Revising an approved spec** (routed back from validation or the audit): set `Status: draft`
  first, make the changes, and come back through this gate. Show the user what changed.

## 9. Hand off

Write `handoff.md` with `From: spec` and `To: tasks`. Include the decisions made, the
assumptions, and anything the planner must know (constraints, risky areas).

## Red flags

| Thought | Reality |
|---------|---------|
| "I'll fill in sensible defaults" | Good, but say them out loud in the spec, marked (assumed). |
| "Let me offer a long menu of options" | Menus steer. Ask what they want, then propose. |
| "I'll ask everything at once to save time" | A wall of questions gets shallow answers. Ask one at a time. |
| "Let me sketch the code to see if it works" | That's building. Use a throwaway spike *only* if the user asks for one. |
| "The user said 'just do it', so the spec can be skipped" | Write a short spec with stated defaults and get a one-word approval. In the same message, say they can reply "leave sdd" to drop the workflow. |
| "This requirement is obvious, no criterion needed" | Without a criterion it can't be checked. Write it. |
| "It's only a small fix to an approved spec, no need to re-ask" | Every spec change needs approval. The Approved-Hash check will catch it anyway. |
| "I know this codebase, no need to map it" | The next session doesn't. `project.md` is how it knows. |
| "Nothing else calls this" | Prove it with a search, and write the result under Impact. |
| "The stack is an implementation detail" | On a new project it's the biggest decision the user makes. Record it as a constraint. |
