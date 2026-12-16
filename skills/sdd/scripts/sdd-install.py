#!/usr/bin/env python3
"""sdd-install — set up SDD in a repository for one or more coding agents.

Python 3.8+ stdlib only. Claude Code users can install the plugin instead; this is for every agent,
Claude Code included:

  python3 <sdd>/skills/sdd/scripts/sdd-install.py <repo> --agent copilot [--agent cursor ...]
  python3 <sdd>/skills/sdd/scripts/sdd-install.py <repo> --agent all [--no-hooks] [--dry-run]

For each agent it writes, into <repo>:
  - the skill (SKILL.md, stages, scripts...) where that agent discovers Agent Skills;
  - a /sdd command where the agent has repository commands (Copilot prompt file, Cursor command,
    Gemini command, Devin workflow);
  - the guardrail hooks in the agent's hook config, calling scripts/sdd-hook.py --agent <name>;
    existing hooks and settings are kept, and re-running replaces only SDD's own entries;
  - an "SDD" block in AGENTS.md (between <!-- sdd:begin --> and <!-- sdd:end -->), read by Copilot,
    Codex, Cursor, Devin and, through .gemini/settings.json, Gemini CLI.
Agents not listed here ("generic") get the skill in .agents/skills/sdd and the AGENTS.md block;
any agent that reads AGENTS.md can then follow the workflow, and wire sdd-hook.py by hand.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]           # skills/sdd
BEGIN, END = "<!-- sdd:begin -->", "<!-- sdd:end -->"
REPO_TOP = '"$(git rev-parse --show-toplevel 2>/dev/null || pwd)"'

# skill: where the agent discovers Agent Skills. command: a /sdd entry point. hooks: config file.
AGENTS = {
    "claude": {"skill": ".claude/skills/sdd", "hooks": ".claude/settings.json"},
    "copilot": {"skill": ".github/skills/sdd", "command": ".github/prompts/sdd.prompt.md",
                "hooks": ".github/hooks/sdd.json"},
    "cursor": {"skill": ".cursor/skills/sdd", "command": ".cursor/commands/sdd.md", "hooks": ".cursor/hooks.json"},
    "codex": {"skill": ".agents/skills/sdd", "hooks": ".codex/hooks.json"},
    "gemini": {"skill": ".agents/skills/sdd", "command": ".gemini/commands/sdd.toml",
               "hooks": ".gemini/settings.json"},
    "devin": {"skill": ".agents/skills/sdd", "command": ".devin/workflows/sdd.md", "hooks": ".devin/hooks.v1.json"},
    "generic": {"skill": ".agents/skills/sdd"},
}
ALL = [a for a in AGENTS if a != "generic"]

# Claude-style event groups: {event: [{"matcher": ..., "hooks": [{"type": "command", "command": ...}]}]}
CLAUDE_EVENTS = [("UserPromptSubmit", None, "prompt"), ("PreToolUse", "Edit|Write|MultiEdit|NotebookEdit|Bash", "pretool"),
                 ("Stop", None, "stop"), ("SessionStart", "resume|compact", "session")]
CODEX_EVENTS = [("UserPromptSubmit", None, "prompt"), ("PreToolUse", None, "pretool"), ("Stop", None, "stop"),
                ("SessionStart", "resume", "session")]
DEVIN_EVENTS = [("UserPromptSubmit", None, "prompt"), ("PreToolUse", "exec|write|edit|apply_patch", "pretool"),
                ("Stop", None, "stop"), ("SessionStart", "resume", "session")]
GEMINI_EVENTS = [("BeforeAgent", None, "prompt"), ("BeforeTool", "write_file|replace|run_shell_command", "pretool"),
                 ("AfterAgent", None, "stop"), ("SessionStart", "resume", "session")]
COPILOT_EVENTS = [("userPromptSubmitted", "prompt"), ("preToolUse", "pretool"), ("agentStop", "stop"),
                  ("sessionStart", "session")]
CURSOR_EVENTS = [("beforeSubmitPrompt", "prompt"), ("preToolUse", "pretool"), ("stop", "stop"),
                 ("sessionStart", "session")]


def hook_cmd(agent, skill, event, top=REPO_TOP, py="python3"):
    if agent == "claude":
        top = '"$CLAUDE_PROJECT_DIR"'
    elif agent == "gemini":
        top = '"$GEMINI_PROJECT_DIR"'
    return '%s %s/%s/scripts/sdd-hook.py --agent %s %s' % (py, top, skill, agent, event)


def is_ours(entry):
    return "sdd-hook.py" in json.dumps(entry)


def merge_groups(hooks, events, agent, skill, timeout_key="timeout", timeout=20):
    """Claude-style groups, with SDD's own replaced and everything else kept."""
    for event, matcher, ev in events:
        groups = [g for g in hooks.get(event) or [] if not is_ours(g)]
        group = {"hooks": [{"type": "command", "command": hook_cmd(agent, skill, ev), timeout_key: timeout}]}
        if matcher:
            group = dict({"matcher": matcher}, **group)
        hooks[event] = groups + [group]
    return hooks


