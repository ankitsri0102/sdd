# Profile: Prototype (time-boxed, greenfield-friendly)

Use when the user wants a **working prototype inside a fixed time box**, for example "take this
enterprise problem from idea to a working prototype in 4 hours", often in an empty folder.
It is selected by `/sdd new <feature> --timebox 4h` or when the user asks for a time-boxed
prototype, and it is recorded in `spec.md`:

```
Profile: prototype
Timebox: 4h
Started: 2026-12-14T09:00      # when /sdd new ran; `assess --stamp` prints Now
```

The four stages, the gates and the Iron Laws are unchanged. **The ceremony scales down, the
evidence does not.** A prototype still has an approved spec, an audited plan, tests for its
logic, and a validation verdict backed by evidence.

```
CUT SCOPE, NEVER EVIDENCE. A SMALLER PROTOTYPE THAT WORKS BEATS A BIGGER ONE THAT MIGHT.
```

## Budget

`assess-sdd-state.py` reports elapsed and remaining minutes, and warns when the current stage
runs past its share of the box. The shares (cumulative, at the end of each stage):

| Stage | Share of box | In a 4 h box | Ends by |
|-------|--------------|--------------|---------|
| 0 Bootstrap + 1 Spec | 15% | ~35 min | 0:35 |
| 2 Tasks & audit | 10% | ~25 min | 1:00 |
| 3 Implementation | 60% | ~2 h 25 min | 3:25 |
| 4 Validation + finish | 15% | ~35 min | 4:00 |

When the script says **"Behind the time box"**, cut scope at the next checkpoint (see
Descoping). When it says **"Time box spent"**, stop building and validate what exists.

## Stage 0: Bootstrap (empty folder, ~5 min)

Do this before Stage 1 when the folder has no git repository or no commits. The spec-approval
commit needs it.

