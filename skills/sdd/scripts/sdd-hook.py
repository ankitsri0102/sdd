#!/usr/bin/env python3
"""sdd-hook — agent hooks that turn SDD's Iron Laws into harness rules.

Python 3.8+ stdlib only. Wired up by hooks/hooks.json at the plugin root for Claude Code, and by
sdd-install.py for other agents, each with `--agent <name>` (claude, copilot, cursor, codex, gemini,
devin) so the script reads that agent's event JSON and answers in its format. Below, the Claude
Code event names; agents/ADAPTERS maps the others.

  sdd-hook.py prompt    UserPromptSubmit  When the user's own message approves, log the current Spec-Hash
                                          (features in the spec stage), Tasks-Hash (audited plans),
                                          Discovery-Hash or Roadmap-Hash (one awaiting approval), or the hash of each
                                          ADR a spec cites that is not accepted yet to .sdd/approvals.jsonl.
                                          assess-sdd-state.py accepts only logged approvals once that file
                                          exists.
  sdd-hook.py pretool   PreToolUse        Deny: spec.md edits during implementation, hand-ticked task boxes,
                                          writes to evidence files, production code outside Stage 3 or before
                                          a RED run (or a pin, for a **Pin:** task). Ask: code edits on a main
                                          branch, edits under project.md's protected paths, edits that drop a
                                          protected path or hard rule from project.md, destructive or shared
                                          operations (force-push, hard reset, rm -r, publish, DROP TABLE),
                                          extending a loop budget, building on a red baseline.
  sdd-hook.py stop      Stop              Block ending the turn once when SDD artifacts changed after handoff.md.
  sdd-hook.py session   SessionStart      After resume or compaction, re-inject the assess summary as context.

The hooks do nothing unless the repository has an SDD root (docs/sdd, or SDD_ROOT) holding a
feature that is not done, or the user invoked /sdd in this session (.sdd/run.json; saying "leave
sdd" clears it): then code edits wait for an approved plan. SDD_GUARD=off turns off pretool and stop; approvals are still logged.
An internal error fails open (the tool call is allowed) and is reported on stderr.

Agents with no "ask the user" answer (all but Claude Code and Cursor) get a denial that tells the agent to
ask; the user's next yes/approve message lets that exact call through once (.sdd/asks.json).

These rules raise the cost of skipping a step; they are not a sandbox. A determined agent can
still write files through an interpreter. Reviewers see the RED evidence in every review package.
"""
from __future__ import annotations

import datetime as dt
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Scratch paths are resolved after Repo() moves to the repo top. From a parallel-lane worktree they
# point at the orchestrator checkout's .sdd/ (assess.work_root), so evidence stays in one place.
def approvals_path():
    return A.work_root() / "approvals.jsonl"


def run_path():
    """Marker: this session's user invoked /sdd (written by the prompt hook)."""
    return A.work_root() / "run.json"
RUN_MAX_AGE = 12 * 3600                   # when the agent sends no session id

EVIDENCE_NAMES = {"approvals.jsonl", "red.json", "red.log", "evidence.json", "tests.log", "loop.json", "lane.json",
                  "pin.json", "pin.log", "baseline.json", "baseline.log", "asks.json"}
CHECKED_BOX = re.compile(r"^\s*-\s*\[[xX-]\]\s+\**\s*(T\d{3,})\b", re.M)

APPROVE_WORDS = r"(approved?|lgtm|looks good|go ahead|ship it|sounds good)"
APPROVE = re.compile(r"\b%s\b" % APPROVE_WORDS, re.I)
NEGATED = re.compile(r"(\b(not|never|no)\b|n't)[\w\s,]{0,20}?\b%s\b" % APPROVE_WORDS, re.I)

INVOKE = re.compile(r"^\s*/(?:[\w-]+:)?sdd\b|\brun sdd\b", re.I)
LEAVE = re.compile(r"\b(leave|exit|quit|stop|drop|skip|without|no)\s+(the\s+)?/?sdd\b", re.I)

