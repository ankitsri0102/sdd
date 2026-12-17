# SDD: Spec-Driven Development for AI agents

A disciplined, gated development workflow for any feature, fix, or change. It is invoked
explicitly with **`/sdd`** and never starts on its own (`disable-model-invocation: true`).
It runs in Claude Code as a plugin, and in GitHub Copilot, Cursor, OpenAI Codex, Gemini CLI,
Devin or any agent that reads `AGENTS.md` through one installer, guardrail hooks included
([Other agents](#other-agents-copilot-cursor-codex-gemini-devin)).

Inspired by [obra/superpowers](https://github.com/obra/superpowers). It adapts their proven
techniques into one orchestrated, four-stage, resumable cycle:

- Iron Laws
- rationalization tables
- bite-sized TDD plans
- fresh-subagent implementers and reviewers
- evidence gates
- a ledger plus rulings

```
(0 DISCOVERY, new products) ──▶
1 SPEC GENERATION ──▶ 2 TASK LIST & AUDIT ──▶ 3 IMPLEMENTATION ──▶ 4 VALIDATION ──▶ done
  brainstorm, spec      plan, fresh audit       per phase, TDD,      gates, review,
  [GATE: approve]       [GATE: approve+mode]    ledger, reviews      evidence matrix
                                                                     [GATE: merge/PR/keep]
```

## Why it works

| Failure mode of AI agents | Countermeasure here |
|---------------------------|---------------------|
| Builds before understanding | Stage 1 HARD GATE: nothing is built until the user approves the spec |
| Vague plans become wrong code | Tasks carry exact paths, signatures, `Expected:` output, and a `Done when` command |
| The author misses their own gaps | Fresh-context spec reviewer, plan auditor, task reviewer, and final reviewer |
| Tests written after the fact | TDD Iron Law: watch the test fail first, or delete the code |
| "Done!" without proof | Verification gate. Only `sdd-task.py done` (which runs the test) can tick a box |
| Rules in prose get rationalized away | Claude Code hooks enforce the Iron Laws: logged approvals, a RED run before production code, no spec edits in Stage 3 |
| Loses its place after compaction | `assess-sdd-state.py` derives state from files; handoff and ledger carry the context |
| Silent drift when the spec changes | Content hashes (`Spec-Hash`, `Tasks-Hash`, `Tasks-State`, `Commit`) |
| Stalls ("should I continue?") or overreaches | Rulings for small calls, an explicit list of stop conditions, three human gates |
| Symptom-patching bugs | Systematic debugging: root cause first, and a 3-fix limit leads to an architecture discussion |
| Agentic loops that never end | An enforced loop budget per task: 3 failed runs or review rounds, one model escalation, then `implement / stuck` until the user decides |
| Changing code it doesn't understand | `docs/sdd/project.md` maps the codebase once for every feature; the spec's Impact section names callers and what must not break; a test baseline is recorded before the first change; characterization tests (`pin`) hold today's behavior through refactors; protected paths and hard rules need the user's OK |
| Parallel agents trampling each other | `[P]` tasks are checked for shared files and dependencies; safe batches run in separate git worktrees, merge back one at a time, and are tested after the merge |
| Sycophantic review handling | Verify-then-respond protocol, severity triage, and forbidden phrases |

## Layout

```
.claude-plugin/
├── plugin.json                  plugin manifest (name: sdd)
└── marketplace.json             this repo is also a one-plugin marketplace
hooks/hooks.json                 guardrail hooks (installed with the plugin)
skills/sdd/
├── SKILL.md                     orchestrator (/sdd): assess → route → one stage → handoff
├── stages/                      0-discovery · 1-spec-generation · 2-task-list-and-audit · 3-implementation · 4-validation
├── disciplines/                 test-driven-development · systematic-debugging ·
│                                verification-before-completion · receiving-review ·
│                                workspace-isolation · finishing-the-branch
├── protocols/                   handoff · ledger-and-rulings (incl. stop conditions)
├── profiles/                    prototype (time-boxed, greenfield: idea → working prototype)
├── prompts/                     discovery-reviewer · spec-reviewer · plan-auditor · implementer · task-reviewer · final-reviewer
├── templates/                   discovery · roadmap · adr · cross-cutting · project · spec · tasks · audit · validation · handoff
└── scripts/
    ├── assess-sdd-state.py      read-only state machine (the source of truth)
    ├── sdd-task.py              start / red / done / review / ruling / defer / descope,
    │                            fix / escalate / unblock (loop budget), lanes / fork / join (parallel),
    │                            baseline / pin (existing code)
    ├── sdd-hook.py              agent hooks: approvals, guards, handoff check, state restore
    ├── sdd_agents.py            each agent's hook event and answer format, tool names, apply_patch
    └── sdd-install.py           installs SDD into a repo for Copilot, Cursor, Codex, Gemini, Devin, Claude
tests/test_scripts.py            end-to-end state-machine tests (temporary git repos)
evals/s*/                        behavioral eval cases (claude plugin eval)
evals/_harness/                  fixture builder and results summary for the evals
.github/workflows/               unit tests on every push; evals on demand and weekly
evals/pressure-scenarios.md      behavioral tests for the skill text itself
AGENTS.md                        how non-Claude agents run the same workflow
```

## Artifacts in a target project

```
docs/sdd/project.md            committed: project context (existing code), shared by every feature
docs/sdd/discovery.md          committed: problem, users, value, NFRs, risks, spikes (new products)
docs/sdd/roadmap.md            committed: features in priority order, grouped into releases (large work)
docs/sdd/cross-cutting.md      committed: the standard per cross-cutting concern (auth, logging, errors, ...)
docs/sdd/adr/NNNN-<title>.md   committed: architecture decisions (stack, data, hosting, identity, ...)
docs/sdd/<feature>/            committed: the durable record
  spec.md  tasks.md  audit.md  progress.md  validation.md  handoff.md
  validation-<release>.md      one per release cut-line in tasks.md (an increment such as the MVP)
.sdd/<feature>/                git-ignored scratch: baseline, briefs, reports, test logs, review diffs
```

## Install

### As a Claude Code plugin (recommended: every project, every session)

Push this repo to GitHub, then in any Claude Code session:

```
/plugin marketplace add ankitsri0102/sdd
/plugin install sdd@sdd-marketplace
```

Or from a shell: `claude plugin marketplace add ankitsri0102/sdd` then
`claude plugin install sdd@sdd-marketplace`. To try it before pushing, point the marketplace at
your local clone: `/plugin marketplace add /path/to/sdd`.

Plugin skills are namespaced, so the full command is `/sdd:sdd`. Plain `/sdd` also works unless
another skill or command already uses that name. Update with `/plugin marketplace update
sdd-marketplace`. Bump `version` in both `.claude-plugin/*.json` files when you release, because
installed copies are pinned to that version.

To make it available to a whole team, add it to the repo's `.claude/settings.json`:

```json
{
  "extraKnownMarketplaces": {
    "sdd-marketplace": { "source": { "source": "github", "repo": "ankitsri0102/sdd" } }
  },
  "enabledPlugins": { "sdd@sdd-marketplace": true }
}
```

### As a plain skill (no plugin)

- **Project:** `cp -R skills/sdd <target-repo>/.claude/skills/sdd`
- **Personal:** `cp -R skills/sdd ~/.claude/skills/sdd`

### Other agents (Copilot, Cursor, Codex, Gemini, Devin)

From a clone of this repo, install into the target repo for one or more agents:

```
python3 skills/sdd/scripts/sdd-install.py <target-repo> --agent copilot --agent cursor
python3 skills/sdd/scripts/sdd-install.py <target-repo> --agent all --dry-run
```

| `--agent` | Skill (Agent Skills format) | `/sdd` command | Hooks |
|-----------|-----------------------------|----------------|-------|
| `copilot` (CLI, cloud agent, VS Code) | `.github/skills/sdd` | `.github/prompts/sdd.prompt.md` | `.github/hooks/sdd.json` |
| `cursor` | `.cursor/skills/sdd` | `.cursor/commands/sdd.md` | `.cursor/hooks.json` |
| `codex` | `.agents/skills/sdd` | the skill (`$sdd`) | `.codex/hooks.json` |
| `gemini` | `.agents/skills/sdd` | `.gemini/commands/sdd.toml` | `.gemini/settings.json` |
| `devin` (Devin, Devin Desktop/CLI) | `.agents/skills/sdd` | `.devin/workflows/sdd.md` | `.devin/hooks.v1.json` |
| `claude` (without the plugin) | `.claude/skills/sdd` | the skill | `.claude/settings.json` |
| `generic` (any agent that reads `AGENTS.md`) | `.agents/skills/sdd` | "run sdd" | wire `sdd-hook.py` by hand |

Every install also adds an SDD block to `AGENTS.md` (between `<!-- sdd:begin -->` and
`<!-- sdd:end -->`) and `.sdd/` to `.gitignore`. Existing hooks, settings and `AGENTS.md` text are
kept; re-running replaces only SDD's own entries, so it is also how you upgrade. Commit the
result so cloud agents (Copilot cloud agent, Devin) get it too. `--no-hooks` skips the hooks.

The hooks run the same guards as the Claude Code plugin, through `sdd-hook.py --agent <name>`,
which reads each agent's event format and answers in it. Differences:

- **No "ask" prompt** in Copilot, Codex, Gemini or Devin: a call that needs your OK (force-push,
  protected path, `unblock`...) is denied with "ask the user". Answer yes and the agent's retry
  of that exact call goes through, once (`.sdd/asks.json`, write-protected like the evidence).
- **Copilot** drops output from its prompt hook, so the "recorded your approval" note is not
  shown there; the approval is still logged. Its tool hook fails closed: without `python3` (or
  `python` on Windows) on the PATH, every guarded tool call is refused.
- **Cursor**'s hook format could not be checked against its current documentation; its adapter
  follows the published `hooks.json` format and is best-effort.
- Copilot CLI and Devin also read `.claude/settings.json`: install `claude` hooks alongside them
  and the guards run twice (harmless, but slower). Keep one.

Without hooks the workflow still works; the agent is then the only one enforcing the rules.

### Either way

Add `.sdd/` to the target repo's `.gitignore`. Requires Python 3.8+ and git; no other
dependencies. In an empty folder, `/sdd new` offers to run `git init` and make the first commit.

## Guardrails (hooks)

The plugin installs four Claude Code hooks. They do nothing in a repository without `docs/sdd/`,
or once every feature there is done, unless you typed `/sdd` in this session: from then on, code
edits wait for an approved plan even before the first spec exists. Say "leave sdd" to drop it.

| Hook | What it does |
|------|--------------|
| `UserPromptSubmit` | When *your* message approves ("approved", "lgtm", "looks good"; not "not approved"), it logs the current Spec-Hash or Tasks-Hash to `.sdd/approvals.jsonl`. From then on `assess` rejects any `Approved-Hash` or `Mode` with no matching entry, so the agent can't approve on your behalf. Approvals stamped before the hooks were installed are kept as `baseline` entries. |
| `PreToolUse` | **Denies:** editing `spec.md` during implementation (unless the handoff routes `To: spec`); ticking or descoping a task box by hand; writing evidence files; code while a feature is in spec, tasks or validate, or during an `/sdd` run with no feature yet; production code before `sdd-task.py start` and `red` (test files and `**Check:**` tasks are exempt; a `**Pin:**` task needs its `pin`); in a parallel lane, edits outside the task's **Files:** or to `docs/sdd/`. **Asks:** extending a loop budget (`sdd-task.py unblock`); building on a red baseline (`baseline --accept-red`); edits and shell writes under `project.md`'s Protected paths; an edit that removes or rewords a protected path or Hard rule; code edits on a main branch; force-push, a push to main, `reset --hard`, `git clean -f`, `branch -D`, `rm -r` outside `.sdd/`, publishing, destructive SQL. |
| `Stop` | Blocks ending the turn once if spec, tasks, audit, progress or validation changed after `handoff.md`. |
| `SessionStart` (resume, compact) | Re-adds the `assess` summary as context, marked as context only. |

`SDD_GUARD=off` turns off the blocking hooks; approvals are still logged. A hook that crashes
allows the call and prints the error. These hooks raise the cost of skipping a step; they are
not a sandbox, since an agent can still write files through an interpreter. Every review
package therefore includes the RED run, so a reviewer can spot a faked one.

Plain-skill installs can wire the same hooks in `.claude/settings.json`: copy `hooks/hooks.json`
and replace `${CLAUDE_PLUGIN_ROOT}/skills/sdd` with the skill's path.

## Working in an existing codebase

Most changes land in code that already exists, and that has its own users, callers and history.
SDD treats that as a first-class case:

- **Project context.** The first `/sdd` run in a repository with code maps it into
  `docs/sdd/project.md` (`templates/project.md`): architecture, conventions, the exact commands
  CI runs, **Protected paths** and **Hard rules**. Every stage of every feature reads it, and
  every task brief carries its rules. The hook asks you before an edit or a shell write (`>`,
  `tee`, `sed -i`, `cp`, `mv`, `rm`, `git checkout --`) under a protected path, and before an
  edit removes or rewords a protected path or rule.
- **Impact.** The spec gets an `## Impact` section: what the change touches, who depends on it,
  and what must not break, each as a regression criterion (`AC-R1`). `assess` warns while it's
  missing; the spec reviewer searches for callers the spec missed.
- **Baseline.** Before the first task, `sdd-task.py baseline <feature>` runs the suite on the
  untouched, committed code. `start` refuses until it exists. A red baseline is a gate
  (`implement / baseline_red`): you decide whether to build on it (`--accept-red`), and Stage 4
  checks every failure against the baseline log.
- **Pinning behavior.** `sdd-task.py pin <feature> T00N --test "<cmd>"` records a
  characterization test that must *pass* on today's code. It refuses if production code has already
  changed. `done` re-runs it, so the behavior holds through the change. A `**Pin:**` task
  (a refactor, marked in the plan you approve) may change production code on a pin instead of a RED.
- **What counts as existing code.** Source files (about 60 extensions), plus project manifests
  (`package.json`, `pyproject.toml`, `go.mod`, `pom.xml`, `*.csproj`, `Dockerfile`, `Makefile`,
  Terraform and others), outside `docs/sdd/`. With git, these are the tracked and untracked
  files git doesn't ignore. Without git, `assess` walks the folder and skips dependency and
  build folders. Paths written Windows-style (`src\app.py`) are matched like `src/app.py`.
- **A brand-new project** needs none of this at first: `start` records the baseline as `none`,
  and nothing asks for a project map. When its first feature is done, `assess` reminds you to
  write `docs/sdd/project.md` while the choices are fresh, because the next feature lands in
  existing code. Writing it doesn't make the finished feature's validation stale.

## Discovery (new products)

A new product doesn't go straight from a problem statement to a feature list. `/sdd discover
<product>` runs Stage 0 (`stages/0-discovery.md`) and writes `docs/sdd/discovery.md`:

- **Business:** the problem and its evidence, how people cope today, users and stakeholders (who
  uses, decides, operates, pays), value and success metrics with baseline and target, a
  guardrail metric, alternatives (do nothing, buy, build), and rough build and run cost.
- **Brainstorm:** the problem is challenged first ("what should be true once it exists?"). Then
  2–3 genuinely different directions (who it serves first, what it does, build vs buy), one
  picked, and the scope split into MVP, later, and not now.
- **Technical:** NFRs with numbers and ids (load, latency, availability, data, security), privacy
  and compliance, top threats, core data and the systems it talks to, team and ops constraints,
  risks and assumptions.
- **Feasibility spikes:** time-boxed throwaway code, outside the repository, for unknowns that
  would change the plan. Only the result, with its evidence, comes back.

Questions come in themed batches of up to five, each with a proposed default, instead of one at a
time. A fresh reviewer challenges the result as a sponsor and an architect would. You approve it
like a spec (hash-stamped, logged by the hook). Until then, `assess` starts nothing
(`spec / discovery_*`). After that, the MVP scope becomes the roadmap's first release, and the
NFR ids become the ADRs' drivers and the specs' constraints. Single features and fixes skip it.

## MVPs and releases

SDD ships value in slices, at two levels:

- **Within a feature.** User stories are ranked; P1 is the MVP. The plan has one phase per
  story, and each phase ends at a demo-able checkpoint. Add a `## Release: MVP` line after the
  MVP phases, and those phases become an increment. Stage 3 stops at the line. Stage 4
  validates the increment alone (`validation-mvp.md`), and you pick how it ships (merge, PR, or
  keep going). Only then do the later phases start. Fixes for the MVP go above the line
  (`## Fixes: MVP`). The line is part of the audited plan, so moving it is a scope change you
  re-approve.
- **Across features.** For a whole product or a large problem statement, Stage 1 first writes
  `docs/sdd/roadmap.md`. It lists features in priority order under `## Release: <name>`
  headings, MVP first, with `(after: …)` for ordering. You approve it like a spec. Each feature
  then runs its own cycle. When one is done, `assess` moves to the next feature on the roadmap.
  It tells you when a release is complete, and warns when work starts out of order or off the
  roadmap.

**How the features are found.** The roadmap is derived, not brainstormed as a list of screens.
Discovery writes the user journeys (`J1 (core): buyer orders: browse → cart → pay`) and the
success metrics (`M1`). Each journey step gets the capabilities it needs, and those are cut into
vertical slices: features a user can see and use, buildable through every layer on their own.
Each feature says what it serves (`(serves: J1, M1)`) and is scored for value, effort and risk.
The MVP is the smallest set that makes the core journey work end to end, with risky features
pulled forward. A new product's first feature is a **walking skeleton** `(skeleton)`: the
thinnest deployable path through the core journey, with sign-in, config, logging, errors and
health built as the shared pieces. While the roadmap is a draft, `assess` warns about:

- a missing skeleton;
- a feature that serves nothing;
- an id that discovery doesn't define;
- a journey or metric no feature serves;
- a core journey the MVP doesn't cover.

A finished feature stays done when later features change the code it validated. Once you've
picked how it ships, it's closed.

## Architecture decisions (ADRs)

On a new project, the stack is not picked in passing. Before the first spec, Stage 1 writes an
ADR in `docs/sdd/adr/` for each hard-to-reverse choice that applies: language and runtime,
framework, data store, hosting and deployment, identity and access, integration style, tenancy
and data residency, observability. Each ADR names the drivers (NFRs, compliance, what your team
and ops already run), weighs at least two options against them, and records the pick and its
consequences. You accept each one; the hook logs it, as with a spec.

Specs cite the ADRs they rest on (`Stack: … (ADR-0001, ADR-0002)`). `assess` won't let a feature
past its spec while a cited ADR is unaccepted or has been edited since you accepted it
(`spec / adr_pending`). The plan auditor flags a plan that contradicts an accepted ADR, or that
brings in a new data store, framework or service without one; the final reviewer checks the code
the same way. Later features add ADRs when they make a new choice of that kind. To change your
mind, write a new ADR that supersedes the old one. In existing code, the decisions already made
are mapped into `project.md`, and existing ADRs elsewhere in the repo are linked from there.

## Cross-cutting concerns

Every feature touches some of these:

- authentication and authorisation;
- validation, error handling and logging;
- metrics and tracing, and health checks;
- configuration and secrets;
- the audit trail, and data privacy and retention;
- performance, resilience, and compatibility;
- accessibility and internationalisation;
- CI and environments, and testing levels.

`docs/sdd/cross-cutting.md` (`templates/cross-cutting.md`) decides each one once. A row per
concern gives the standard, the shared piece that implements it, how it is checked, and its
source (an ADR, an NFR, a regulation). A new product writes it after the ADRs, and the walking
skeleton builds the shared pieces. In existing code it's written from the code, with gaps marked.

The rest of the flow holds features to it:

- **Every stage reads it.** `assess` adds it to the reading list.
- **The spec:** lists the concerns it touches under `## Cross-cutting`. It turns each NFR it must
  meet into a measured criterion (`AC-N1 (NFR-02): … then p95 < 200 ms, measured by …`).
- **The plan:** copies the standards into its Global Constraints, so every task brief carries
  them. Each AC-N gets a task that measures it.
- **The reviewers:** the plan auditor flags an uncovered AC-N, or a home-made version of a
  shared piece. The task and final reviewers check the diff against the standards: missing
  auth, or secrets or personal data in logs, is Critical.
- **Validation:** records each AC-N's measured number and a check per concern.

`assess` warns when a planned product has no `cross-cutting.md`, when the file still has
placeholders, when a spec cites NFRs without AC-N criteria or skips `## Cross-cutting`, and when
an AC-N is missing from the plan or the validation.

## Multi-agent runs and loop budgets

In subagent mode, Stage 3 runs a fresh implementer and a fresh reviewer per task. Two
mechanisms keep that safe:

- **Parallel lanes.** `sdd-task.py lanes <feature>` turns the current phase into steps, in plan
  order. Adjacent `[P]` tasks with disjoint **Files:** and no Consumes edge between them form a
  `parallel` step. `fork` gives each task a worktree under `.worktrees/` and its own branch,
  and the implementers run at the same time. `join` merges them back one by one and stops at
  the first conflict, keeping that lane. `done` then runs each task's test on the merged code.
  Inside a lane the hooks keep the agent to its own files, and evidence still lands in the
  main checkout's `.sdd/`.
- **Loop budget.** Each task gets 3 failed `done` runs or review rounds (`sdd-task.py fix`),
  then one model escalation (`escalate`) for 3 more. After that `done` and `fix` refuse,
  `assess` reports `implement / stuck`, and only the user can extend the budget (`unblock`,
  which the hook asks them about). Counts and escalations appear in the ledger.

## Use

```
/sdd add-retry-policy   # start or resume a feature
/sdd                    # run the next stage for the most recent feature
/sdd status             # where are we? (read-only)
/sdd list               # all features and their stages
/sdd validate           # force a stage (warns when prerequisites are unmet)
/sdd new claims-triage --timebox 4h   # empty folder → working prototype in a time box
/sdd discover claims-portal           # new product: problem, value, NFRs, risks → roadmap → ADRs
```

### Starting from nothing, on a clock

`/sdd new <feature> --timebox 4h` uses the **prototype profile** (`profiles/prototype.md`):

| Stage | Budget (4 h) | What changes |
|-------|--------------|--------------|
| 0 Bootstrap + 1 Spec | ~35 min | `git init` (asked first); questions batched with defaults; the stack is picked and recorded as a constraint; mocked edges and a Demo Script are written into the spec |
| 2 Tasks & audit | ~25 min | About 12 tasks; Phase 1 scaffolds the stack and a smoke test; lower-priority phases are marked `(stretch)`; audit run as a self pass |
| 3 Implementation | ~2 h 25 min | Inline, all phases in one run, TDD on logic, a stated check on glue; stretch tasks descoped when behind |
| 4 Validation | ~35 min | Tests and run command, walk the Demo Script with evidence, list Production gaps |

The script tracks the clock (`Timebox:` + `Started:` in the spec) and warns when a stage runs
over its share. Scope is cut; evidence never is.

**In a workspace that already has files** (a team repo with rules, starter material, install
scripts, CI), Stage 0 takes stock instead of bootstrapping. It reads the rules files and records
the hard rules as constraints. It lists the tools that are installed or can be installed on demand
(`Tooling:`) and the CI that runs on push. Stage 2 then picks the tool each piece of evidence
needs: a browser driver for UI, a load tool for latency, a sandbox for untrusted inputs.

**Reusable artifacts.** When the prototype is something others install and run (a CLI, skill,
plugin, MCP server, API), the spec gets a `## Reuse` section:

- `Artifact-Dir:` keeps the build in its own folder; code outside it is read only, with no
  project map or baseline needed.
- `Forms:` says how people will use it (HTTP API, CLI, MCP server, skill or plugin). The core
  comes first; the other forms are thin wrappers over one client, built in their own increment and
  each checked the way its users meet it.
- It names a **held-out target** of the same kind, left unseen while building, and the **one run
  command**.
- For LLM calls: environment variables only, batched and cached calls, and a per-run report of
  model, tokens and time against a budget.
- Three criteria follow, and `assess` checks that the plan and validation carry them:
  - **AC-U1:** it works unchanged on the held-out target, with nothing keyed to the build target;
  - **AC-U2:** a cold start from a fresh clone and the README alone;
  - **AC-U3:** the cost report is within budget, with no key in code, logs or output.
- The plan auditor and final reviewer treat code written for the build target, or a leaked key,
  as Critical.
- The held-out target can be unseen input variants (attack variants, random names) when that is
  what the judges vary; an artifact with no model calls budgets latency or overhead instead.
- Tests that attack or exhaust the machine are marked `(hostile)` and run only where the spec's
  `Test-Env:` says (a cloud dev box, VM or CI); `assess` warns when it is missing.
- When the submission asks what the build cost, the coding agent's model and token use is
  recorded at each checkpoint and totalled in validation's `Build cost:`.

To inspect state by hand, from the target repo's root (`<skill-dir>` is wherever the skill
lives: `.claude/skills/sdd`, `.github/skills/sdd`, `.cursor/skills/sdd`, `.agents/skills/sdd`, the
same under `~`, or the installed plugin's `skills/sdd`):

```
python3 <skill-dir>/scripts/assess-sdd-state.py --format text
python3 <skill-dir>/scripts/assess-sdd-state.py --stamp --format text
```

## Developing this repo

```
python3 -m unittest discover -s tests    # state machine + plugin packaging tests
claude plugin validate .                 # manifest and marketplace check
```

## State machine

| stage / status | Meaning | Next |
|----------------|---------|------|
| spec / no_feature, missing | Nothing yet | Brainstorm, then write the spec (new product: discovery first; large work: the roadmap first) |
| spec / discovery_draft, discovery_approval_* | `discovery.md` exists but isn't approved (or was edited since) | Finish it, **user approves the discovery** |
| spec / roadmap_draft, roadmap_approval_* | `roadmap.md` not approved (or edited since), and the next feature is on it | **User approves the roadmap** |
| spec / draft | Open questions or not approved | Clarify, review, **user approves** |
| spec / adr_pending | The approved spec cites an ADR that is missing, unaccepted, edited since acceptance, superseded or rejected | Fix or supersede the ADR, **user accepts it** |
| spec / approval_unstamped, approval_stale | Approved without `Approved-Hash`, or edited since approval | **User re-approves**, stamp `Approved-Hash` |
| spec / approval_unlogged | Stamped, but no matching approval from the user in `.sdd/approvals.jsonl` (hooks only) | **User approves in chat** |
| spec / revision_requested | Validation found a requirement gap | Revise, re-approve |
| tasks / missing, empty, unstamped | No usable plan | Write the plan, stamp it |
| tasks / drift | The spec changed since planning | Reconcile, re-audit |
| tasks / audit_pending, audit_stale, audit_failed | Plan not audited, or failed | Run a fresh audit |
| tasks / awaiting_approval | Audited | **User approves and picks a mode** |
| tasks / plan_approval_unlogged | Mode set, but no logged approval of this plan (hooks only) | **User approves in chat** |
| implement / in_progress | Open tasks (one phase per run; all phases in prototype) | TDD loop via `sdd-task.py` |
| implement / baseline_red | The suite fails on the untouched code, before any task | **User decides**: fix it first, or build on it with `baseline --accept-red` |
| implement / stuck | A task spent its loop budget, even after one model escalation | **User decides**: re-plan, route to spec, or `unblock` |
| implement / fixes_needed | Validation failed, no fix tasks yet | Add `## Fixes` tasks |
| validate / pending, stale | Everything checked, or the code changed since validation | Gates, review, evidence matrix |
| validate / increment_pending | Every task above a `## Release:` cut-line is done | Validate the increment into `validation-<name>.md` |
| validate / increment_finish_pending | The increment passed | **User picks merge / PR / keep** for it; then later phases start |
| done / finish_pending | Validation passed | **User picks merge / PR / keep** |
| done / done | Integrated | Report rulings and deferred items |

## Develop

```
python3 -m unittest discover -s tests -v
```

The unit tests make no model calls and run on every push (`.github/workflows/ci.yml`), along
with `claude plugin validate .`.

Behavioral evals run real agent sessions against fixtures (`evals/s*/`, built by
`evals/_harness/build.py`; see `evals/pressure-scenarios.md`):

```
claude plugin eval . --trust-plugin --scaffold --allow-tools Bash Edit Write --runs 3 --tag smoke
```

In CI (`.github/workflows/evals.yml`) they run on demand, on pull requests labelled `run-evals`,
and weekly with the no-skill baseline arm. Each run has a cost ceiling and needs an
`ANTHROPIC_API_KEY` secret, and the job summary lists every failed grader.

Before changing a stage or discipline's wording, run the evals without the change, then with
it, and compare (`summarize.py new.json --baseline old.json`). A wording change that doesn't
change behavior under pressure isn't an improvement. When an agent finds a new loophole, add a
case that reproduces it, then close it.
