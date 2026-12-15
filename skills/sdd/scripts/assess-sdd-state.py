#!/usr/bin/env python3
"""assess-sdd-state — the single source of truth for "where is this feature in SDD?".

Read-only. Python 3.8+ stdlib only. Works with or without git.

Stages:   spec -> tasks -> implement -> validate -> done
Artifacts (default root docs/sdd/<feature>/):
  spec.md        Status, Approved-Hash, Profile   (Stage 1)
  tasks.md       Spec-Hash, Mode, phased tasks    (Stage 2)
  audit.md       Verdict, Spec-Hash, Tasks-Hash   (Stage 2)
  progress.md    ledger: completions, rulings     (Stage 3)
  validation.md  Verdict, Route, Commit, ...      (Stage 4)
  handoff.md     From/To baton                    (every stage)

Drift is detected with content hashes, not mtimes, so it survives git checkout/clone.

Usage:
  assess-sdd-state.py [--root docs/sdd] [--feature NAME] [--format json|text]
  assess-sdd-state.py --stamp [--feature NAME]    # hashes + HEAD to copy into artifacts
  assess-sdd-state.py --list                      # list features and their stages

Profiles (spec.md `Profile:`): standard (default) or prototype. A prototype spec carries
`Timebox: 4h` and `Started: <ISO time>`; the script then reports elapsed/remaining time and
warns when the current stage is past its share of the box. SDD_NOW=<ISO time> overrides "now".

Parallel lanes and loop budget: `[P]` tasks are checked for shared files and same-run Consumes;
`sdd-task.py fork` runs a safe batch in one git worktree per task and `join` merges them back.
Each task's fix loops are counted in .sdd/<feature>/<task>/loop.json: 3 failed runs or review
rounds per tier, one model escalation; after that the stage is `implement / stuck` until the
user decides. In a lane worktree, .sdd/ means the orchestrator checkout's .sdd/.

Existing code: <root>/project.md is the project context every stage reads (architecture,
conventions, commands, protected paths, hard rules); a repository that has code but no project.md
is mapped first. Before a feature's first task, `sdd-task.py baseline` records the test suite's
result on the untouched code (.sdd/<feature>/baseline.json); a red baseline is a gate.

Approval log: when .sdd/approvals.jsonl exists (the SDD hooks create it and append an entry each
time the user's own chat message approves), an Approved-Hash or a chosen Mode only counts if the
log holds a user approval of exactly that Spec-Hash or Tasks-Hash. Without the file (no hooks),
the stamps are trusted as before.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import hashlib
import os
import json
import re
import subprocess
import sys
from pathlib import Path

TASK_RE = re.compile(r"^\s*-\s*\[( |x|X|-)\]\s+\**\s*(T\d{3,})\b[:\s*]*(.*?)\**\s*$")
PHASE_RE = re.compile(r"^##\s+(Phase\s+\w+|Fixes)\b[:\s\-—]*(.*)$", re.IGNORECASE)
FIXES_RE = re.compile(r"^##\s+Fixes\b", re.IGNORECASE | re.MULTILINE)
PLACEHOLDER_RE = re.compile(r"<[^<>\n]{2,60}>")
MAIN_BRANCHES = {"main", "master", "trunk", "develop"}
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
LOOP_CAP = 3  # failed `done` runs, or review fix rounds, per tier (stages/3-implementation.md)
LANE_MARKER = "sdd-lane.json"  # in a lane worktree's private git dir (written by `sdd-task.py fork`)
PROJECT_FILE = "project.md"  # <root>/project.md: the project context (templates/project.md)
CODE_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".kts", ".rb",
            ".cs", ".swift", ".c", ".cc", ".cpp", ".h", ".hpp", ".php", ".scala", ".ex", ".exs", ".dart",
            ".vue", ".svelte", ".sql", ".sh", ".lua", ".m", ".clj", ".erl", ".hs", ".ml", ".fs", ".r", ".jl",
            ".groovy", ".pl", ".pm", ".ps1", ".bash", ".zsh", ".tf", ".proto", ".zig", ".nim", ".vb", ".fsx",
            ".cshtml", ".razor", ".mts", ".cts", ".astro", ".sol", ".cob", ".cbl", ".f90", ".pas", ".ada", ".adb"}
# Files that mean "a project lives here" even when no source file matches CODE_EXT (build and package manifests).
PROJECT_MARKERS = {"package.json", "pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "pipfile",
                   "go.mod", "cargo.toml", "pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle",
                   "gemfile", "composer.json", "mix.exs", "pubspec.yaml", "makefile", "cmakelists.txt",
                   "dockerfile", "docker-compose.yml", "compose.yaml", "deno.json", "project.clj", "stack.yaml",
                   "package.swift", "build.sbt", "rebar.config", "dune-project", "*.csproj", "*.sln", "*.fsproj",
                   "*.vbproj", "*.cabal", "*.gemspec", "*.tf"}
# Folders skipped when walking a tree without git: dependencies, builds, caches, VCS and tool state.
SKIP_DIRS = {".git", ".hg", ".svn", ".sdd", ".worktrees", "node_modules", "vendor", "venv", ".venv", "env",
             "__pycache__", ".tox", ".mypy_cache", ".pytest_cache", "dist", "build", "target", "out", "bin", "obj",
             ".next", ".nuxt", ".gradle", ".idea", ".vscode", "coverage", ".terraform", "Pods", "DerivedData"}
WALK_LIMIT = 20000  # files looked at without git before giving up on the count (the answer is already "yes")
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|specs?|testing)/|(^|/)test_[^/]+$|_test\.[^/]+$|"
                       r"\.(test|spec)\.[^/]+$|(^|/)conftest\.py$|Tests?\.[^/.]+$", re.I)
# Cumulative share of a prototype time box by the END of each stage (see profiles/prototype.md).
TIMEBOX_SHARE = {"spec": 0.15, "tasks": 0.25, "implement": 0.85, "validate": 1.0, "done": 1.0}


# ---------------------------------------------------------------- helpers
def read(p: Path):
    try:
        return p.read_text(encoding="utf-8")
    except (FileNotFoundError, IsADirectoryError):
        return None


def field(text, key):
    """Value of a `Key: value` line (case-insensitive, markdown bold tolerated), lowercased."""
    if not text:
        return None
    m = re.search(r"^\s*\**%s\**\s*:\s*\**\s*(.+?)\s*$" % re.escape(key), text, re.I | re.M)
    if not m:
        return None
    v = m.group(1).strip().strip("`*").strip()
    return None if PLACEHOLDER_RE.fullmatch(v) else v.lower()


def short_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def spec_hash(spec):
    """Hash of spec content, ignoring approval bookkeeping (Status, Approved-*, Started) so that
    approving does not cause drift."""
    body = [l.rstrip() for l in spec.splitlines()
            if not re.match(r"^\s*\**(Status|Approved[-\s](By|On|Hash)|Started)\**\s*:", l, re.I)]
    return short_hash("\n".join(body).strip())


def plan_hash(tasks):
    """Hash of the audited plan: excludes checkbox state (open, done, descoped), the Mode line,
    and the ## Fixes section."""
    m = FIXES_RE.search(tasks)
    planned = tasks[: m.start()] if m else tasks
    planned = re.sub(r"^(\s*)-\s*\[[ xX-]\]", r"\1- [ ]", planned, flags=re.M)
    lines = [l.rstrip() for l in planned.splitlines() if not re.match(r"^\s*\**Mode\**\s*:", l, re.I)]
    return short_hash("\n".join(lines).strip())