def hooks_config(agent, skill, existing):
    """The agent's hook config file content, from what is there now."""
    cfg = dict(existing or {})
    if agent in ("claude", "codex"):
        cfg["hooks"] = merge_groups(cfg.get("hooks") or {}, CLAUDE_EVENTS if agent == "claude" else CODEX_EVENTS,
                                    agent, skill)
    elif agent == "devin":  # .devin/hooks.v1.json: the whole file is the hooks object
        cfg = merge_groups(cfg, DEVIN_EVENTS, agent, skill)
    elif agent == "gemini":
        cfg["hooks"] = merge_groups(cfg.get("hooks") or {}, GEMINI_EVENTS, agent, skill, timeout=20000)  # ms
        ctx = cfg.setdefault("context", {})
        names = ctx.get("fileName") or ["GEMINI.md"]
        names = [names] if isinstance(names, str) else list(names)
        ctx["fileName"] = names + ["AGENTS.md"] if "AGENTS.md" not in names else names
    elif agent == "copilot":  # SDD's own file in .github/hooks/
        cfg = {"version": 1, "hooks": {e: [{"type": "command", "bash": hook_cmd(agent, skill, ev),
                                            "powershell": hook_cmd(agent, skill, ev,
                                                                   '"$(git rev-parse --show-toplevel)"', "python"),
                                            "timeoutSec": 20}] for e, ev in COPILOT_EVENTS}}
    elif agent == "cursor":
        cfg.setdefault("version", 1)
        hooks = cfg.setdefault("hooks", {})
        for e, ev in CURSOR_EVENTS:
            hooks[e] = [h for h in hooks.get(e) or [] if not is_ours(h)] + [{"command": hook_cmd(agent, skill, ev)}]
    return cfg


def command_text(agent, skill):
    body = ("Run the SDD (spec-driven development) workflow. Read `%s/SKILL.md` and follow it exactly: "
            "`<skill-dir>` in it means `%s`. Start with "
            "`python3 %s/scripts/assess-sdd-state.py --format text`." % (skill, skill, skill))
    if agent == "copilot":
        return ("---\ndescription: Spec-driven development - gated spec, tasks, implement, validate cycle\n"
                "agent: agent\n---\n\n%s\n\nArguments: ${input:args:feature, next, status, new <feature>, ...}\n"
                % body)
    if agent == "gemini":
        return ('description = "Spec-driven development: gated spec, tasks, implement, validate cycle"\n'
                'prompt = """\n%s\n\nArguments: {{args}}\n"""\n' % body)
    if agent == "devin":
        return "# /sdd\n\n%s\n\nArguments: whatever the user typed after /sdd.\n" % body
    return "%s\n\nArguments: whatever the user typed after /sdd.\n" % body


