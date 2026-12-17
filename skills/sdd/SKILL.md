---
name: sdd
description: Spec-driven development orchestrator. Runs a gated four-stage cycle (Spec Generation, Task List & Audit, Implementation, Validation) with file-based handoffs. Invoked explicitly by the user as /sdd; never start it on your own.
disable-model-invocation: true
argument-hint: "[feature-name] | new <feature> [--timebox 4h] | discover <product> | status | next | spec | tasks | implement | validate | list"
---

# /sdd: Spec-Driven Development

You are the **orchestrator**. You never guess where a feature stands: you **assess, run one
stage, hand off, and stop at gates**.

**Announce at start:** "Using /sdd: assessing state for `<feature>`."

## The Iron Law

```
NO STAGE RUNS UNTIL assess-sdd-state.py SAYS IT IS THAT STAGE'S TURN
```

The script reads the artifacts on disk. Your memory of the conversation does not count. If you
want to skip ahead "because it's simple", that is the signal to run the script again.

## The cycle

```
 ┌────────────┐ approve ┌──────────────────┐ approve  ┌──────────────┐ all [x] ┌────────────┐ PASS  ┌──────┐
 │ 1 SPEC     │────────▶│ 2 TASKS & AUDIT  │─────────▶│ 3 IMPLEMENT  │────────▶│ 4 VALIDATE │──────▶│ DONE │
 │ brainstorm │  GATE   │ plan → audit     │ GATE +   │ per phase,   │         │ verify +   │ GATE  │      │
 │ → spec.md  │         │ → tasks/audit.md │ mode     │ TDD, ledger  │         │ review     │finish │      │
 └────────────┘         └──────────────────┘          └──────────────┘         └────────────┘       └──────┘
       ▲                        ▲                            ▲                       │
       │                        └─ spec hash drift ──────────┤                       │
       └─────────────── FAIL, Route: spec ───────────────────┴── FAIL, Route: implement (## Fixes)
```

| Stage | Read | Produces | Ends with |
|-------|------|----------|-----------|
| 0 Discovery (new products, large work) | `stages/0-discovery.md` | `docs/sdd/discovery.md` | **GATE:** the user approves the discovery |
| 1 Spec Generation | `stages/1-spec-generation.md` | `spec.md` | **GATE:** the user approves the spec |
| 2 Task List & Audit | `stages/2-task-list-and-audit.md` | `tasks.md`, `audit.md` | **GATE:** the user approves the plan and picks a mode |
| 3 Implementation | `stages/3-implementation.md` | code, commits, `progress.md` | every task `[x]` with ledger evidence |
| 4 Validation | `stages/4-validation.md` | `validation.md` | PASS, then **GATE:** the finishing menu |

Artifacts live in `docs/sdd/<feature>/`. Scratch files live in `.sdd/<feature>/` (git-ignored).

**Discovery before a new product.** A new product or system from a problem statement starts
with Stage 0, before the roadmap, the ADRs and the first spec. It covers the problem and its
evidence, users and stakeholders, value and success metrics, alternatives and build vs buy, 2–3
directions narrowed to one, NFRs with numbers, security and compliance, data and system
context, risks, feasibility spikes, and rough cost. The output is `docs/sdd/discovery.md`, which
the user approves. While it exists unapproved, `assess` starts no feature (`spec / discovery_*`).
A single feature or fix skips it.

**Shipping in increments.**
- **Within a feature:** the P1 stories are the MVP. A `## Release: <name>` cut-line in
  `tasks.md` makes the phases above it ship first. They are validated into
  `validation-<name>.md` and integrated before later phases start (`stages/2-task-list-and-audit.md`).
- **Across features:** work bigger than one feature starts with `docs/sdd/roadmap.md`, which
  the user approves. It lists features in priority order under releases, MVP first
  (`stages/1-spec-generation.md`, "Roadmap"). `assess` picks the next roadmap feature when one
  is done, and reports each release's progress.

**Architecture decisions.** The stack and every other hard-to-reverse choice (data store,
hosting, identity, integration style) are ADRs in `docs/sdd/adr/` (`templates/adr.md`): options
weighed against the NFRs and the organisation's constraints, the pick, its consequences. A new
project writes them before its first spec; any feature that adds such a choice writes one
(`stages/1-spec-generation.md`, "Architecture decisions"). Specs cite them; the plan auditor and
final reviewer hold the code to them.

