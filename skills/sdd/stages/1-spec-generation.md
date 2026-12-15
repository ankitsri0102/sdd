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

1. Ground yourself in the code and the request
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
- **New project (no code yet):** ground yourself in the problem instead. Establish who the users
  are and what job they're doing, the core workflow, the data, the systems it must talk to, and
  the organisational constraints (identity, compliance, audit, hosting). If there is no git
  repository or no commit, bootstrap first (`disciplines/workspace-isolation.md`, "New project").
- **Prototype profile:** read `profiles/prototype.md` now. It changes steps 2, 3, 4, 7 and 8.

## 2. Size it

| Size | Signal | Spec shape |
|------|--------|------------|
| Small | One component, obvious behavior, under a day | Short spec: Problem, 1–2 stories, FRs, acceptance criteria |
| Medium | Several components, some design choices | The full template |
| Large | Several independent subsystems | **Split** into one feature per subsystem, each with its own `/sdd` cycle. Agree the order with the user. |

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

## 5. Write the spec

1. Copy `templates/spec.md` to `docs/sdd/<feature>/spec.md`.
2. Fill it in following these rules:

- Write **what and why**, never **how**. No file names, classes or libraries, unless the item is a
  stated constraint.
- **New project:** the approach picked in step 4, including its stack, *is* a stated constraint.
  Record it under Constraints as `Stack: <language, framework, storage, test runner>` and
  `Architecture: <one line>`. Stage 2 takes the stack from here, so it survives a new session.
- **Requirements must be testable.** Write `FR-###: The system MUST …`. Wording like "fast",
  "user-friendly" or "robust" must turn into a number or an observable behavior.
- **Each user story is independently valuable and demonstrable.** Order them by priority; P1 is the MVP.
- **Write acceptance criteria as Given/When/Then.** Every FR maps to at least one criterion.
- **Non-goals must be explicit.** Most scope creep comes from silent non-goals.
- **Mark every unknown `[NEEDS CLARIFICATION: question]`.** Do not invent answers.
- Leave the status as `Status: draft`.

## 6. Self-review (fix inline, then move on)

- [ ] Every FR is testable and maps to an acceptance criterion; every criterion maps to an FR.
- [ ] No placeholders: no "TBD", no "etc.", no "handle errors appropriately".
- [ ] Edge cases named: empty input, invalid input, concurrency, failure of dependencies, limits.
- [ ] Non-goals listed. Constraints (performance, security, compatibility) are quantified.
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
| "The stack is an implementation detail" | On a new project it's the biggest decision the user makes. Record it as a constraint. |
