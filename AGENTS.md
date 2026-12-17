# SDD for any AI agent

This workflow is plain Markdown plus stdlib Python scripts, so any coding agent (Copilot, Codex,
Cursor, Gemini CLI, Devin, Aider, or a custom agent) can follow it. To install it into another
repository for those agents, skill, `/sdd` command and hooks included, run
`python3 skills/sdd/scripts/sdd-install.py <repo> --agent <copilot|cursor|codex|gemini|devin|all>`. Claude Code loads it as the
`/sdd` skill. Other agents should treat the phrase **"run sdd"** (or `/sdd`) the same way.

## Entry point

When the user asks to "run sdd" or types `/sdd …`:

1. Read `skills/sdd/SKILL.md` (or wherever the skill was copied, such as `.claude/skills/sdd/`)
   and follow it exactly. It is the orchestrator. Below, `skills/sdd` means that directory.
2. Always start by running:
   `python3 skills/sdd/scripts/assess-sdd-state.py --format text`
3. Read only the files the script lists under `read`, plus `docs/sdd/<feature>/handoff.md`.
4. Run one stage, write the handoff, and stop at gates.

**Never start this workflow unless the user asks for it.**

## Tool mapping

| The skill says | If your agent has no such tool |
|----------------|--------------------------------|
| "Create a todo per checklist item" | Keep a checklist in your scratchpad or plan, and tick items as you go. |
| "Dispatch a fresh subagent with `prompts/X.md`" | Do a separate pass. Re-read only the inputs the prompt lists and adopt its role strictly. Record `self (no subagent tool)` in the artifact. |
| "Most capable model / cheaper model" | Ignore it if your agent can't select models. |
| "Native worktree tool" | Use `git worktree add` or `git switch -c`. |
| "Dispatch the lane implementers in one message" (parallel lanes) | No parallel agents: skip `fork` and run each step from `sdd-task.py lanes` one at a time. |

## Non-negotiables (same for every agent)

- Assess state with the script. Never infer the stage from memory.
- Only the user approves specs and plans, and chooses how to integrate. An approval is stamped
  as `Approved-Hash`; editing an approved spec needs fresh approval.
- Time-boxed prototypes use `profiles/prototype.md`: cut scope (stretch phases), never evidence.
- An artifact others will run gets a `## Reuse` section in its spec: it must pass AC-U checks on a
  held-out target it was never built against (no special cases for the build target), from a
  fresh clone and its README with one command, and report model and tokens with no key exposed.
- No production code without a failing test first.
- No claims of done, passing, or fixed without fresh command output.
- Only `sdd-task.py done` checks a task box.
- Record each failing test with `sdd-task.py red` before writing production code.
- In existing code: map the project into `docs/sdd/project.md` once; record the test baseline
  with `sdd-task.py baseline` before the first task; pin current behavior with `sdd-task.py pin`
  before changing it. Protected paths and Hard rules are the user's.
- A new product starts with a discovery, `docs/sdd/discovery.md` (`stages/0-discovery.md`): problem
  and evidence, users, value and metrics, alternatives, NFRs with numbers, security, risks, spikes
  (outside the repository), rough cost. Only the user approves it; no roadmap, ADR or spec before.
- Large work starts with `docs/sdd/roadmap.md` (features by priority, MVP release first); only the
  user approves it. A `## Release:` cut-line in `tasks.md` means the increment above it is
  validated and shipped before any phase below it starts.
- Roadmap features are vertical slices derived from the user journeys, each marked
  `(serves: J…/M…)`. The MVP makes the core journey work end to end, and a new product's first
  feature is a walking skeleton.
- Cross-cutting concerns follow `docs/sdd/cross-cutting.md`. Every NFR a feature must meet is a
  measured `AC-N` criterion with a task that measures it and evidence in validation.
- Hard-to-reverse choices (stack, data store, hosting, identity, integration style) are ADRs in
  `docs/sdd/adr/`, written before a new project's first spec; only the user accepts them, and
  an accepted ADR is superseded, never edited.
- Respect the loop budget: `done` and `fix` refuse after 3 failures (one escalation allowed);
  then stop and ask the user.

## Guardrail hooks

Claude Code enforces the rules above with `hooks/hooks.json` → `skills/sdd/scripts/sdd-hook.py`.
`sdd-install.py` wires the same script into Copilot, Cursor, Codex, Gemini CLI and Devin, called as
`sdd-hook.py --agent <name> prompt|pretool|stop|session` with the agent's event JSON on stdin
(`scripts/sdd_agents.py` maps the formats). For another agent, pass the Claude Code shape
(`prompt`, `tool_name`, `tool_input`, `cwd`) and read the Claude Code answer. When a hook denies
a call saying the user must OK it, ask the user; after they say yes, retry the same call once.
If your agent has no hooks, the rules still hold; you are the one enforcing them.
- Never edit `spec.md` during implementation. Route back through the handoff instead.