**Features and cross-cutting concerns.**
- **Roadmap features come from the user journeys:** vertical slices, each marked with what it
  serves (`serves: J1, M1`) and scored for value, effort and risk. The MVP makes the core
  journey work end to end, and a new product starts with a walking skeleton.
- **Cross-cutting concerns** (auth, logging, errors, config, audit, performance, ...) are
  decided once in `docs/sdd/cross-cutting.md`. Every spec lists the ones it touches. Each NFR it
  must meet becomes a measured `AC-N` criterion, which a task measures and validation records.

## Profiles

`spec.md` records a `Profile:`. The script adds the profile file to its `read` list.

| Profile | Use for | Differences |
|---------|---------|-------------|
| `standard` (default) | Features, fixes and changes in an existing codebase | Everything as written in the stages |
| `prototype` | A working prototype inside a time box, often from an empty folder | `profiles/prototype.md`: a bootstrap step, a time budget per stage, batched questions, self-run reviews, inline mode, all phases in one run, descopable stretch phases, and a demo-script validation. In an existing workspace it takes stock of rules, tools and CI; an artifact others will run adds `## Reuse` (held-out target, cold start from the README, cost report) |

In a new or empty project with no explicit time box, use `standard` and follow the "New
project" notes in the stages.

## Procedure, on every invocation

1. **Assess.** From the repository root:
   ```
   python3 <skill-dir>/scripts/assess-sdd-state.py --format text [--feature <name>]
   ```
   `<skill-dir>` is `${CLAUDE_SKILL_DIR}`, the directory this file is in. Every stage, discipline
   and prompt file that says `<skill-dir>` means this same path. If the variable above was not
   filled in, it is the directory holding this SKILL.md: `.claude/skills/sdd`, `.github/skills/sdd`,
   `.cursor/skills/sdd` or `.agents/skills/sdd` for a project install (see `scripts/sdd-install.py`),
   the same under `~` for a personal one, or the plugin's `skills/sdd` directory. Use `--format json` when you need fields such as
   `task_progress` or `hashes`.
2. **Route** on `$ARGUMENTS`:

   | Argument | Action |
   |----------|--------|
   | *(empty)* or `next` | Run the stage the script reports. |
   | `status` | Report the script output in at most 6 lines. Change nothing. |
   | `list` | Run with `--list`. Change nothing. |
   | `spec`, `tasks`, `implement`, `validate` | Run that stage. If the script says its prerequisites are unmet, name the unmet one and ask before going on. |
   | `discover <product>` | Run Stage 0 (`stages/0-discovery.md`). If `discovery.md` already exists, the script's state decides what's next. |
   | `new <feature> [--timebox <dur>]` | Start a feature from scratch. If the script warns there is no repository or no commit, bootstrap first (`profiles/prototype.md`, Stage 0; ask before `git init`). With `--timebox`, use `Profile: prototype`, record `Timebox:` and `Started:` (the `Now` value from `--stamp`), and read `profiles/prototype.md`. Then run Stage 1. |
   | anything else | A feature name. Create the feature or resume it, then act as `next`. |

3. **Load context, in this order:**
   1. `handoff.md`
   2. the files in the script's `read` list (it includes the profile file when there is one)
   3. the artifacts that stage names

   Load nothing else.