def state_hash(tasks):
    """Hash of the full tasks file including checkbox state and fixes (what validation saw)."""
    return short_hash("\n".join(l.rstrip() for l in tasks.splitlines()).strip())


def git(*args, cwd=None):
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def git_info():
    gitdir = git("rev-parse", "--git-dir")
    if gitdir is None:
        return {"available": False, "repo": False}
    head = git("rev-parse", "--verify", "-q", "HEAD")  # None on an unborn branch (no commits yet)
    branch = git("branch", "--show-current") or "(detached)"
    dirty = bool(git("status", "--porcelain"))
    common = git("rev-parse", "--git-common-dir")
    return {"available": True, "repo": True, "head": head[:12] if head else None, "unborn": head is None,
            "branch": branch, "dirty": dirty,
            "on_main": branch in MAIN_BRANCHES,
            "in_worktree": bool(gitdir and common and Path(gitdir).resolve() != Path(common).resolve())}


def code_changed_since(commit, ignore_prefixes):
    """True if files outside ignore_prefixes changed between commit and the working tree."""
    if not commit:
        return None
    out = git("diff", "--name-only", commit)
    if out is None:
        return None
    untracked = git("ls-files", "--others", "--exclude-standard") or ""
    files = [f for f in (out + "\n" + untracked).splitlines() if f.strip()]
    return any(not any(f.startswith(p) for p in ignore_prefixes) for f in files)


def parse_tasks(text):
    phases, cur = [], None
    for line in text.splitlines():
        pm = PHASE_RE.match(line)
        if pm:
            cur = {"name": (pm.group(1) + (": " + pm.group(2).strip() if pm.group(2).strip() else "")).strip(),
                   "done": [], "open": [], "descoped": []}
            phases.append(cur)
            continue
        tm = TASK_RE.match(line)
        if tm:
            if cur is None:
                cur = {"name": "(unphased)", "done": [], "open": [], "descoped": []}
                phases.append(cur)
            box = tm.group(1).lower()
            cur["done" if box == "x" else "descoped" if box == "-" else "open"].append(tm.group(2))
            continue
    for p in phases:
        p.setdefault("descoped", [])
    phases = [p for p in phases if p["done"] or p["open"] or p["descoped"]]
    done = [t for p in phases for t in p["done"]]
    open_ = [t for p in phases for t in p["open"]]
    descoped = [t for p in phases for t in p["descoped"]]
    all_ids = done + open_ + descoped
    current = next((p for p in phases if p["open"]), None)
    return {
        "total": len(all_ids), "done": len(done), "remaining": len(open_), "descoped": len(descoped),
        "done_ids": done, "open_ids": open_, "descoped_ids": descoped,
        "descoped_outside_stretch": [t for p in phases if not re.search(r"stretch", p["name"], re.I)
                                     for t in p["descoped"]],
        "phases": [{"name": p["name"], "done": len(p["done"]), "descoped": len(p["descoped"]),
                    "total": len(p["done"]) + len(p["open"]) + len(p["descoped"])} for p in phases],
        "current_phase": {"name": current["name"], "open_tasks": current["open"]} if current else None,
        "duplicates": sorted({t for t in all_ids if all_ids.count(t) > 1}),
    }