PROTECTED = (r"\S*(?:approvals\.jsonl|red\.(?:json|log)|evidence\.json|tests\.log|loop\.json|lane\.json|"
             r"pin\.(?:json|log)|baseline\.(?:json|log)|asks\.json)")
PROTECTED_CMD = re.compile(PROTECTED)
# Per command segment: does it write a protected file (not merely read one)?
WRITES_PROTECTED = [
    re.compile(r"(?<![0-9&])>>?\|?\s*['\"]?" + PROTECTED),                      # > file, >> file
    re.compile(r"\btee\b(\s+-\S+)*\s+['\"]?" + PROTECTED),                     # tee [-a] file
    re.compile(r"\b(sed|perl)\b.*\s-i\b.*" + PROTECTED),                        # in-place edit
    re.compile(r"^\s*(sudo\s+)?(rm|mv|truncate|ln|unlink|chmod)\b.*" + PROTECTED),  # any operand
    re.compile(r"^\s*(sudo\s+)?(cp|install|rsync)\b.*\s['\"]?" + PROTECTED + r"['\"]?\s*$"),  # destination
    re.compile(r"\bdd\b.*\bof=" + PROTECTED),
    re.compile(r"\b(python[\d.]*|node|ruby|perl)\b.*" + PROTECTED + r".*(['\"][wa]\+?['\"]|write|dump|unlink|"
               r"remove|rename|replace)"),
]
SEGMENTS = re.compile(r"&&|\|\||[;|\n]")
TASKS_BOX_CMD = re.compile(r"((?<![0-9&])>>?\s*\S*tasks\.md|\btee\b[^|;&]*tasks\.md|"
                           r"\b(sed|perl)\b[^|;&]*\s-i[^|;&]*tasks\.md)")
ASK_CMD = [
    (r"\bgit\s+push\b[^|;&]*(\s--force(-with-lease)?\b|\s-f\b)", "force-push"),
    (r"\bgit\s+push\b[^|;&]*\b(main|master|trunk)\b", "a push to a main branch"),
    (r"\bgit\s+reset\b[^|;&]*--hard\b", "a hard reset"),
    (r"\bgit\s+clean\s+-[a-zA-Z]*f", "git clean"),
    (r"\bgit\s+branch\b[^|;&]*\s-D\b", "force-deleting a branch"),
    (r"\b(drop\s+(table|database|schema)|truncate\s+table)\b", "destructive SQL"),
    (r"sdd-task\.py\b[^|;&]*\sunblock\b", "extending a task's loop budget"),
    (r"sdd-task\.py\b[^|;&]*\sbaseline\b[^|;&]*--accept-red\b", "building on a red baseline"),
    (r"\b(npm|pnpm|yarn)\s+publish\b|\btwine\s+upload\b|\bcargo\s+publish\b|\bgh\s+release\s+create\b",
     "publishing"),
]
SAFE_RM_PREFIXES = (".sdd/", "/tmp/", "/private/tmp/")