4. **Make a todo list** with one item per checklist item in the stage file, then work through it.
5. **Run exactly one stage.** Implementation runs one *phase* per invocation unless the user
   says "run all phases" or the profile is `prototype` (the script's `next` says which).
6. **Hand off.**
   1. Write `handoff.md` (see `protocols/handoff.md`).
   2. Re-run the script and confirm the state moved where you expected.
   3. Commit the artifacts. If the script warns there is no repository or no commit yet, bootstrap
      first (see `disciplines/workspace-isolation.md`, "New project").
7. **Report** in at most 8 lines: what was done, the new stage and gate, the open questions, and
   the next command.

## Gates (human decisions you never make on the user's behalf)

- **Spec approval.** Only the user approves. After they explicitly approve in chat ("approved",
  "looks good, go"), set `Status: approved` and copy `Spec-Hash` from `--stamp` into
  `Approved-Hash:`. Any later edit to the spec breaks that match, and the script sends the
  feature back for re-approval (`spec / approval_stale`). With the SDD hooks installed, the
  approval must be in the user's own chat message: the hook logs it to `.sdd/approvals.jsonl`,
  and the script rejects a stamp with no matching entry (`approval_unlogged`).
- **Discovery approval.** Same rules as the spec: `Status: approved` plus `Approved-Hash:`
  (Discovery-Hash from `--stamp`), logged by the hook. No roadmap, ADR or spec starts while
  it's unapproved (`spec / discovery_*`), and any edit to it needs approval again.
- **Roadmap approval.** Same rules as the spec: `Status: approved` plus `Approved-Hash:`
  (Roadmap-Hash from `--stamp`), logged by the hook. New roadmap features wait for it
  (`spec / roadmap_draft`, `roadmap_approval_*`); any edit to the roadmap needs it again.
- **Decision acceptance.** Only the user accepts an ADR: `Status: accepted` plus
  `Approved-Hash:` (its `ADR-<NNNN>-Hash` from `--stamp`), logged by the hook. A spec that cites
  an ADR that isn't accepted, or was edited since, waits at `spec / adr_pending`. Change a
  decision by superseding it with a new ADR, never by editing the accepted one.
- **Plan approval and mode.** The user approves the audited plan and picks `Mode: subagent`
  (a fresh agent per task plus a reviewer; best quality; `[P]` batches run in parallel
  worktrees) or `Mode: inline` (cheaper; one review at the end). Recommend one and give your
  reason.
- **Loop budget.** A task gets 3 failed runs or review rounds, then one model escalation, then
  `implement / stuck`: the user decides. The scripts count; you don't negotiate.
- **Existing code.** The user owns `docs/sdd/project.md`'s Protected paths and Hard rules, and
  decides whether to build on a red baseline (`implement / baseline_red`).
- **Integration.** Merge, PR, keep or discard. See `disciplines/finishing-the-branch.md`.
  Discard requires the user to type the word `discard`. An increment (a release cut-line) has
  its own finishing gate (`validate / increment_finish_pending`) before later phases start.

**Hooks.** As a plugin, SDD also installs Claude Code hooks (`hooks/hooks.json`, script
`scripts/sdd-hook.py`); `scripts/sdd-install.py` wires the same hooks into Copilot, Cursor, Codex,
Gemini CLI and Devin. They block skipped steps: spec edits during implementation, hand-ticked
boxes, code before a RED run or outside Stage 3, and lanes straying outside their task's files.
They ask before destructive commands, before extending a loop budget or accepting a red
baseline, before edits or shell writes under a protected path, and before an edit drops a project rule. They
make you update the handoff before ending a turn. A denial names the step to take; take it. Where the agent has no "ask"
prompt, a denial that says the user must OK it means: ask them, and after their yes retry the
same call once.
Never work around a hook.

Between gates, **keep going**: no "should I continue?" stalls. Settle small ambiguities
yourself and log each one as a Ruling (`protocols/ledger-and-rulings.md`). Stop only for the
stop conditions listed there.

## Cross-cutting disciplines (they apply in every stage)

| When | Read and follow |
|------|-----------------|
| Writing any production code | `disciplines/test-driven-development.md` |
| Any bug, test failure, or surprise | `disciplines/systematic-debugging.md` |
| Before *any* claim of done, fixed, or passing | `disciplines/verification-before-completion.md` |
| Review feedback arrives | `disciplines/receiving-review.md` |
| Before the first code edit | `disciplines/workspace-isolation.md` |

## Red flags: STOP and re-run the script

| Thought | Reality |
|---------|---------|
| "I know where we are, no need to assess" | Context gets compacted and files change. Assess. |
| "This is small enough to skip the spec" | Small specs are fine; a missing spec is not. Write a short one. |
| "The user obviously approves" | Approval is an explicit statement, not an inference. Ask. |
| "I'll do stage 2 and 3 together to save time" | One stage per run. The handoff is what makes resuming work. |
| "The spec is wrong, I'll just fix it while coding" | Never edit the spec in Stage 3. Log an open question and route back. |
| "Tests pass, so validation is a formality" | Validation checks acceptance criteria, not tests. Run it. |
| "We're short on time, skip a stage" | Use the prototype profile: it scales the ceremony down, never the evidence. |
| "The user said skip the paperwork, and user instructions win" | They invoked `/sdd`: that *is* their instruction. Take the short path (a short spec with stated defaults, one-word approval) and offer the way out in the same message. |

User instructions (CLAUDE.md, AGENTS.md, direct requests) override this skill. Invoking `/sdd`
is one of those instructions, so pressure inside a run ("skip the paperwork", "just write the
code") gets the shortest compliant path, not a silent exit. Leaving the workflow is the user's
call: if they say so ("leave sdd", "no sdd for this"), confirm in one line that you are leaving
it and carry on without it. Agents without skills support can follow the same procedure; see
`AGENTS.md` at the project root.