def agents_block(skills):
    where = ", ".join("`%s`" % s for s in skills)
    return """%s
## SDD (spec-driven development)

This repository uses the SDD workflow, installed in %s (the same files in each).
**Never start it unless the user asks** ("run sdd", `/sdd ...`).

When they do: read `%s/SKILL.md` and follow it exactly. `<skill-dir>` in it means that directory.
Always start with `python3 %s/scripts/assess-sdd-state.py --format text`, read only the files it
lists, run one stage, write the handoff, and stop at gates.

Non-negotiables: assess state with the script, never from memory. Only the user approves specs,
discovery, plans, ADRs and the roadmap. No production code without a failing test recorded by
`sdd-task.py red`. Only `sdd-task.py done` checks a task box. Never edit `spec.md` during
implementation. No claim of done or passing without fresh command output.

If you have no subagent tool, run each "dispatch a fresh subagent with prompts/X.md" as a separate
pass that re-reads only that prompt's inputs, and record `self (no subagent tool)`. When a hook
denies a call with "SDD guard", take the step it names; never work around it. When it says to ask
the user, ask, and retry the same call once after they say yes.
%s
""" % (BEGIN, where, skills[0], skills[0], END)


def tree(root):
    """{relative path: bytes} of a skill folder, without caches; {} when it does not exist."""
    if not root.is_dir():
        return {}
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}


class Plan:
    def __init__(self, target, dry):
        self.target, self.dry, self.done = target, dry, []

    def write(self, rel, text):
        p = self.target / rel
        if p.exists() and p.read_text(encoding="utf-8") == text:
            return
        self.done.append(("update" if p.exists() else "create", rel))
        if not self.dry:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")

    def copy_skill(self, rel):
        dest = self.target / rel
        if dest.resolve() == SKILL or tree(dest) == tree(SKILL):
            return
        self.done.append(("copy skill to", rel))
        if not self.dry:
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(SKILL, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    def json(self, rel):
        p = self.target / rel
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            raise SystemExit("%s is not valid JSON; fix or move it, then re-run." % p)


def install(target, agents, hooks=True, dry=False):
    plan = Plan(target, dry)
    skills = []
    for a in agents:
        s = AGENTS[a]["skill"]
        if s not in skills:
            skills.append(s)
            plan.copy_skill(s)
    for a in agents:
        spec, skill = AGENTS[a], AGENTS[a]["skill"]
        if spec.get("command"):
            plan.write(spec["command"], command_text(a, skill))
        if hooks and spec.get("hooks"):
            plan.write(spec["hooks"], json.dumps(hooks_config(a, skill, plan.json(spec["hooks"])), indent=2) + "\n")
    path = target / "AGENTS.md"
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    block = agents_block(skills)
    if BEGIN in text and END in text:
        new = text[:text.index(BEGIN)] + block.rstrip("\n") + text[text.index(END) + len(END):]
    else:
        new = (text.rstrip("\n") + "\n\n" if text.strip() else "") + block
    plan.write("AGENTS.md", new)
    ignore = target / ".gitignore"
    lines = ignore.read_text(encoding="utf-8").splitlines() if ignore.exists() else []
    if ".sdd/" not in lines:
        plan.write(".gitignore", "\n".join(lines + [".sdd/"]) + "\n")
    return plan.done


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install SDD into a repository for one or more coding agents.")
    ap.add_argument("target", help="the repository to install into")
    ap.add_argument("--agent", action="append", required=True, choices=list(AGENTS) + ["all"],
                    help="repeatable; 'all' = %s" % ", ".join(ALL))
    ap.add_argument("--no-hooks", action="store_true", help="skip the guardrail hooks")
    ap.add_argument("--dry-run", action="store_true", help="print what would change, change nothing")
    args = ap.parse_args(argv)
    target = Path(args.target).resolve()
    if not target.is_dir():
        ap.error("%s is not a directory" % target)
    agents = []
    for a in args.agent:
        for x in (ALL if a == "all" else [a]):
            if x not in agents:
                agents.append(x)
    done = install(target, agents, hooks=not args.no_hooks, dry=args.dry_run)
    for verb, rel in done:
        print("%s%s %s" % ("would " if args.dry_run else "", verb, rel))
    if not done:
        print("already up to date")
    if "claude" in agents and not args.no_hooks:
        print("note: if the sdd Claude Code plugin is also installed, its hooks and these run twice; keep one.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