# ---------------------------------------------------------------- existing code
def is_code(rel):
    """A source file or a project manifest (posix or Windows path)."""
    name = rel.replace("\\", "/").rsplit("/", 1)[-1].lower()
    return Path(name).suffix in CODE_EXT or any(fnmatch.fnmatch(name, m) for m in PROJECT_MARKERS)


def existing_code(root):
    """Source files and manifests outside the SDD root (posix paths, relative to the repo top or the cwd).

    With git: tracked and untracked files that are not ignored. Without git: a walk of the working
    directory that skips dependency, build and tool folders, so a project that is not under version
    control still counts as existing code."""
    pre = norm(root).rstrip("/") + "/"
    out = git("ls-files", "--cached", "--others", "--exclude-standard")
    if out is not None:
        files = out.splitlines()
    else:
        files, seen = [], 0
        for dirpath, dirs, names in os.walk("."):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
            for n in names:
                seen += 1
                files.append(norm(os.path.relpath(os.path.join(dirpath, n), ".")))
            if seen > WALK_LIMIT:
                break
    return [f for f in files if is_code(f) and not f.startswith(pre)]


def norm(path):
    """A path as forward-slash text with no leading './' (Windows backslashes become slashes)."""
    s = str(path).replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s


def section(text, title):
    """Body of the `## <title>` section (up to the next ## heading), or None."""
    m = re.search(r"^##\s*%s\b[^\n]*$(.*?)(?=^##\s|\Z)" % re.escape(title), text or "", re.I | re.M | re.S)
    return m.group(1) if m else None


def bullets(body):
    """Filled-in bullet items of a section: no template placeholders, no 'none'."""
    items = []
    for l in (body or "").splitlines():
        m = re.match(r"^\s*[-*]\s+(.+?)\s*$", l)
        if m and not PLACEHOLDER_RE.search(m.group(1)) and not re.match(r"^(none|n/a)\b", m.group(1), re.I):
            items.append(m.group(1))
    return items


def project_context(root):
    """Parsed <root>/project.md, or None. Keys: path, commands, protected (globs), rules."""
    path = Path(root) / PROJECT_FILE
    text = read(path)
    if text is None:
        return None
    cmds = {}
    for k in ("Test", "Lint", "Types", "Build"):
        m = re.search(r"^\s*[-*]?\s*\**%s\**\s*:\s*`([^`]+)`" % k, text, re.I | re.M)
        if m and "<" not in m.group(1):
            cmds[k.lower()] = m.group(1).strip()
    protected = [norm(g) for b in bullets(section(text, "Protected paths")) for g in re.findall(r"`([^`]+)`", b)[:1]]
    return {"path": path.as_posix(), "commands": cmds, "protected": protected,
            "rules": bullets(section(text, "Hard rules")), "text": text}


def is_protected(rel, globs):
    """The glob of `globs` that covers repo-relative path rel, or None. `dir/` covers the whole folder."""
    rel = norm(rel)
    for g in globs:
        if fnmatch.fnmatch(rel, g) or (g.endswith("/") and rel.startswith(g)) or rel.startswith(g.rstrip("/*") + "/"):
            return g
    return None


# ---------------------------------------------------------------- parallel lanes
FILES_RE = re.compile(r"^\s*-\s*\*\*Files:\*\*(.*)$", re.I)
CONSUMES_RE = re.compile(r"Consumes\b(.*?)(?:Produces\b|$)", re.I)


def task_info(text):
    """{task id: {phase, box, parallel, files, consumes}} in plan order (dicts keep insertion order)."""
    info, phase, cur = {}, "(unphased)", None
    for line in (text or "").splitlines():
        pm = PHASE_RE.match(line)
        if pm:
            phase, cur = (pm.group(1) + (": " + pm.group(2).strip() if pm.group(2).strip() else "")).strip(), None
            continue
        tm = TASK_RE.match(line)
        if tm:
            cur = info[tm.group(2)] = {"phase": phase, "box": tm.group(1).lower(),
                                       "parallel": bool(re.search(r"\[P\]", tm.group(3))),
                                       "files": [], "consumes": [], "has_files": False}
            continue
        if cur is None:
            continue
        fm = FILES_RE.match(line)
        if fm:
            cur["has_files"] = True
            cur["files"] += [norm(f) for f in re.findall(r"`([^`]+)`", fm.group(1)) if "<" not in f]
        if re.search(r"\*\*Interfaces:\*\*", line):
            for part in CONSUMES_RE.findall(line):
                cur["consumes"] += re.findall(r"\bT\d{3,}\b", part)
    return info


def _clash(a_id, a, b_id, b):
    """Why tasks a and b can't run in parallel, or None."""
    if not a["has_files"] or not b["has_files"]:
        return None  # reported once per task, below
    shared = sorted(set(a["files"]) & set(b["files"]))
    if shared:
        return "[P] tasks %s and %s both touch %s: they can't run in parallel." % (a_id, b_id, ", ".join(shared))
    if a_id in b["consumes"] or b_id in a["consumes"]:
        x, y = (b_id, a_id) if a_id in b["consumes"] else (a_id, b_id)
        return "[P] task %s consumes %s from the same parallel run: it must wait for it." % (x, y)
    return None


