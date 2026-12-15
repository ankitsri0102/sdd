# SDD: Spec-Driven Development for AI agents

A disciplined, gated development workflow for any feature, fix, or change. It is invoked
explicitly with **`/sdd`** and never starts on its own (`disable-model-invocation: true`).

Inspired by [obra/superpowers](https://github.com/obra/superpowers). It adapts their proven
techniques into one orchestrated, four-stage, resumable cycle:

- Iron Laws
- rationalization tables
- bite-sized TDD plans
- fresh-subagent implementers and reviewers
- evidence gates
- a ledger plus rulings

```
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
| Loses its place after compaction | `assess-sdd-state.py` derives state from files; handoff and ledger carry the context |
| Silent drift when the spec changes | Content hashes (`Spec-Hash`, `Tasks-Hash`, `Tasks-State`, `Commit`) |
| Stalls ("should I continue?") or overreaches | Rulings for small calls, an explicit list of stop conditions, three human gates |
| Symptom-patching bugs | Systematic debugging: root cause first, and a 3-fix limit leads to an architecture discussion |
| Sycophantic review handling | Verify-then-respond protocol, severity triage, and forbidden phrases |

## Layout

```
.claude-plugin/
├── plugin.json                  plugin manifest (name: sdd)
└── marketplace.json             this repo is also a one-plugin marketplace
skills/sdd/
├── SKILL.md                     orchestrator (/sdd): assess → route → one stage → handoff
├── stages/                      1-spec-generation · 2-task-list-and-audit · 3-implementation · 4-validation
├── disciplines/                 test-driven-development · systematic-debugging ·
│                                verification-before-completion · receiving-review ·
│                                workspace-isolation · finishing-the-branch
├── protocols/                   handoff · ledger-and-rulings (incl. stop conditions)
├── profiles/                    prototype (time-boxed, greenfield: idea → working prototype)
├── prompts/                     spec-reviewer · plan-auditor · implementer · task-reviewer · final-reviewer
├── templates/                   spec · tasks · audit · validation · handoff
└── scripts/
    ├── assess-sdd-state.py      read-only state machine (the source of truth)
    └── sdd-task.py              start / done / review / ruling / defer / descope
tests/test_scripts.py            end-to-end state-machine tests (temporary git repos)
evals/pressure-scenarios.md      behavioral tests for the skill text itself
AGENTS.md                        how non-Claude agents run the same workflow
```

## Artifacts in a target project

```
docs/sdd/<feature>/            committed: the durable record
  spec.md  tasks.md  audit.md  progress.md  validation.md  handoff.md
.sdd/<feature>/                git-ignored scratch: briefs, reports, test logs, review diffs
```

## Install

### As a Claude Code plugin (recommended: every project, every session)

Push this repo to GitHub, then in any Claude Code session:

```
/plugin marketplace add YOUR-GITHUB-USER/sdd
/plugin install sdd@sdd-marketplace
```

Or from a shell: `claude plugin marketplace add YOUR-GITHUB-USER/sdd` then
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
    "sdd-marketplace": { "source": { "source": "github", "repo": "YOUR-GITHUB-USER/sdd" } }
  },
  "enabledPlugins": { "sdd@sdd-marketplace": true }
}
```

### As a plain skill (no plugin)

- **Project:** `cp -R skills/sdd <target-repo>/.claude/skills/sdd`
- **Personal:** `cp -R skills/sdd ~/.claude/skills/sdd`

### Either way

Add `.sdd/` to the target repo's `.gitignore`. Requires Python 3.8+ and git; no other
dependencies. In an empty folder, `/sdd new` offers to run `git init` and make the first commit.

## Use

```
/sdd add-retry-policy   # start or resume a feature
/sdd                    # run the next stage for the most recent feature
/sdd status             # where are we? (read-only)
/sdd list               # all features and their stages
/sdd validate           # force a stage (warns when prerequisites are unmet)
/sdd new claims-triage --timebox 4h   # empty folder → working prototype in a time box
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

To inspect state by hand, from the target repo's root (`<skill-dir>` is wherever the skill
lives: `.claude/skills/sdd`, `~/.claude/skills/sdd`, or the installed plugin's `skills/sdd`):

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
| spec / no_feature, missing | Nothing yet | Brainstorm, then write the spec |
| spec / draft | Open questions or not approved | Clarify, review, **user approves** |
| spec / approval_unstamped, approval_stale | Approved without `Approved-Hash`, or edited since approval | **User re-approves**, stamp `Approved-Hash` |
| spec / revision_requested | Validation found a requirement gap | Revise, re-approve |
| tasks / missing, empty, unstamped | No usable plan | Write the plan, stamp it |
| tasks / drift | The spec changed since planning | Reconcile, re-audit |
| tasks / audit_pending, audit_stale, audit_failed | Plan not audited, or failed | Run a fresh audit |
| tasks / awaiting_approval | Audited | **User approves and picks a mode** |
| implement / in_progress | Open tasks (one phase per run; all phases in prototype) | TDD loop via `sdd-task.py` |
| implement / fixes_needed | Validation failed, no fix tasks yet | Add `## Fixes` tasks |
| validate / pending, stale | Everything checked, or the code changed since validation | Gates, review, evidence matrix |
| done / finish_pending | Validation passed | **User picks merge / PR / keep** |
| done / done | Integrated | Report rulings and deferred items |

## Develop

```
python3 -m unittest discover -s tests -v
```

Before changing a stage or discipline's wording, run the relevant scenario in
`evals/pressure-scenarios.md` without the change (baseline), then with it. A wording change that
doesn't change behavior under pressure isn't an improvement.