1. Ask once: "This folder isn't a git repository. Initialise one here?" (Creating a repo in the
   user's folder is their call.)
2. `git init -b main`, then write `.gitignore` with `.sdd/` and `.worktrees/`, then make the
   initial commit (`chore: initialise repository`).
3. Create `docs/sdd/<feature>/` and copy `templates/spec.md` with the Profile, Timebox and
   Started lines filled in.

No scaffolding, no dependencies, no stack yet: the stack is decided in Stage 1, and building
starts only after approval.

**In a workspace that already has files** (a team repo, a template, starter material), skip the
steps above that are done, and take stock instead (~5 min, read only):

- **Rules.** The workspace's `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md` and README: hard rules,
  scoring or acceptance criteria, where things must live, which branch counts. Hard rules go
  verbatim under the spec's **Constraints**; a rule that disqualifies the work if broken is a
  must-have criterion, never stretch.
- **Tools.** What is installed (`python3 --version`, `node --version`, `docker --version`, `uv`,
  `gh`, test runners) and what can be installed on demand (scripts such as `tools/*.sh`, `Makefile`
  targets, `.devcontainer/`). Don't install anything yet: record them as `Tooling:` under
  Constraints, each with the command that installs it.
- **CI.** `.github/workflows/`, `.gitlab-ci.yml` and the like: what runs on push. The tests you write
  must pass there, not only locally.
- **Material.** Starter or sample assets: what kind of thing they are (an app, a dataset, logs, an
  API), which one is the build target, and whether there are others of the same kind.

Pick evidence tools from `Tooling:` in Stage 2, by what each criterion needs: a browser driver
(Playwright, Cypress) for UI criteria, a load tool (k6, Locust, `hey`) for throughput and latency
AC-N, a container or sandbox (Docker, gVisor) when the artifact runs code or apps it doesn't
trust, the CI run for "tests pass on push". The task that first needs a tool installs it, with
the documented command, and the README's setup lists it.

## Stage 1 changes: Spec

- **Ground in the problem, not the code.** There is no code to read. Establish: the users and
  their job, the core workflow, the data, the systems it would integrate with, and the
  enterprise constraints (identity, compliance, audit, data residency).
- **Size to the box, don't split.** A Large idea is not split into several cycles. Pick the
  thinnest end-to-end slice that proves the idea: P1 stories are **must-have**, P2+ are
  **stretch**. Everything else goes under Non-Goals.
- **Batch clarifying questions.** One message with at most 5 numbered multiple-choice questions,
  each with a recommended default. "Defaults are fine" is a complete answer. This replaces the
  one-question-per-message rule.
- **Approaches include the stack.** Offer 2–3 approaches, each naming the language, framework,
  storage, and how it runs locally. Prefer what the user knows and what scaffolds fastest.
  The pick is recorded under **Constraints** as `Stack:` and `Architecture:`.
- **Fake the enterprise edges, on purpose.** Name each one in a `## Mocked for the prototype`
  section: auth (a fixed demo user), external systems (stubs with canned responses), data
  (seed fixtures). Each entry says what the production version needs.
- **Something others will run?** Add the `## Reuse` section and AC-U criteria ("Reusable
  artifacts" below), with the held-out target named now, before any code exists.
- **Write a `## Demo Script`.** 3–8 numbered steps a stakeholder would watch, each mapped to
  acceptance criteria. Validation walks this script.
- **Review:** do the spec review yourself as a separate pass in the spec-reviewer's role
  (`prompts/spec-reviewer.md`), instead of dispatching a subagent.
- **Approval** is one message: the summary, the stack, the mocks, the demo script, and the
  must-have / stretch split.

## Stage 2 changes: Tasks & audit

- **Cap the plan at about 12 tasks.** More than that won't fit the box: cut stretch scope.
- **Phase 1 Setup scaffolds the project** from the spec's `Stack:`: generator or skeleton, the
  test runner, one passing smoke test, and a run command. This phase creates the baseline.
- **Mark stretch phases** in the heading: `## Phase 5: US3: Export (stretch)`. Approving the
  plan approves that these may be descoped if time runs out.
- **Audit:** run the plan audit yourself as a separate pass in the auditor's role and write
  `Auditor: self (prototype profile)`. Coverage of must-have criteria is still Critical.
- **Mode:** recommend `inline`.
- **Ship in increments** when the brief has tiers, or the user wants to push a demoable MVP
  before going on. Put `## Release: mvp` after the must-have phases, and another cut-line after
  each later tier (`## Release: points`). Size the MVP to end by about the half-way mark of the
  box, so there is time left for the rest.

## Stage 3 changes: Implementation

- **Run every remaining phase in one invocation**, without stopping between phases, up to the
  next `## Release:` cut-line. There, validate the increment (`validation-<name>.md`, its Demo
  Script steps) and stop at its finishing gate: the user chooses to merge and push it, then says
  to continue, and the next run builds the phases below the cut-line.
- **TDD applies to domain logic, rules, data transformations and integration stubs.** UI glue
  and scaffolding tasks state a check instead (a smoke test, a `curl`, a page that loads), as
  the approved plan says.
- **At each phase checkpoint, check the time** (`assess --format text`). If you're behind, descope.
- **Inline mode has no per-task reviewer.** Keep the fix-loop and 3-fix limits for failures.

### Descoping

Only **stretch** tasks may be descoped without asking:

```
python3 <skill-dir>/scripts/sdd-task.py descope <feature> T009 "time box: 40 min left, US3 is stretch"
```

This marks the task `[-]` and writes a `Descoped:` ledger line. The audit stays valid.
Descoping a must-have task is a scope change: ask the user first, and the script warns if you
didn't stay in a stretch phase.

## Stage 4 changes: Validation

- **Automated gates:** the test suite and the run/build command. Lint and type checks are run
  only if the scaffold configured them.
- **Review:** a self-review pass in the final-reviewer's role, limited to Critical findings:
  secrets in code, data loss, a broken demo path, security holes the mocks don't explain.
- **Acceptance evidence:** walk the Demo Script for real and record each step's evidence. Every
  **must-have** criterion needs PASS; UNVERIFIED still counts as FAIL. Descoped stretch
  criteria are listed as `DESCOPED`, not FAIL.
- **Reuse:** with a `## Reuse` section, run the AC-U checks last, on the final commit: the
  held-out target, the cold start, the cost report, and the CI run on the pushed commit.
- **Production gaps:** fill `## Production gaps` in `validation.md`: every mock, shortcut,
  descoped item and deferred finding, each with what production needs.
- **Finish:** the menu is unchanged. On a fresh repo, "merge" means merging `sdd/<feature>`
  back to `main`.

## Reusable artifacts

When the prototype is something **other people install and run** (a CLI, skill, plugin, MCP
server, API, library, agent), it is judged on a target it was not built against, from its README,
by someone who can't ask you. Add a `## Reuse` section to the spec (`templates/spec.md`) and the
AC-U criteria; `assess` checks they reach the plan and validation.

```
WORKS ON THE BUILD TARGET IS A DEMO. WORKS ON A TARGET IT NEVER SAW, FROM THE README, IS AN ARTIFACT.
```

- **Its own folder.** `Artifact-Dir: artifact/` keeps the build apart from starter material and
  the rest of the workspace. Code outside it is reference: no project map, no baseline for it,
  and the artifact never edits it.
- **A held-out target.** In Stage 1, name a second target of the same kind: another sample in the
  workspace, a public example, or one you make in a different shape (another framework, layout,
  naming). Don't open it while building. When the judge varies the *inputs* rather than the
  target (unseen attack variants, random secrets, ports and file names, new data in the same
  format), the held-out target is a set of variants you write in Stage 1 and keep out of the
  build loop until validation. Nothing in the artifact may key on the build target:
  no file names, ids, strings, fixtures or rules that only fit it. Every rule says what kind of
  input it handles and why.
- **The forms people use it through.** In Stage 1, decide which forms the core is offered in,
  and record them as `Forms:` in the Reuse section: an HTTP API, a CLI or client library, an MCP
  server, an agent skill or plugin (Claude Code, Copilot, Cursor), a GitHub Action. Pick the forms
  its users actually reach for: a service that agents will call needs an MCP server or a skill;
  a tool developers run needs a CLI. Each form other than the core is a thin wrapper over one
  shared client, with no core logic of its own, so a fix lands once and no wrapper can weaken the
  core's guarantees. The wrappers get their own user stories and their own increment
  (`## Release: adapters`) after the core's minimum, unless the brief scores a form as the
  minimum. Each one is checked the way its users meet it:

  | Form | Its check |
  |------|-----------|
  | CLI or client | Installed from the README in a fresh environment; one real command against the core |
  | MCP server | A real MCP client (the SDK's client or an inspector) lists its tools and calls one; errors come back as tool results the agent can read |
  | Skill or plugin | The platform's validator (`claude plugin validate`); installed from the README; an agent given a matching task uses it |
  | HTTP API | The documented endpoints called with `curl` from the README |

  AC-U2's cold start covers every form, not just the core.
- **One command.** After the documented setup, one command runs it end to end with no prompts and
  no human step. Configuration comes from the environment and flags, never edited constants.
- **Model calls** (when it calls an LLM). Endpoint, key and model come from environment
  variables, named in the README; nothing hard-codes, prints, logs or commits a key. Prefer fewer,
  larger calls (batch the inputs, ask for structured output), cache responses by a hash of the
  input, and send only the context a call needs. Every run reports the model, input and output
  tokens (from the API's usage fields), cache hits and wall time, and writes that report next
  to its results.
- **No model calls?** Then `Cost:` is the run's own price: latency (p50, p95), overhead against
  running natively, memory, or whatever the brief measures. AC-U3 checks that instead.
- **Output you can trust.** Each finding or result it emits carries its evidence (the file and
  line, the command and its output, the request and response), so a reader can check it.
- **README.** It states what the artifact does, the approach, setup, the run command, where
  results are written, and the model and token use of a typical run. Keep it current at every
  phase checkpoint.
- **Dangerous tests run somewhere disposable.** Tests that attack or exhaust the machine (fork
  bombs, disk fills, memory blowups, escape attempts, load tests) run only in a throwaway
  environment: a cloud dev box, a VM, CI. Never on the developer's own machine. The spec records
  it as `Test-Env:` under Constraints, the plan marks those tasks `(hostile)`, and the agent runs
  them only after checking where it is (`hostname`, `uname -a`, the `CODESPACES` or `CI`
  variable). If it is not in that environment, it stops and says so instead of running them.
- **The build's own cost.** When the submission asks what building it cost, record the coding
  agent's model and token use (its `/cost` or usage view, or the event's dashboard) at each phase
  checkpoint in `progress.md`, and the total in validation's `Build cost:` line.
- **Ships from.** If only one branch counts (often `main`), say so in `Ships from:`, for example
  `main at each release cut-line`. Approving the plan then approves merging each validated
  increment (or each green phase, if the spec says so) into it; pushing still asks.

**The plan** puts the three AC-U checks in the last must-have phase, with real commands:

| Criterion | Task's Done when |
|-----------|------------------|
| AC-U1 held-out target | The run command on the held-out target completes and meets the same bar as on the build target, with no change to the artifact; `grep -rn` of the artifact for the build target's names finds nothing outside tests. |
| AC-U2 cold start | `git clone` the repo into a fresh temp folder, export only the documented environment variables, run the README's setup and run commands exactly as written: it completes with no prompt, and results land where the README says. |
| AC-U3 cost | The run's report shows model, tokens and time within `Cost:` (with no model calls: the measured latency or overhead); `grep` of the code, logs and output finds no key. |

**Validation** records what those commands printed, and the CI run on the pushed commit
(`gh run list` or the platform's equivalent). An AC-U that fails is a must-have failure:
descope features before letting one of these slip.

## Red flags

| Thought | Reality |
|---------|---------|
| "It's a prototype, skip the spec" | A 20-minute spec is what keeps 3 hours of building aimed at the right thing. |
| "It's a prototype, skip the tests" | Logic without tests is a demo that breaks on stage. Test the logic; check the glue. |
| "We're behind, I'll skip validation" | Descope a stretch phase instead. A validated small prototype beats an unvalidated big one. |
| "Real SSO would be more impressive" | Mock it, list it in Production gaps, and spend the time on the core workflow. |
| "I'll quietly drop this must-have story" | Must-have scope is the user's call. Ask. |
| "A quick special case for the sample makes the demo work" | It fails on the held-out target, and readers of the code see it. Handle the kind of input, not the instance. |
| "It runs on my machine, the README is fine" | Only the cold start from a fresh clone proves that. |
| "The hostile test is quick, I'll run it here" | A fork bomb doesn't care whose laptop it is. Check `Test-Env:` first. |
| "One call per item is simpler" | Batch and cache. Token use is part of what it costs to run. |