def load_assess():
    spec = importlib.util.spec_from_file_location("sdd_assess", HERE / "assess-sdd-state.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = load_assess()
CODE_EXT, TEST_PATH = A.CODE_EXT, A.TEST_PATH
_ad = importlib.util.spec_from_file_location("sdd_agents", HERE / "sdd_agents.py")
AD = importlib.util.module_from_spec(_ad)
_ad.loader.exec_module(AD)
OUT = AD.Output("claude", "pretool")
CALL = {"key": "", "what": ""}  # the tool call being guarded (for asks on agents without a native ask)


# ---------------------------------------------------------------- asks (agents without a native "ask")
ASK_TTL = 3600
YES = re.compile(r"^\W*(yes|yep|yeah|y|ok|okay|sure|do it|proceed|confirmed?|allowed?|%s)\b" % APPROVE_WORDS, re.I)


def asks_path():
    return A.work_root() / "asks.json"


def _asks():
    try:
        return json.loads(asks_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_asks(asks):
    now = dt.datetime.now().timestamp()
    asks = {k: v for k, v in asks.items() if now - v.get("time", 0) < ASK_TTL}
    asks_path().parent.mkdir(parents=True, exist_ok=True)
    asks_path().write_text(json.dumps(asks, indent=1) + "\n", encoding="utf-8")


def pend_ask(key, what, reason):
    asks = _asks()
    asks[key] = {"what": what, "reason": reason[:200], "time": dt.datetime.now().timestamp(), "granted": False}
    _save_asks(asks)


def grant_used(key):
    """True (and the grant is spent) when the user said yes to this exact call after it was asked."""
    asks = _asks()
    a = asks.get(key)
    if not a or not a.get("granted") or dt.datetime.now().timestamp() - a.get("time", 0) > ASK_TTL:
        return False
    del asks[key]
    _save_asks(asks)
    return True


def grant_asks(prompt):
    """The user's own message answers the agent's pending question: a yes grants each pending ask once."""
    asks = _asks()
    pending = [k for k, v in asks.items() if not v.get("granted")]
    if not pending:
        return
    if YES.search(prompt) and not NEGATED.search(prompt) and not re.match(r"^\W*no\b", prompt, re.I):
        for k in pending:
            asks[k]["granted"] = True
        OUT.context("SDD hook: the user allowed %s. Retry it once, exactly as before."
                    % "; ".join(asks[k]["what"] for k in pending))
    else:
        for k in pending:
            del asks[k]
    _save_asks(asks)


class Repo:
    """The SDD view of the repository the hook fired in. Changes the process cwd to its top level."""

    def __init__(self, data):
        cwd = data.get("cwd") or os.getcwd()
        r = subprocess.run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
        self.top = Path(r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else cwd).resolve()
        os.chdir(self.top)
        self.root = Path(os.environ.get("SDD_ROOT", "docs/sdd"))
        self._states = {}

    def enabled(self):
        return self.root.is_dir() or run_path().exists()

    def state(self, feature):
        if feature not in self._states:
            self._states[feature] = A.assess(self.root, feature, roadmap=False)
        return self._states[feature]

    def active(self):
        """States of the features that are not done, most recent first."""
        if not self.root.is_dir():
            return []
        return [s for s in (self.state(f) for f in A.features(self.root)) if s["stage"] != "done"]

    def rel(self, path):
        """Path relative to the repo top as a posix string, or None when outside the repo."""
        if not path:
            return None
        p = Path(path if os.sep == "\\" else A.norm(path))  # a Windows-style path sent on macOS or Linux
        p = (p if p.is_absolute() else self.top / p).resolve()
        try:
            return p.relative_to(self.top).as_posix()
        except ValueError:
            return None

    def feature_file(self, rel):
        """(feature, filename) when rel is <root>/<feature>/<file>, else None."""
        parts = Path(rel).parts
        root = self.root.parts
        if len(parts) == len(root) + 2 and parts[:len(root)] == root:
            return parts[-2], parts[-1]
        return None

    def sdd_run(self, data):
        """True when this session's user invoked /sdd (and has not said to leave it)."""
        try:
            run = json.loads(run_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        sid = data.get("session_id")
        if sid and run.get("session"):
            return sid == run["session"]
        return dt.datetime.now().timestamp() - run_path().stat().st_mtime < RUN_MAX_AGE

    def ensure_approval_log(self):
        """Create the approval log so assess enforces it from the first message on. Approvals stamped
        before the hooks were installed are carried over as `baseline` entries, so work in flight
        is not sent back to its gates."""
        if approvals_path().exists():
            return
        lines = []
        for s in (self.state(f) for f in A.features(self.root)):
            passed = {"spec": [], "tasks": ["spec"]}.get(s["stage"], ["spec", "plan"])
            for kind in passed:
                h = s["hashes"].get(kind)
                if h:
                    lines.append(json.dumps({"time": dt.datetime.now().isoformat(timespec="seconds"),
                                             "feature": s["feature"], "kind": kind, "hash": h, "baseline": True,
                                             "prompt": "(approved before the SDD hooks were installed)"}))
        for kind, doc in (("roadmap", A.parse_roadmap(self.root) if self.root.is_dir() else None),
                          ("discovery", A.parse_discovery(self.root) if self.root.is_dir() else None)):
            if doc and doc["status"] == "approved" and doc["approved_hash"] == doc["hash"]:
                lines.append(json.dumps({"time": dt.datetime.now().isoformat(timespec="seconds"),
                                         "feature": "_" + kind, "kind": kind, "hash": doc["hash"], "baseline": True,
                                         "prompt": "(approved before the SDD hooks were installed)"}))
        for a in (A.parse_adrs(self.root) if self.root.is_dir() else {}).values():
            if a["state"] == "approval_unlogged" or a["state"] == "accepted":
                lines.append(json.dumps({"time": dt.datetime.now().isoformat(timespec="seconds"), "feature": "_adr",
                                         "kind": "adr", "hash": a["hash"], "adr": a["id"], "baseline": True,
                                         "prompt": "(accepted before the SDD hooks were installed)"}))
        self._states.clear()
        approvals_path().parent.mkdir(parents=True, exist_ok=True)
        approvals_path().write_text("".join(l + "\n" for l in lines), encoding="utf-8")


# ---------------------------------------------------------------- UserPromptSubmit
def track_run(data):
    """Remember that the user invoked /sdd in this session, or forget it when they say to leave it."""
    prompt = data.get("prompt") or ""
    if INVOKE.search(prompt):
        run_path().parent.mkdir(parents=True, exist_ok=True)
        run_path().write_text(json.dumps({"session": data.get("session_id"), "prompt": prompt[:200],
                                   "time": dt.datetime.now().isoformat(timespec="seconds")}) + "\n",
                       encoding="utf-8")
    elif LEAVE.search(prompt) and run_path().exists():
        run_path().unlink()


def on_prompt(repo, data):
    track_run(data)
    grant_asks(data.get("prompt") or "")
    if not repo.root.is_dir():
        return
    repo.ensure_approval_log()
    prompt = data.get("prompt") or ""
    if not APPROVE.search(prompt) or NEGATED.search(prompt):
        return
    logged = []
    for s in repo.active():
        kind = None
        if s["stage"] == "spec" and s["hashes"].get("spec"):
            kind, h = "spec", s["hashes"]["spec"]
        elif s["stage"] == "tasks" and s["status"] in ("awaiting_approval", "plan_approval_unlogged"):
            kind, h = "plan", s["hashes"]["plan"]
        if kind:
            entry = {"time": dt.datetime.now().isoformat(timespec="seconds"), "feature": s["feature"],
                     "kind": kind, "hash": h, "session": data.get("session_id"), "prompt": prompt[:300]}
            with approvals_path().open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
            logged.append("%s of `%s` (%s-hash %s)" % (kind, s["feature"], "Spec" if kind == "spec" else "Tasks", h))
    adrs = A.parse_adrs(repo.root)
    for s in repo.active():
        if s["stage"] != "spec" and s["status"] != "adr_pending":
            continue
        for a in (s.get("decisions") or {}).get("cited", []):
            x = adrs.get(a)
            if x and x["state"] not in ("accepted",) + A.ADR_CLOSED and a not in str(logged):
                entry = {"time": dt.datetime.now().isoformat(timespec="seconds"), "feature": "_adr", "kind": "adr",
                         "hash": x["hash"], "adr": a, "session": data.get("session_id"), "prompt": prompt[:300]}
                with approvals_path().open("a", encoding="utf-8") as f:
                    f.write(json.dumps(entry) + "\n")
                logged.append("decision %s (%s-Hash %s)" % (a, a, x["hash"]))
    status = str(A.assess(repo.root, None)["status"])
    for kind, doc in (("roadmap", A.parse_roadmap(repo.root)), ("discovery", A.parse_discovery(repo.root))):
        if doc and A.doc_approval(doc, kind) != "approved" and status.startswith(kind + "_"):
            entry = {"time": dt.datetime.now().isoformat(timespec="seconds"), "feature": "_" + kind, "kind": kind,
                     "hash": doc["hash"], "session": data.get("session_id"), "prompt": prompt[:300]}
            with approvals_path().open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
            logged.append("%s (%s-Hash %s)" % (kind, kind.capitalize(), doc["hash"]))
    if logged:
        OUT.context("SDD hook: recorded the user's approval of the %s in .sdd/approvals.jsonl. If the user meant to "
              "approve, stamp it as the stage describes; otherwise ignore this." % "; ".join(logged))


# ---------------------------------------------------------------- PreToolUse
def decide(decision, reason):
    if decision == "ask" and not OUT.native_ask:
        if grant_used(CALL["key"]):
            return True  # the user said yes to this exact call: allow it, once
        pend_ask(CALL["key"], CALL["what"], reason)
        decision, reason = "deny", (reason + " STOP and ask the user for an explicit OK, naming this action. When "
                                    "they answer yes, retry the exact same call once; it will be let through.")
    OUT.tool(decision, "SDD guard: " + reason)
    return True


def checked(text):
    return set(CHECKED_BOX.findall(text or ""))


def edit_pairs(tool, inp):
    """(old, new) text pairs for an edit tool call."""
    if tool == "MultiEdit":
        return [(e.get("old_string", ""), e.get("new_string", "")) for e in inp.get("edits") or []]
    if tool == "Edit":
        return [(inp.get("old_string", ""), inp.get("new_string", ""))]
    return []


def guard_tasks(repo, rel, tool, inp):
    if tool == "Write":
        try:
            before = (repo.top / rel).read_text(encoding="utf-8")
        except OSError:
            before = ""
        ticked = checked(inp.get("content")) - checked(before)
    else:
        ticked = set()
        for old, new in edit_pairs(tool, inp):
            ticked |= checked(new) - checked(old)
    if ticked:
        return decide("deny", "only `sdd-task.py done` (which runs the test) may check a task box, and only "
                              "`sdd-task.py descope` may mark one [-]. Blocked hand edit of %s."
                      % ", ".join(sorted(ticked)))
    return False


def guard_spec(repo, feature):
    s = repo.state(feature)
    if s["stage"] in ("implement", "validate") and (s["handoff"] or {}).get("to") != "spec":
        return decide("deny", "never edit spec.md during %s. Record an open question in handoff.md, set "
                              "`To: spec`, and stop for the user." % s["stage"])
    return False


def task_marked(repo, feature, task, marker):
    """True when the plan gives the task a `**<marker>:**` line (Check: no RED step; Pin: behavior-preserving)."""
    try:
        lines = (repo.root / feature / "tasks.md").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    start = next((i for i, l in enumerate(lines) if re.match(r"^\s*-\s*\[.\]\s+\**\s*%s\b" % task, l)), None)
    if start is None:
        return False
    for l in lines[start + 1:]:
        if re.match(r"^\s*-\s*\[.\]\s+\**\s*T\d{3,}\b", l) or re.match(r"^#{1,3}\s", l):
            break
        if re.search(r"\*\*%s:\*\*" % marker, l):
            return True
    return False


def guard_code(repo, rel, data):
    if Path(rel).suffix.lower() not in CODE_EXT:
        return False
    active = repo.active()
    if not active:
        if repo.sdd_run(data):
            dc = A.parse_discovery(repo.root)
            if dc and A.discovery_approval(dc) != "approved":
                return decide("deny", "discovery is not approved yet, so nothing is built in the repository. A "
                                      "feasibility spike goes in a scratch directory outside it "
                                      "(stages/0-discovery.md, step 6).")
            return decide("deny", "this session is an /sdd run and no feature has an approved plan yet. Write a "
                                  "short spec under %s/<feature>/ with stated defaults and ask the user for a "
                                  "one-word approval. Only the user can leave the workflow (by saying so)."
                          % repo.root.as_posix())
        return False
    impl = [s for s in active if s["stage"] == "implement"]
    if not impl:
        s = active[0]
        why = {"spec": "the spec is not approved yet", "tasks": "the plan is not approved yet",
               "validate": "validation does not change code (add a FIX task under ## Fixes instead)"}
        return decide("deny", "no code while `%s` is in the %s stage: %s. If this edit has nothing to do with "
                              "SDD, the user can set SDD_GUARD=off." % (s["feature"], s["stage"],
                                                                         why.get(s["stage"], "")))
    lane = A.lane_info()
    started, ready = [], []
    for s in impl:
        for t in s["task_progress"]["open_ids"]:
            if lane and (s["feature"], t) != (lane["feature"], lane["task"]):
                continue  # in a lane, only the lane's own task counts
            work = A.work_root() / s["feature"] / t
            if (work / "base").exists():
                started.append("%s/%s" % (s["feature"], t))
                if ((work / "red.json").exists() or task_marked(repo, s["feature"], t, "Check") or
                        ((work / "pin.json").exists() and task_marked(repo, s["feature"], t, "Pin"))):
                    ready.append(t)
    if not started:
        return decide("deny", "no task is started. Run `sdd-task.py start <feature> <task>` before editing code.")
    if not ready and not TEST_PATH.search(rel):
        return decide("deny", "TDD: production code before a failing test (%s). Write the test, then record "
                              "it with `sdd-task.py red <feature> <task> --test \"<cmd>\"` (a **Pin:** task records its "
                              "characterization test with `sdd-task.py pin` instead)." % ", ".join(started))
    if impl[0]["git"].get("on_main"):
        return decide("ask", "implementing on branch '%s'. SDD never commits feature work to a main branch "
                             "without explicit consent (disciplines/workspace-isolation.md)."
                      % impl[0]["git"]["branch"])
    return False


def project_rules(text):
    ctx_like = {"protected": [g for b in A.bullets(A.section(text, "Protected paths"))
                              for g in re.findall(r"`([^`]+)`", b)[:1]],
                "rules": A.bullets(A.section(text, "Hard rules"))}
    return set("path " + g for g in ctx_like["protected"]) | set("rule " + r for r in ctx_like["rules"])


def guard_project(repo, rel, tool, inp):
    """Adding to project.md is fine; dropping or rewording a protected path or hard rule is the user's call."""
    try:
        before = (repo.top / rel).read_text(encoding="utf-8")
    except OSError:
        return False  # mapping the project for the first time
    if tool == "Write":
        after = inp.get("content") or ""
    else:
        after = before
        for old, new in edit_pairs(tool, inp):
            after = after.replace(old, new, 1)
    gone = sorted(project_rules(before) - project_rules(after))
    if gone:
        return decide("ask", "this edit removes or rewords what %s protects (%s). Protected paths and hard rules "
                             "belong to the user: it needs their OK." % (rel, "; ".join(g.split(" ", 1)[1] for g in gone)))
    return False


def guard_protected(repo, rel):
    ctx = A.project_context(repo.root)
    g = A.is_protected(rel, ctx["protected"]) if ctx else None
    if g:
        return decide("ask", "%s is under a protected path in %s (`%s`). Editing it needs the user's explicit OK."
                      % (rel, ctx["path"], g))
    return False


WRITE_VERBS = {"rm", "mv", "truncate", "unlink", "chmod", "chown", "touch", "shred", "ln"}  # every operand is written
DEST_VERBS = {"cp", "install", "rsync"}                                                # only the last one


def bash_write_targets(cmd):
    """Paths a command line writes, as best a hook can tell: redirect and tee targets, operands of
    in-place edits and of file commands, and paths that git checkout/restore/rm/mv overwrite."""
    targets = []
    for seg in SEGMENTS.split(cmd):
        targets += re.findall(r"(?<![0-9&<])>>?\|?\s*['\"]?([^\s'\";&|<>]+)", seg)
        try:
            toks = shlex.split(re.sub(r"(?<![0-9&<])>>?\|?\s*\S+", " ", seg))
        except ValueError:
            continue
        while toks and (toks[0] in ("sudo", "env", "command", "nohup") or re.match(r"^\w+=", toks[0])):
            toks = toks[1:]
        if not toks:
            continue
        verb, args = Path(toks[0]).name, [t for t in toks[1:] if not t.startswith("-")]
        if verb == "tee" or verb in WRITE_VERBS:
            targets += args
        elif verb in DEST_VERBS and args:
            targets.append(args[-1])
        elif verb in ("sed", "perl") and any(re.match(r"^-\w*i", t) for t in toks[1:]):
            targets += args[1:] if verb == "sed" or len(args) > 1 else args
        elif verb == "dd":
            targets += [t[3:] for t in toks if t.startswith("of=")]
        elif verb == "git" and len(toks) > 1 and toks[1] in ("checkout", "restore", "rm", "mv", "apply"):
            targets += [t for t in toks[2:] if not t.startswith("-") and ("/" in t or "." in t)]
    return targets


def guard_bash_protected(repo, cmd):
    """A shell write into one of project.md's protected paths asks the user, as an Edit there would."""
    ctx = A.project_context(repo.root)
    if not ctx or not ctx["protected"]:
        return False
    for t in bash_write_targets(cmd):
        rel = repo.rel(t)
        g = A.is_protected(rel, ctx["protected"]) if rel else None
        if g:
            return decide("ask", "this command writes %s, under a protected path in %s (`%s`). It needs the user's "
                                 "explicit OK." % (rel, ctx["path"], g))
    return False


def rm_targets_safe(segment):
    try:
        toks = shlex.split(segment)
    except ValueError:
        return False
    args = [t for t in toks[1:] if not t.startswith("-")]
    return bool(args) and all(t.startswith(SAFE_RM_PREFIXES) for t in args)


def guard_bash(repo, cmd):
    if PROTECTED_CMD.search(cmd) and any(w.search(seg) for seg in SEGMENTS.split(cmd) for w in WRITES_PROTECTED):
        return decide("deny", "SDD evidence files (.sdd/approvals.jsonl, red.*, pin.*, baseline.*, evidence.json, "
                              "tests.log, loop.json, lane.json) are written only by the SDD scripts and hooks. A spent loop "
                              "budget is the user's decision, not a file to reset.")
    if TASKS_BOX_CMD.search(cmd) and re.search(r"[xX-]\\?\]", cmd):
        return decide("deny", "task boxes change only through `sdd-task.py done` or `descope`; edit other "
                              "parts of tasks.md with the Edit tool.")
    for pattern, what in ASK_CMD:
        if re.search(pattern, cmd, re.I):
            return decide("ask", "%s is an SDD stop condition: it needs the user's explicit OK." % what)
    if guard_bash_protected(repo, cmd):
        return True
    for seg in SEGMENTS.split(cmd):
        if re.match(r"\s*(sudo\s+)?rm\s+(-\S*\s+)*-\S*[rR]", seg) and not rm_targets_safe(seg.strip()):
            return decide("ask", "recursive delete is an SDD stop condition: it needs the user's explicit OK.")
    return False


def on_pretool(repo, data):
    repo.ensure_approval_log()
    tool, inp = data.get("tool_name") or "", data.get("tool_input") or {}
    if tool == "Bash":
        return guard_bash(repo, inp.get("command") or "")
    if tool not in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return False
    rel = repo.rel(inp.get("file_path") or inp.get("notebook_path"))
    if rel is None:
        return False
    if rel.startswith(".sdd/") and Path(rel).name in EVIDENCE_NAMES:
        return decide("deny", "%s is evidence written only by the SDD scripts and hooks." % rel)
    lane = A.lane_info()
    root = repo.root.as_posix().rstrip("/") + "/"
    if lane:
        if rel.startswith(root):
            return decide("deny", "this is the parallel lane for %s: SDD artifacts change only in the orchestrator's "
                                  "checkout (%s), after `sdd-task.py join`. Put notes in your report instead."
                          % (lane["task"], lane["home"]))
        if Path(rel).suffix.lower() in CODE_EXT:
            try:
                info = A.task_info((repo.root / lane["feature"] / "tasks.md").read_text(encoding="utf-8"))
                files = info.get(lane["task"], {}).get("files", [])
            except OSError:
                files = []
            if rel not in files:
                return decide("deny", "%s lists **Files:** %s. Other lanes are editing other files in parallel, so "
                                      "%s is off limits here: report NEEDS_CONTEXT and let the orchestrator handle it "
                                      "after the join." % (lane["task"], ", ".join(files) or "(none)", rel))
    if rel == (repo.root / A.PROJECT_FILE).as_posix():
        return guard_project(repo, rel, tool, inp)
    ff = repo.feature_file(rel)
    if ff:
        feature, name = ff
        if name == "tasks.md":
            return guard_tasks(repo, rel, tool, inp)
        if name == "spec.md":
            return guard_spec(repo, feature)
        return False
    if rel.startswith((root, ".sdd/")):
        return False
    return guard_code(repo, rel, data) or guard_protected(repo, rel)


# ---------------------------------------------------------------- Stop
ARTIFACTS = ("spec.md", "tasks.md", "audit.md", "progress.md", "validation.md")


def on_stop(repo, data):
    if data.get("stop_hook_active") or data.get("loop_count"):
        return
    stale = []
    for s in repo.active():
        d = repo.root / s["feature"]
        times = [(d / n).stat().st_mtime for n in ARTIFACTS if (d / n).exists()]
        times += [v.stat().st_mtime for v in d.glob("validation-*.md")]
        if not times:
            continue
        h = d / "handoff.md"
        if not h.exists() or max(times) > h.stat().st_mtime + 1:
            stale.append(s["feature"])
    if stale:
        OUT.block_stop(
              "SDD: artifacts of %s changed after handoff.md was written. If SDD work happened this turn, update "
              "handoff.md (protocols/handoff.md), re-run assess-sdd-state.py, and commit the artifacts, even "
              "when stopping at a gate. Then end by repeating, in full, any question or approval request you "
              "had for the user: your last message is the one they act on. If no SDD work happened, say so and "
              "stop." % ", ".join(stale))


# ---------------------------------------------------------------- SessionStart
def on_session(repo, data):
    repo.ensure_approval_log()
    active = repo.active()
    if not active or (OUT.agent != "claude" and data.get("source") in ("startup", "new", "clear")):
        return
    OUT.context("SDD state of this repository, re-read after %s. This is context only: don't start or continue the "
                "/sdd workflow unless the user asks.\n\n" % (data.get("source") or "a restart")
                + "\n\n".join(A.render_text(s) for s in active[:3]))


EVENTS = {"prompt": on_prompt, "pretool": on_pretool, "stop": on_stop, "session": on_session}


def on_pretool_any(repo, data):
    """Run the guards on each file or command the agent's tool call touches; the first decision wins."""
    for tool, inp in AD.tool_calls(data.get("tool_name"), data.get("tool_input")):
        CALL.update(key=AD.call_key(tool, inp), what=AD.call_what(tool, inp))
        if on_pretool(repo, dict(data, tool_name=tool, tool_input=inp)):
            return True
    return False


def main(argv):
    global OUT
    argv = list(argv)
    agent = os.environ.get("SDD_AGENT", "claude")
    if len(argv) == 3 and argv[0] == "--agent":
        agent, argv = argv[1], argv[2:]
    if len(argv) != 1 or argv[0] not in EVENTS or agent not in AD.AGENTS:
        print("usage: sdd-hook.py [--agent %s] %s  (hook JSON on stdin)" % ("|".join(AD.AGENTS), "|".join(EVENTS)),
              file=sys.stderr)
        return 2
    event = argv[0]
    OUT = AD.Output(agent, event)
    try:
        data = AD.normalize(json.loads(sys.stdin.read() or "{}"))
        if os.environ.get("SDD_GUARD", "").lower() == "off" and event in ("pretool", "stop"):
            return 0
        repo = Repo(data)
        if repo.enabled():
            (on_pretool_any if event == "pretool" else EVENTS[event])(repo, data)
        elif event == "prompt":
            track_run(data)
    except Exception as e:  # fail open: a broken guard must not block all work
        OUT.clear()
        print("sdd-hook %s: internal error, allowing: %s: %s" % (event, type(e).__name__, e), file=sys.stderr)
    OUT.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