def _runs(ids, info):
    """Maximal runs of consecutive [P] tasks of one phase (a non-[P] task ends a run)."""
    runs, cur, phase = [], [], None
    for t in ids:
        if not info[t]["parallel"] or info[t]["phase"] != phase:
            if len(cur) > 1:
                runs.append(cur)
            cur, phase = [], info[t]["phase"]
        if info[t]["parallel"]:
            cur.append(t)
    if len(cur) > 1:
        runs.append(cur)
    return runs


def parallel_plan(text, done=()):
    """Plan-level [P] problems, and the safe execution steps for the first phase with open tasks:
    [{"run": T}, {"parallel": [T, T]}, ...] in plan order."""
    info = task_info(text)
    conflicts = ["[P] task %s declares no **Files:**, so its parallel safety can't be checked." % t
                 for t, i in info.items() if i["parallel"] and not i["has_files"]]
    for run in _runs(list(info), info):
        for n, a in enumerate(run):
            for b in run[n + 1:]:
                c = _clash(a, info[a], b, info[b])
                if c:
                    conflicts.append(c)
    open_ids = [t for t, i in info.items() if i["box"] == " " and t not in set(done)]
    phase = info[open_ids[0]]["phase"] if open_ids else None
    current = [t for t in open_ids if info[t]["phase"] == phase]

    def ok(t, batch):
        return info[t]["has_files"] and all(_clash(t, info[t], u, info[u]) is None for u in batch)

    steps, pending = [], []

    def flush():
        batches = []
        for t in pending:
            target = next((b for b in batches if ok(t, b)), None)
            if target is None:
                batches.append([t])
            else:
                target.append(t)
        steps.extend({"parallel": b} if len(b) > 1 else {"run": b[0]} for b in batches)
        del pending[:]

    prev = None
    for t in current:
        adjacent = prev is not None and list(info).index(t) == list(info).index(prev) + 1
        if not info[t]["parallel"] or (pending and not adjacent):
            flush()
        if info[t]["parallel"]:
            pending.append(t)
        else:
            steps.append({"run": t})
        prev = t
    flush()
    return {"phase": phase, "steps": steps, "conflicts": conflicts, "tasks": info}


def lane_info(cwd=None):
    """The lane marker when cwd is inside a parallel-lane worktree made by `sdd-task.py fork`, else None."""
    gd = git("rev-parse", "--absolute-git-dir", cwd=cwd)
    if not gd:
        return None
    try:
        return json.loads((Path(gd) / LANE_MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def work_root(cwd=None):
    """The .sdd scratch folder: the orchestrator checkout's, even from inside a lane worktree."""
    lane = lane_info(cwd)
    return Path(lane["home"]) / ".sdd" if lane else Path(".sdd")


def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def loop_state(work):
    """Fix-loop counters of one task (.sdd/<feature>/<task>/loop.json), with its current cap."""
    d = read_json(Path(work) / "loop.json") or {}
    d.setdefault("failed", 0)
    d.setdefault("rounds", 0)
    d.setdefault("escalated", None)
    d.setdefault("extensions", 0)
    d["cap"] = LOOP_CAP * (1 + (1 if d["escalated"] else 0) + d["extensions"])
    d["spent"] = d["failed"] >= d["cap"] or d["rounds"] >= d["cap"]
    d["final"] = d["spent"] and bool(d["escalated"])  # nothing left but the user
    return d


def parse_ledger(text):
    if not text:
        return {"completed": [], "descoped": [], "rulings": 0, "deferred": 0}
    return {
        "completed": re.findall(r"^\s*-?\s*Task\s+(T\d{3,}):\s*complete", text, re.M | re.I),
        "descoped": re.findall(r"^\s*-?\s*Descoped:\s*(T\d{3,})\b", text, re.M | re.I),
        "rulings": len(re.findall(r"^\s*-?\s*Ruling:", text, re.M | re.I)),
        "deferred": len(re.findall(r"^\s*-?\s*Deferred:", text, re.M | re.I)),
    }


def parse_duration(v):
    """'4h', '90m', '2h30m', '1.5h' -> minutes (int), else None."""
    if not v:
        return None
    m = re.fullmatch(r"\s*(?:(\d+(?:\.\d+)?)\s*h)?\s*(?:(\d+)\s*m(?:in)?)?\s*", v, re.I)
    if not m or not (m.group(1) or m.group(2)):
        return None
    return int(round(float(m.group(1) or 0) * 60 + int(m.group(2) or 0)))


def parse_time(v):
    if not v:
        return None
    try:
        t = dt.datetime.fromisoformat(v.strip().upper().replace("Z", "").replace(" ", "T"))
        return t.replace(tzinfo=None)
    except ValueError:
        return None


def now():
    return parse_time(os.environ.get("SDD_NOW", "")) or dt.datetime.now()


def timebox(spec, stage):
    budget = parse_duration(field(spec, "Timebox"))
    if not budget:
        return None
    started = parse_time(field(spec, "Started"))
    tb = {"budget_min": budget, "started": started.isoformat(timespec="minutes") if started else None,
          "elapsed_min": None, "remaining_min": None,
          "stage_ends_at_min": int(budget * TIMEBOX_SHARE.get(stage, 1.0))}
    if started:
        el = int((now() - started).total_seconds() // 60)
        tb.update(elapsed_min=el, remaining_min=budget - el)
    return tb


def load_approvals(feature):
    """{(kind, hash)} the user approved for feature, or None when no approval log exists."""
    text = read(work_root() / "approvals.jsonl")
    if text is None:
        return None
    got = set()
    for line in text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("feature") == feature:
            got.add((str(e.get("kind")), str(e.get("hash")).lower()))
    return got


def features(root: Path):
    if not root.is_dir():
        return []
    feats = [d for d in root.iterdir() if d.is_dir() and not d.name.startswith((".", "_"))]

    def latest(d):
        return max([f.stat().st_mtime for f in d.iterdir() if f.is_file()] + [d.stat().st_mtime])
    return [d.name for d in sorted(feats, key=latest, reverse=True)]


# ---------------------------------------------------------------- assessment
def assess(root: Path, feature):
    feats = features(root)
    name = feature or (feats[0] if feats else None)
    g = git_info()
    out = {"feature": name, "root": str(root), "other_features": [f for f in feats if f != name],
           "stage": None, "status": None, "gate": None, "next_action": None,
           "read": [], "warnings": [], "task_progress": None, "ledger": None,
           "handoff": None, "hashes": {}, "git": g, "artifacts": {}, "profile": None, "timebox": None,
           "approvals": {"enforced": False}, "project": None, "baseline": None}
    spec = None
    ctx = project_context(root)
    code = existing_code(root)
    impact = [False]  # set once spec.md is read; reported while the spec is still being written
    out["project"] = {"context": ctx["path"] if ctx else None, "existing_code": bool(code),
                      "protected": ctx["protected"] if ctx else [], "commands": ctx["commands"] if ctx else {}}

    def finish(stage, status, action, read=(), gate=None):
        out.update(stage=stage, status=status, next_action=action, gate=gate,
                   read=["stages/%s" % {"spec": "1-spec-generation.md", "tasks": "2-task-list-and-audit.md",
                                       "implement": "3-implementation.md", "validate": "4-validation.md",
                                       "done": "4-validation.md"}[stage]] + list(read))
        if impact[0] and stage == "spec":
            out["warnings"].append("spec.md has no filled-in '## Impact' section, but this change lands in existing "
                                   "code: say what it touches, what depends on it, and what must not break (AC-R "
                                   "criteria).")
        if ctx:
            out["read"].append(ctx["path"])
        elif code and stage in ("spec", "tasks"):
            out["warnings"].append("This repository has code but no %s/%s: map the project first "
                                   "(stages/1-spec-generation.md, 'Map the project')." % (root.as_posix(), PROJECT_FILE))
        elif code and stage == "done":
            out["warnings"].append("The project has code now but no %s/%s. Write it while this feature is fresh "
                                   "(templates/project.md): the next feature lands in existing code and needs it."
                                   % (root.as_posix(), PROJECT_FILE))
        h = out["handoff"]
        if h:
            if h["to"] and h["to"] != stage and not (stage == "done" and h["to"] in ("done", "finish")):
                out["warnings"].append("handoff.md addresses '%s' but artifacts say '%s': trust the artifacts "
                                       "and mention the mismatch to the user." % (h["to"], stage))
            if h["open_questions"]:
                out["warnings"].append("handoff.md lists open questions: put them to the user before acting.")
        elif out["artifacts"].get("spec.md") and stage != "spec":
            out["warnings"].append("No handoff.md: the previous stage did not hand off. Rebuild context from artifacts.")
        if stage == "implement" and g.get("on_main"):
            out["warnings"].append("On branch '%s'. Never implement on a main branch without explicit consent: "
                                   "see disciplines/workspace-isolation.md." % g["branch"])
        if not g.get("repo"):
            out["warnings"].append("Not a git repository. Before the first commit, ask the user to initialise one "
                                   "(disciplines/workspace-isolation.md, 'New project')." +
                                   (" Without git, the baseline and pins cannot prove the existing code was untouched "
                                    "when they ran, and there is no base to diff or roll back to." if code else ""))
        elif g.get("unborn"):
            out["warnings"].append("The repository has no commits yet. Make the initial commit (.gitignore with "
                                   ".sdd/ and .worktrees/) before branching (disciplines/workspace-isolation.md).")
        if out["profile"] == "prototype" and "profiles/prototype.md" not in out["read"]:
            out["read"].append("profiles/prototype.md")
        tb = out["timebox"] = timebox(spec, stage) if spec else None
        if out["profile"] == "prototype" and spec and not tb:
            out["warnings"].append("Prototype profile without a valid 'Timebox:' (e.g. 4h) in spec.md.")
        if tb and tb["started"] is None:
            out["warnings"].append("Timebox set but no valid 'Started:' time in spec.md (e.g. 2026-12-14T09:00).")
        elif tb and stage != "done":
            if tb["remaining_min"] <= 0:
                out["warnings"].append("Time box spent (%d of %d min). Stop building: validate what exists and "
                                       "descope the rest (profiles/prototype.md)." % (tb["elapsed_min"], tb["budget_min"]))
            elif tb["elapsed_min"] > tb["stage_ends_at_min"]:
                out["warnings"].append("Behind the time box: the %s stage should end by minute %d, now at %d. "
                                       "Cut scope per profiles/prototype.md." % (stage, tb["stage_ends_at_min"],
                                                                                 tb["elapsed_min"]))
        return out

    unmapped = bool(code) and not ctx
    if not name:
        return finish("spec", "no_feature", "Ask the user what to build and pick a short kebab-case feature "
                      "name, then run Stage 1.%s" % (" Map the existing code into %s/%s first."
                                                     % (root.as_posix(), PROJECT_FILE) if unmapped else ""))
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", name):
        out["warnings"].append("Feature name should be kebab-case ([a-z0-9-]).")

    d = root / name
    files = {n: read(d / n) for n in ("spec.md", "tasks.md", "audit.md", "progress.md", "validation.md", "handoff.md")}
    out["artifacts"] = {n: t is not None for n, t in files.items()}
    spec, tasks, audit, ledger_t, val, hand = (files[n] for n in
        ("spec.md", "tasks.md", "audit.md", "progress.md", "validation.md", "handoff.md"))
    appr = load_approvals(name)
    out["approvals"]["enforced"] = appr is not None

    if hand is not None:
        oq = re.search(r"^##\s*Open questions\s*$(.*?)(?=^##\s|\Z)", hand, re.I | re.M | re.S)
        oq_items = [l for l in (oq.group(1).splitlines() if oq else [])
                    if re.match(r"^\s*[-*]\s+\S", l) and not re.match(r"^\s*[-*]\s+(none|n/a)\b", l, re.I)]
        out["handoff"] = {"from": field(hand, "From"), "to": field(hand, "To"), "open_questions": len(oq_items)}

    # ---- Stage 1: spec
    if spec is None:
        return finish("spec", "missing", "Run Stage 1: %sbrainstorm with the user, then write %s/spec.md."
                      % ("map the existing code into %s/%s (templates/project.md), then " % (root.as_posix(), PROJECT_FILE)
                         if unmapped else "", d))
    sh = spec_hash(spec)
    out["hashes"]["spec"] = sh
    out["profile"] = field(spec, "Profile") or "standard"
    if out["profile"] not in ("standard", "prototype"):
        out["warnings"].append("Unknown Profile '%s' in spec.md; treating it as standard." % out["profile"])
        out["profile"] = "standard"

    val_verdict, val_route = field(val, "Verdict"), field(val, "Route")
    if val_verdict == "fail" and val_route == "spec" and field(val, "Spec-Hash") == sh:
        return finish("spec", "revision_requested",
                      "Validation found requirement gaps. Revise spec.md per validation.md and get re-approval.",
                      read=["validation.md"], gate="user must re-approve spec")

    impact[0] = bool(code) and not bullets(section(spec, "Impact")) and out["profile"] == "standard"
    clar = len(re.findall(r"\[NEEDS CLARIFICATION", spec, re.I))
    if clar:
        out["warnings"].append("%d unresolved [NEEDS CLARIFICATION] marker(s) in spec.md." % clar)
    if field(spec, "Status") != "approved" or clar:
        return finish("spec", "draft", "Resolve open questions, run the spec review, then ask the user to approve. "
                      "Only the user approves (Status: approved + Approved-Hash).", gate="user approves spec")
    approved = field(spec, "Approved-Hash")
    if approved is None:
        return finish("spec", "approval_unstamped",
                      "spec.md says approved but has no Approved-Hash. If the user explicitly approved THIS text, "
                      "copy Spec-Hash from --stamp into 'Approved-Hash:'. Otherwise set Status: draft and ask.",
                      gate="user approves spec")
    if approved != sh:
        return finish("spec", "approval_stale",
                      "spec.md changed after it was approved (Approved-Hash mismatch). Set Status: draft, show the "
                      "user what changed, and get explicit re-approval before planning.",
                      gate="user re-approves spec")
    if appr is not None and ("spec", sh) not in appr:
        return finish("spec", "approval_unlogged",
                      "Approved-Hash matches the spec, but .sdd/approvals.jsonl has no approval of this text in the "
                      "user's own words (the SDD hook records it). Set Status: draft, show the user the spec, and ask "
                      "them to approve it in chat.", gate="user approves spec")

    # ---- Stage 2: tasks & audit
    if tasks is None:
        return finish("tasks", "missing", "Run Stage 2 part A: write tasks.md from the approved spec.")
    prog = parse_tasks(tasks)
    out["task_progress"] = prog
    ph = plan_hash(tasks)
    out["hashes"].update(plan=ph, tasks_state=state_hash(tasks))
    if prog["duplicates"]:
        out["warnings"].append("Duplicate task ids: %s." % ", ".join(prog["duplicates"]))
    for c in parallel_plan(tasks)["conflicts"]:
        out["warnings"].append(c + " Fix the plan's [P] marks or Files (stages/2-task-list-and-audit.md).")
    if prog["total"] == 0:
        return finish("tasks", "empty", "tasks.md has no parseable tasks ('- [ ] **T001: ...**'). Rewrite it.")
    if field(tasks, "Spec-Hash") is None:
        return finish("tasks", "unstamped", "Stamp Spec-Hash into tasks.md (assess-sdd-state.py --stamp), "
                      "finish the self-review, then audit.")
    if field(tasks, "Spec-Hash") != sh:
        return finish("tasks", "drift", "spec.md changed since tasks.md was written (Spec-Hash mismatch). "
                      "Reconcile tasks.md with the spec, re-stamp Spec-Hash, then re-audit.")
    if audit is None:
        return finish("tasks", "audit_pending", "Run Stage 2 part B: dispatch the plan auditor and write audit.md.")
    if field(audit, "Tasks-Hash") != ph or field(audit, "Spec-Hash") != sh:
        return finish("tasks", "audit_stale", "The plan or spec changed after the audit. Re-audit.")
    if field(audit, "Verdict") != "pass":
        return finish("tasks", "audit_failed", "Audit verdict is not PASS. Fix tasks.md (or route to spec), re-audit.")
    mode = field(tasks, "Mode")
    if mode not in ("subagent", "inline"):
        return finish("tasks", "awaiting_approval", "Present the audited plan and ask the user to approve it and "
                      "choose Mode: subagent or inline. Record their choice in tasks.md.",
                      gate="user approves plan and picks mode")
    if appr is not None and ("plan", ph) not in appr:
        return finish("tasks", "plan_approval_unlogged",
                      "Mode is set, but .sdd/approvals.jsonl has no approval of this plan (Tasks-Hash %s) in the user's "
                      "own words. Present the audited plan and ask the user to approve it in chat." % ph,
                      gate="user approves plan and picks mode")

    # ---- Stage 3: implement
    led = parse_ledger(ledger_t)
    out["ledger"] = led
    unbacked = [t for t in prog["done_ids"] if t not in led["completed"]]
    if unbacked:
        out["warnings"].append("Checked without ledger evidence: %s. Re-verify these and record them in "
                               "progress.md, or uncheck them." % ", ".join(unbacked))
    stray = [t for t in led["completed"] if t in prog["open_ids"]]
    if stray:
        out["warnings"].append("Ledger says complete but unchecked in tasks.md: %s." % ", ".join(stray))
    unlogged = [t for t in prog["descoped_ids"] if t not in led["descoped"]]
    if unlogged:
        out["warnings"].append("Descoped without a ledger line: %s. Use sdd-task.py descope." % ", ".join(unlogged))
    if prog["descoped_outside_stretch"]:
        out["warnings"].append("Descoped outside a '(stretch)' phase: %s. Must-have scope needs the user's OK."
                               % ", ".join(prog["descoped_outside_stretch"]))
    wr = work_root() / name
    bl = out["baseline"] = read_json(wr / "baseline.json")
    begun = any((wr / t / "base").exists() for t in prog["open_ids"] + prog["done_ids"]) or bool(led["completed"])
    if bl and bl.get("status") == "red" and prog["remaining"]:
        return finish("implement", "baseline_red",
                      "The test suite fails before any change (`%s` → exit %s — %s). Stop and show the user. Build "
                      "on it only if they agree: `sdd-task.py baseline %s --accept-red --reason \"<their words>\"`. "
                      "Otherwise they fix the code base first." % (bl.get("test"), bl.get("exit"), bl.get("last"), name),
                      gate="user decides whether to build on a red baseline")
    lanes = {}
    for t in prog["open_ids"] + prog["done_ids"]:
        lane = read_json(wr / t / "lane.json")
        if lane and lane.get("status") == "forked":
            lanes[t] = lane
    out["lanes"] = lanes
    if lanes:
        out["warnings"].append("Parallel lanes not joined yet: %s. Review each lane, then `sdd-task.py join %s`."
                               % (", ".join("%s (%s)" % (t, l.get("path")) for t, l in lanes.items()), name))
    for t in prog["open_ids"]:
        ls = loop_state(wr / t)
        what = "%d failed runs" % ls["failed"] if ls["failed"] >= ls["cap"] else "%d review rounds" % ls["rounds"]
        if ls["final"] or (ls["spent"] and mode == "inline"):
            how = ("after escalating to %s" % ls["escalated"].get("model") if ls["escalated"]
                   else "inline mode has no implementer to escalate")
            return finish("implement", "stuck",
                          "%s spent its loop budget (%s, %s). Stop: report to the user what was "
                          "tried, your hypothesis, and the options (re-plan the task, route to spec, or extend the "
                          "budget with `sdd-task.py unblock`). disciplines/systematic-debugging.md."
                          % (t, what, how),
                          read=["disciplines/systematic-debugging.md"], gate="user decides how %s proceeds" % t)
        if ls["spent"]:
            out["warnings"].append("%s spent its loop budget (%s). Escalate the model once with `sdd-task.py "
                                   "escalate`, or stop and report to the user." % (t, what))
    if prog["remaining"]:
        cp = prog["current_phase"]
        prompts = ["prompts/implementer.md", "prompts/task-reviewer.md"] if mode == "subagent" else []
        scope = ("Run every remaining phase in this invocation (prototype profile)."
                 if out["profile"] == "prototype" else "Finish this phase, then hand off.")
        if not bl and not begun and code:
            scope = ("First record the baseline on the untouched code: `sdd-task.py baseline %s` (runs project.md's "
                     "Test command, or pass --test). " % name) + scope
        return finish("implement", "in_progress",
                      "Mode %s. Implement %s: open tasks %s. %s"
                      % (mode, cp["name"], ", ".join(cp["open_tasks"]), scope),
                      read=["disciplines/test-driven-development.md", "disciplines/verification-before-completion.md",
                            "protocols/ledger-and-rulings.md"] + prompts)

    # ---- Stage 4: validate
    if val is None:
        return finish("validate", "pending", "All tasks done. Run Stage 4: verification, final review, acceptance "
                      "evidence matrix, then write validation.md.", read=["prompts/final-reviewer.md"])
    stale = []
    if field(val, "Tasks-State") != out["hashes"]["tasks_state"]:
        stale.append("tasks.md changed")
    if field(val, "Spec-Hash") != sh:
        stale.append("spec changed")
    changed = code_changed_since(field(val, "Commit"), [str(d).rstrip("/") + "/", ".sdd/",
                                                        (root / PROJECT_FILE).as_posix()]) if g["available"] else None
    if changed:
        stale.append("code changed since validated commit")
    if stale:
        return finish("validate", "stale", "Validation is out of date (%s). Re-validate." % "; ".join(stale),
                      read=["prompts/final-reviewer.md"])
    if val_verdict == "pass":
        integ = field(val, "Integration")
        if integ in ("merged", "pr", "kept", "discarded"):
            return finish("done", "done", "Feature complete (integration: %s). Summarize rulings and deferred items." % integ)
        return finish("done", "finish_pending", "Validation PASSED. Present the finishing menu (merge / PR / keep) "
                      "and record the choice as Integration: in validation.md.",
                      read=["disciplines/finishing-the-branch.md"], gate="user picks integration option")
    return finish("implement", "fixes_needed", "Validation FAILED (route: implement) but no open fix tasks exist. "
                  "Add FIX tasks under '## Fixes' in tasks.md from validation.md, then implement them.",
                  read=["validation.md"])


# ---------------------------------------------------------------- output
def render_text(r):
    L = ["feature : %s" % r["feature"],
         "stage   : %s (%s)%s" % (r["stage"], r["status"], "  [GATE: %s]" % r["gate"] if r["gate"] else ""),
         "next    : %s" % r["next_action"], "read    : %s" % ", ".join(r["read"])]
    tp = r["task_progress"]
    if r.get("profile") and r["profile"] != "standard":
        L.append("profile : %s" % r["profile"])
    tb = r.get("timebox")
    if tb:
        L.append("timebox : %s min budget, %s elapsed, %s remaining; this stage ends by minute %d"
                 % (tb["budget_min"], tb["elapsed_min"], tb["remaining_min"], tb["stage_ends_at_min"]))
    if tp:
        L.append("tasks   : %d/%d done%s" % (tp["done"], tp["total"],
                                             ", %d descoped" % tp["descoped"] if tp["descoped"] else ""))
        L += ["  %-28s %d/%d" % (p["name"][:28], p["done"], p["total"]) for p in tp["phases"]]
    if r["ledger"]:
        L.append("ledger  : %d rulings, %d deferred" % (r["ledger"]["rulings"], r["ledger"]["deferred"]))
    g = r["git"]
    if g.get("available"):
        L.append("git     : %s @ %s%s%s" % (g["branch"], g["head"][:7] if g["head"] else "(no commits)",
                                            " (dirty)" if g["dirty"] else "",
                                            " (worktree)" if g["in_worktree"] else ""))
    p = r.get("project") or {}
    if p.get("context") or p.get("existing_code"):
        L.append("project : %s%s" % (p.get("context") or "(no project.md)",
                                     "; protected: %s" % ", ".join(p["protected"]) if p.get("protected") else ""))
    bl = r.get("baseline")
    if bl:
        L.append("baseline: %s%s" % (bl.get("status"), " at %s (`%s` → exit %s)" % (str(bl.get("head"))[:7], bl.get("test"),
                                                                              bl.get("exit")) if bl.get("test") else ""))
    if r.get("lanes"):
        L.append("lanes   : %s" % ", ".join("%s → %s" % (t, l.get("path")) for t, l in r["lanes"].items()))
    L += ["warning : %s" % w for w in r["warnings"]]
    if r["other_features"]:
        L.append("others  : %s" % ", ".join(r["other_features"]))
    return "\n".join(L)


def main(argv):
    ap = argparse.ArgumentParser(description="Assess spec-driven-development state (read-only).")
    ap.add_argument("--root", default="docs/sdd", help="folder holding <feature>/ dirs (default docs/sdd)")
    ap.add_argument("--feature", help="feature folder (default: most recently modified)")
    ap.add_argument("--format", choices=["json", "text"], default="json")
    ap.add_argument("--stamp", action="store_true", help="print values to stamp into artifacts")
    ap.add_argument("--list", action="store_true", help="list features with their stage")
    a = ap.parse_args(argv)
    if a.feature and ("/" in a.feature or "\\" in a.feature or a.feature in (".", "..")):
        print("error: --feature must be a plain folder name", file=sys.stderr)
        return 2
    root = Path(a.root)
    if a.list:
        rows = [assess(root, f) for f in features(root)]
        data = [{"feature": r["feature"], "stage": r["stage"], "status": r["status"]} for r in rows]
        print(json.dumps(data, indent=2) if a.format == "json" else
              "\n".join("%-30s %-10s %s" % (x["feature"], x["stage"], x["status"]) for x in data) or "(no features)")
        return 0
    r = assess(root, a.feature)
    if a.stamp:
        s = {"Spec-Hash": r["hashes"].get("spec"), "Tasks-Hash": r["hashes"].get("plan"),
             "Tasks-State": r["hashes"].get("tasks_state"), "Commit": r["git"].get("head"),
             "Now": now().isoformat(timespec="minutes")}
        print(json.dumps(s, indent=2) if a.format == "json" else
              "\n".join("%s: %s" % (k, v) for k, v in s.items() if v))
        return 0
    print(render_text(r) if a.format == "text" else json.dumps(r, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
