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

Increments: a `## Release: <name>` line in tasks.md is a cut-line. The phases above it form an increment
(the first one is usually the MVP) that is validated into validation-<name>.md and shipped (Integration:
merged | pr | kept) before work moves past the line. Fixes for it go in `## Fixes: <name>` above the line.
The last increment is validated into validation.md as before, for the whole feature.

Roadmap: <root>/roadmap.md lists features in priority order under `## Release: <name>` headings, with
`(after: other-feature)` for order. It is approved like a spec (Status, Approved-Hash = Roadmap-Hash).
New roadmap features wait for that approval; once the latest feature is done, the next roadmap feature
becomes the default, and release progress is reported.

Discovery: <root>/discovery.md is a new product's problem, users, value, NFRs and risks (stages/0-discovery.md).
It is approved like a spec (Status, Approved-Hash = Discovery-Hash); while it exists and is not approved, no new
feature (and no roadmap feature) starts.

Decisions: <root>/adr/NNNN-<title>.md are architecture decision records (stack, data store, hosting, identity,
integration style): options weighed, the decision, its consequences. The user accepts each one (Status: accepted,
Approved-Hash = its hash from --stamp). A spec that cites `ADR-NNNN` cannot be planned or built until every ADR it
cites is accepted; editing an accepted ADR needs fresh acceptance; a superseded one is replaced by citing the new one.

Existing code: <root>/project.md is the project context every stage reads (architecture,
conventions, commands, protected paths, hard rules); a repository that has code but no project.md
is mapped first. Before a feature's first task, `sdd-task.py baseline` records the test suite's
result on the untouched code (.sdd/<feature>/baseline.json); a red baseline is a gate.
A spec with `Artifact-Dir: <folder>` builds only in that folder: code outside it is reference
material (no project map, no baseline for it).

Reusable artifacts: a spec with a `## Reuse` section (a tool, CLI, skill, plugin or API that others
install and run) names a held-out target, the one run command and a cost budget, and carries AC-U
criteria (runs unchanged on the held-out target, cold start from the README, cost report). assess
warns while the spec, the plan or validation leaves one of them out.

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
# `## Release: <name>` in tasks.md is a release cut-line: the phases above it (back to the previous cut-line)
# form one increment that is validated and shipped before work goes on. In roadmap.md it groups features.
RELEASE_RE = re.compile(r"^##\s+Release\b[:\s\-—]*(.*?)\s*$", re.IGNORECASE)
CLARIFY_RE = re.compile(r"\[NEEDS CLARIFICATION", re.I)
CROSS_FILE = "cross-cutting.md"  # <root>/cross-cutting.md: the standard per cross-cutting concern
NFR_REF = re.compile(r"\bNFR-\d+\b")
ACN_REF = re.compile(r"\bAC-N\d+\b")
ACU_REF = re.compile(r"\bAC-U\d+\b")  # reuse criteria of an artifact others run (spec.md "## Reuse")
# `Artifact-Dir: artifact/` in spec.md: the build goes in that folder; code outside it is read, never changed.
ARTIFACT_RE = re.compile(r"^\s*(?:[-*]\s+)?\**Artifact-Dir\**\s*:\s*`?([^`\s<>]+)`?\s*$", re.I | re.M)
REUSE_KEYS = ("Held-out target", "Run", "Cost", "Forms")
DISCOVERY_FILE = "discovery.md"  # <root>/discovery.md: problem, users, value, NFRs, risks (templates/discovery.md)
ROADMAP_FILE = "roadmap.md"  # <root>/roadmap.md: features in priority order, grouped into releases
ROADMAP_ITEM = re.compile(r"^\s*[-*]\s+(?:\[[ xX]\]\s+)?\**`?([a-z0-9][a-z0-9._-]{0,63})`?\**\s*(?:[—–:-]+\s*(.*))?$")
INCREMENT_SHIPPED = ("merged", "pr", "kept")
PLACEHOLDER_RE = re.compile(r"<[^<>\n]{2,60}>")
MAIN_BRANCHES = {"main", "master", "trunk", "develop"}
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
LOOP_CAP = 3  # failed `done` runs, or review fix rounds, per tier (stages/3-implementation.md)
LANE_MARKER = "sdd-lane.json"  # in a lane worktree's private git dir (written by `sdd-task.py fork`)
PROJECT_FILE = "project.md"  # <root>/project.md: the project context (templates/project.md)
ADR_DIR = "adr"  # <root>/adr/NNNN-<title>.md: architecture decision records (templates/adr.md)
ADR_FILE = re.compile(r"^(\d{4})-[\w.-]+\.md$")
ADR_REF = re.compile(r"\bADR-(\d{4})\b")
ADR_CLOSED = ("superseded", "deprecated", "rejected")  # history: kept, never cited by new work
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
    and every ## Fixes section (the one at the end, and `## Fixes: <release>` above a cut-line)."""
    keep, skip = [], False
    for line in tasks.splitlines():
        if re.match(r"^##\s", line):
            skip = bool(FIXES_RE.match(line))
        if not skip:
            keep.append(line)
    planned = "\n".join(keep)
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


def release_slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "release"


def parse_tasks(text):
    phases, cur = [], None
    releases, pending = [], []  # pending: (id, box) of the tasks since the last cut-line
    for line in text.splitlines():
        rm = RELEASE_RE.match(line)
        if rm:
            name = rm.group(1).strip().strip("`*") or "Release %d" % (len(releases) + 1)
            releases.append({"name": name, "tasks": pending})
            pending, cur = [], None
            continue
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
            pending.append((tm.group(2), box))
            continue
    for p in phases:
        p.setdefault("descoped", [])
    phases = [p for p in phases if p["done"] or p["open"] or p["descoped"]]
    done = [t for p in phases for t in p["done"]]
    open_ = [t for p in phases for t in p["open"]]
    descoped = [t for p in phases for t in p["descoped"]]
    all_ids = done + open_ + descoped
    current = next((p for p in phases if p["open"]), None)
    final_name = None
    if releases and not pending:
        final_name = releases.pop()["name"]  # a cut-line with nothing after it only names the whole feature
    cuts = [r for r in releases if r["tasks"]]
    for r in cuts:
        r.update(slug=release_slug(r["name"]), file="validation-%s.md" % release_slug(r["name"]),
                 open=[t for t, b in r["tasks"] if b == " "], done=[t for t, b in r["tasks"] if b == "x"],
                 descoped=[t for t, b in r["tasks"] if b == "-"])
        r["tasks"] = [t for t, _ in r["tasks"]]
    return {
        "releases": cuts, "final_release": final_name,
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


def existing_code(root, within=None):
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
    return [f for f in files if is_code(f) and not f.startswith(pre) and (not within or f.startswith(within))]


def artifact_dir(spec):
    """The folder a spec's `Artifact-Dir:` names (posix, with a trailing slash), or None."""
    m = ARTIFACT_RE.search(spec or "")
    d = norm(m.group(1)).strip("/") if m else ""
    return d + "/" if d and d != "." else None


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
    feats = [d for d in root.iterdir() if d.is_dir() and not d.name.startswith((".", "_")) and d.name != ADR_DIR]

    def latest(d):
        return max([f.stat().st_mtime for f in d.iterdir() if f.is_file()] + [d.stat().st_mtime])
    return [d.name for d in sorted(feats, key=latest, reverse=True)]


# ---------------------------------------------------------------- decisions (ADRs)
def parse_adrs(root):
    """{"ADR-0001": {...}} for every <root>/adr/NNNN-<title>.md, with its acceptance state:
    accepted | proposed | approval_unstamped | approval_stale | approval_unlogged | superseded | deprecated | rejected."""
    d = root / ADR_DIR
    if not d.is_dir():
        return {}
    appr = load_approvals("_adr")
    out = {}
    for f in sorted(d.iterdir()):
        m = ADR_FILE.match(f.name)
        text = read(f) if m and f.is_file() else None
        if text is None:
            continue
        status = field(text, "Status") or "proposed"
        h, ah = spec_hash(text), field(text, "Approved-Hash")
        title = re.search(r"^#\s+(.+?)\s*$", text, re.M)
        word = status.split()[0].strip(".,:;") if status.split() else "proposed"
        if word in ADR_CLOSED:
            state = word
        elif word != "accepted":
            state = "proposed"
        elif ah is None:
            state = "approval_unstamped"
        elif ah != h:
            state = "approval_stale"
        elif appr is not None and ("adr", h) not in appr:
            state = "approval_unlogged"
        else:
            state = "accepted"
        sup = re.search(r"superseded\s+by\s+(ADR-\d{4})", status, re.I)
        out["ADR-" + m.group(1)] = {"id": "ADR-" + m.group(1), "file": f.as_posix(), "hash": h,
                                    "title": title.group(1) if title else f.stem, "state": state,
                                    "superseded_by": sup.group(1).upper() if sup else None}
    return out


def adr_refs(text):
    return sorted({"ADR-" + n for n in ADR_REF.findall(text or "")})


# ---------------------------------------------------------------- roadmap
def parse_roadmap(root):
    """<root>/roadmap.md: `## Release: <name>` headings, each listing `- feature-name — summary (after: other)`
    bullets in priority order. None when there is no roadmap."""
    p = root / ROADMAP_FILE
    text = read(p)
    if text is None:
        return None
    releases, cur = [], None
    for line in text.splitlines():
        m = RELEASE_RE.match(line)
        if m:
            cur = {"name": m.group(1).strip().strip("`*") or "Release %d" % (len(releases) + 1), "features": []}
            releases.append(cur)
            continue
        if re.match(r"^##\s", line):
            cur = None
            continue
        im = ROADMAP_ITEM.match(line)
        if im and cur is not None:
            rest = (im.group(2) or "").strip()
            dep = re.search(r"\((?:after|depends(?:\s+on)?)\s*:?\s*([^)]*)\)", rest, re.I)
            after = [x.strip().strip("`*") for x in dep.group(1).split(",")] if dep else []
            sv = re.search(r"\(\s*serves\s*:?\s*([^)]*)\)", rest, re.I)
            serves = re.findall(r"\b[JM]\d+\b", sv.group(1).upper()) if sv else []
            cur["features"].append({"name": im.group(1), "summary": rest, "after": [a for a in after if a],
                                    "serves": serves, "skeleton": bool(re.search(r"\(\s*skeleton\s*\)", rest, re.I))})
    return {"path": p.as_posix(), "status": field(text, "Status") or "draft", "hash": spec_hash(text),
            "approved_hash": field(text, "Approved-Hash"), "releases": releases}


def doc_approval(doc, kind):
    """approved | draft | approval_unstamped | approval_stale | approval_unlogged (same rules as a spec) for a
    root-level document (roadmap, discovery), whose approvals are logged under feature `_<kind>`."""
    if doc["status"] != "approved":
        return "draft"
    if doc["approved_hash"] is None:
        return "approval_unstamped"
    if doc["approved_hash"] != doc["hash"]:
        return "approval_stale"
    appr = load_approvals("_" + kind)
    if appr is not None and (kind, doc["hash"]) not in appr:
        return "approval_unlogged"
    return "approved"


def roadmap_approval(rm):
    return doc_approval(rm, "roadmap")


# ---------------------------------------------------------------- discovery
def parse_discovery(root):
    """<root>/discovery.md, or None when there is none."""
    p = root / DISCOVERY_FILE
    text = read(p)
    if text is None:
        return None
    journeys, core = [], []
    for line in (section(text, "User journeys") or "").splitlines():
        m = re.match(r"^\s*[-*]\s+\**(J\d+)\**\s*(\(\s*core\s*\))?", line)
        if m:
            journeys.append(m.group(1))
            if m.group(2):
                core.append(m.group(1))
    metrics = re.findall(r"^\s*[-*]\s+\**(M\d+)\**\s*:", text, re.M)
    return {"path": p.as_posix(), "status": field(text, "Status") or "draft", "hash": spec_hash(text),
            "approved_hash": field(text, "Approved-Hash"), "open": len(CLARIFY_RE.findall(text)),
            "journeys": journeys, "core": core, "metrics": metrics}


def derivation_warnings(root, rm, dc, new_product):
    """How well a roadmap that is still being written derives from the problem: a walking skeleton first on a new
    product, and with a discovery, every feature serving a journey or metric, and every one of those served."""
    out = []
    rels = rm["releases"]
    feats = [f for r in rels for f in r["features"]]
    if new_product and feats and not (rels[0]["features"] and rels[0]["features"][0]["skeleton"]):
        out.append("A new product's first roadmap feature should be its walking skeleton, marked (skeleton): the "
                   "thinnest deployable end-to-end path with the shared cross-cutting pieces (stages/1-spec-"
                   "generation.md, 'Roadmap').")
    if not dc:
        return out
    known = set(dc["journeys"]) | set(dc["metrics"])
    bare = [f["name"] for f in feats if not f["serves"]]
    if bare:
        out.append("Roadmap features with no (serves: J…/M…) from discovery.md: %s. Name what each one serves, or "
                   "move it to Not planned." % ", ".join(bare))
    unknown = sorted({i for f in feats for i in f["serves"] if i not in known}, key=lambda x: (x[0], int(x[1:])))
    if unknown:
        out.append("Roadmap cites %s, which discovery.md does not define." % ", ".join(unknown))
    served = {i for f in feats for i in f["serves"]}
    missed = [i for i in dc["journeys"] + dc["metrics"] if i not in served]
    if missed:
        out.append("No roadmap feature serves %s from discovery.md. Add a feature, or tell the user it is left out."
                   % ", ".join(missed))
    mvp = {i for f in (rels[0]["features"] if rels else []) for i in f["serves"]}
    gap = [j for j in dc["core"] if j not in mvp]
    if gap:
        out.append("The core journey %s is not served by any feature in the first release ('%s'): the MVP must make "
                   "it work end to end." % (", ".join(gap), rels[0]["name"] if rels else "MVP"))
    return out


def discovery_approval(dc):
    return doc_approval(dc, "discovery")


DISCOVERY_GATE = {
    "draft": "discovery.md is a draft. Finish it (stages/0-discovery.md), then show the user the problem, the chosen "
             "direction, MVP scope, metrics, NFRs, top risks and rough cost, and ask them to approve it. Only the user "
             "approves (Status: approved + Approved-Hash = Discovery-Hash from --stamp). No roadmap, ADR or spec "
             "before that.",
    "approval_unstamped": "discovery.md says approved but has no Approved-Hash. If the user explicitly approved THIS "
                          "text, copy Discovery-Hash from --stamp into 'Approved-Hash:'. Otherwise set Status: draft "
                          "and ask.",
    "approval_stale": "discovery.md changed after it was approved. Set Status: draft, show the user what changed, and "
                      "get explicit re-approval before starting new work.",
    "approval_unlogged": "discovery.md's Approved-Hash matches, but .sdd/approvals.jsonl has no approval of it in the "
                         "user's own words. Set Status: draft, show the user the discovery, and ask them to approve it.",
}


ROADMAP_GATE = {
    "draft": "roadmap.md is a draft. Show the user the releases and features in order, and ask them to approve it. "
             "Only the user approves (Status: approved + Approved-Hash from --stamp).",
    "approval_unstamped": "roadmap.md says approved but has no Approved-Hash. If the user explicitly approved THIS "
                          "text, copy Roadmap-Hash from --stamp into 'Approved-Hash:'. Otherwise set Status: draft and ask.",
    "approval_stale": "roadmap.md changed after it was approved. Set Status: draft, show the user what changed, and "
                      "get explicit re-approval before starting the next feature.",
    "approval_unlogged": "roadmap.md's Approved-Hash matches, but .sdd/approvals.jsonl has no approval of it in the "
                         "user's own words. Set Status: draft, show the user the roadmap, and ask them to approve it.",
}


def assess(root: Path, feature=None, roadmap=True):
    """State of one feature. With roadmap=True, also the root-level documents: discovery.md gates every new
    feature (and the roadmap) until the user approves it; then the roadmap rules (below) apply."""
    r = _assess_roadmap(root, feature, roadmap)
    if not roadmap:
        return r
    dc = parse_discovery(root)
    rmp = r.get("roadmap")
    if rmp and rmp["approval"] != "approved" and (dc is None or discovery_approval(dc) == "approved"):
        r["warnings"] += derivation_warnings(root, parse_roadmap(root), dc,
                                             not (r.get("project") or {}).get("existing_code"))
    if dc is None:
        if rmp and rmp["approval"] != "approved" and not (r.get("project") or {}).get("existing_code"):
            r["warnings"].append("A new product's roadmap rests on a discovery (problem, users, value, NFRs, risks). "
                                 "Unless the user already has one, run stages/0-discovery.md first.")
        return r
    approval = discovery_approval(dc)
    r["discovery"] = {"path": dc["path"], "approval": approval, "open": dc["open"]}
    r["hashes"]["discovery"] = dc["hash"]
    starting = r["stage"] == "spec" and (r["status"] in ("missing", "no_feature") or
                                         str(r["status"]).startswith("roadmap_"))
    if approval != "approved":
        if starting:
            nxt = DISCOVERY_GATE[approval]
            if dc["open"]:
                nxt += " It still has %d [NEEDS CLARIFICATION] item(s): ask the user about them first." % dc["open"]
            r.update(status="discovery_" + approval, gate="user approves discovery", next_action=nxt,
                     read=["stages/0-discovery.md", dc["path"]])
        else:
            r["warnings"].append("discovery.md is %s. New features wait for the user's approval of it."
                                 % approval.replace("_", " "))
        return r
    if dc["open"]:
        r["warnings"].append("discovery.md is approved with %d [NEEDS CLARIFICATION] item(s) left open." % dc["open"])
    if r["status"] == "no_feature" and not rmp:
        r["next_action"] += (" discovery.md is approved: turn its scope into docs/sdd/roadmap.md (several features) "
                             "or the first feature's spec, and its NFRs into ADRs (stages/1-spec-generation.md).")
    return r


def _assess_roadmap(root: Path, feature=None, roadmap=True):
    """State of one feature. With a roadmap (and roadmap=True): picks the next roadmap feature when none is named
    and the latest one is done, gates new features on the roadmap's approval, and reports release progress."""
    rm = parse_roadmap(root) if roadmap else None
    if rm is None:
        return _assess(root, feature)
    states = {}

    def st(f):
        if f not in states:
            states[f] = _assess(root, f) if (root / f).is_dir() else None
        return states[f]

    def done(f):
        return bool(st(f)) and st(f)["stage"] == "done" and st(f)["status"] == "done"

    order = [(r["name"], f) for r in rm["releases"] for f in r["features"]]
    names = [f["name"] for _, f in order]
    name = feature
    if not name:
        feats = features(root)
        latest = feats[0] if feats else None
        if latest and not done(latest):
            name = latest
        else:
            name = next((n for n in names if not done(n) and n != latest), latest)
    r = _assess(root, name)
    states[name] = r if (root / name).is_dir() else None
    approval = roadmap_approval(rm)
    rels = []
    for rel in rm["releases"]:
        rows = [{"name": f["name"], "stage": st(f["name"])["stage"] if st(f["name"]) else None,
                 "status": st(f["name"])["status"] if st(f["name"]) else "not started"} for f in rel["features"]]
        rels.append({"name": rel["name"], "features": rows, "done": sum(done(f["name"]) for f in rel["features"]),
                     "total": len(rows)})
    r["roadmap"] = {"path": rm["path"], "approval": approval, "releases": rels}
    r["hashes"]["roadmap"] = rm["hash"]
    if len(set(names)) != len(names):
        r["warnings"].append("roadmap.md lists a feature more than once: %s."
                             % ", ".join(sorted({n for n in names if names.count(n) > 1})))
    starting = r["stage"] == "spec" and r["status"] in ("missing", "no_feature")
    if approval != "approved" and starting and (name in names or not name):
        r.update(status="roadmap_" + approval,
                 gate="user approves roadmap", next_action=ROADMAP_GATE[approval],
                 read=["stages/1-spec-generation.md", rm["path"]])
        return r
    if not name:
        return r
    if name in names:
        rel_name, item = order[names.index(name)]
        for dep in item["after"]:
            if not done(dep):
                r["warnings"].append("roadmap.md puts %s after %s, which is %s. Finish %s first, or ask the user."
                                     % (name, dep, "%s (%s)" % (st(dep)["stage"], st(dep)["status"]) if st(dep)
                                        else "not started", dep))
        earlier = [n for n in names[:names.index(name)] if not done(n) and not st(n)]
        if starting and earlier:
            r["warnings"].append("Starting %s before higher-priority roadmap features that are not started: %s. "
                                 "Confirm the order with the user." % (name, ", ".join(earlier)))
        if r["stage"] == "spec" and r["status"] == "missing":
            r["next_action"] += " It is on the roadmap under release '%s': %s" % (rel_name, item["summary"] or name)
        if done(name):
            rel = next(x for x in rels if x["name"] == rel_name)
            nxt = next(((rn, f["name"]) for rn, f in order if not done(f["name"])), None)
            if rel["done"] == rel["total"]:
                r["next_action"] += (" Release '%s' is complete: every feature on it is done. Tell the user it is "
                                     "ready to ship." % rel_name)
            if nxt:
                r["next_action"] += " Next on the roadmap: %s (release '%s')." % (nxt[1], nxt[0])
    elif approval == "approved":
        r["warnings"].append("%s is not on roadmap.md. Add it (the roadmap then needs the user's re-approval), or "
                             "confirm with the user that it sits outside the roadmap." % name)
    return r


# ---------------------------------------------------------------- assessment
def _assess(root: Path, feature):
    feats = features(root)
    name = feature or (feats[0] if feats else None)
    g = git_info()
    out = {"feature": name, "root": str(root), "other_features": [f for f in feats if f != name],
           "stage": None, "status": None, "gate": None, "next_action": None,
           "read": [], "warnings": [], "task_progress": None, "ledger": None,
           "handoff": None, "hashes": {}, "git": g, "artifacts": {}, "profile": None, "timebox": None,
           "approvals": {"enforced": False}, "project": None, "baseline": None}
    spec = None
    adrs = parse_adrs(root)
    out["decisions"] = {"dir": (root / ADR_DIR).as_posix(), "adrs": [
        {"id": a["id"], "title": a["title"], "state": a["state"]} for a in adrs.values()], "cited": []}
    for a in adrs.values():
        if a["superseded_by"] and a["superseded_by"] not in adrs:
            out["warnings"].append("%s says it is superseded by %s, which does not exist." % (a["id"], a["superseded_by"]))
        if a["state"].startswith("approval_"):
            out["warnings"].append("%s (%s) is marked accepted but %s. Set Status: proposed and ask the user to accept "
                                   "it again, or revert the edit." % (a["id"], a["title"], {
                                       "approval_stale": "changed after the user accepted it",
                                       "approval_unstamped": "has no Approved-Hash",
                                       "approval_unlogged": "the approval log has no acceptance of it"}[a["state"]]))
    ctx = project_context(root)
    code = existing_code(root)
    cross = root / CROSS_FILE
    cross_t = read(cross)
    texts = {}  # spec / tasks / validation text, once read: for the non-functional and cross-cutting checks
    impact = [False, False]  # [no Impact section, no ADRs on a new project]: set once spec.md is read; reported
    # while the spec is still being written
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
        if impact[1] and stage == "spec":
            out["warnings"].append("New project with no architecture decisions recorded. Write the stack and the "
                                   "other hard-to-reverse choices as ADRs in %s/%s/ (templates/adr.md), have the "
                                   "user accept them, and cite them under Constraints (stages/1-spec-generation.md, "
                                   "'Architecture decisions')." % (root.as_posix(), ADR_DIR))
        if ctx:
            out["read"].append(ctx["path"])
        elif code and stage in ("spec", "tasks"):
            out["warnings"].append("This repository has code but no %s/%s: map the project first "
                                   "(stages/1-spec-generation.md, 'Map the project')%s." % (
                                       root.as_posix(), PROJECT_FILE,
                                       ", or, for a prototype built in its own folder that only reads that code, set "
                                       "'Artifact-Dir:' in spec.md (profiles/prototype.md, 'Reusable artifacts')"
                                       if out["profile"] == "prototype" else ""))
        elif code and stage == "done":
            out["warnings"].append("The project has code now but no %s/%s. Write it while this feature is fresh "
                                   "(templates/project.md): the next feature lands in existing code and needs it."
                                   % (root.as_posix(), PROJECT_FILE))
        if cross_t is not None and stage != "done":
            out["read"].append(cross.as_posix())
        out["warnings"].extend(nfr_warnings(stage))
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

    def nfr_warnings(stage):
        """Non-functional criteria (AC-N) that the spec, plan or validation leaves out, and a missing or unfinished
        cross-cutting.md where the product has one to follow."""
        w, sp = [], texts.get("spec")
        planned = bool(adrs or (root / ROADMAP_FILE).exists() or (root / DISCOVERY_FILE).exists())
        if cross_t is None and planned and stage in ("spec", "tasks") and out["profile"] != "prototype":
            w.append("No %s/%s: record how the product handles authentication, logging, errors, configuration, "
                     "metrics and the other cross-cutting concerns (templates/cross-cutting.md), so features don't "
                     "each invent their own." % (root.as_posix(), CROSS_FILE))
        elif cross_t is not None and PLACEHOLDER_RE.search(cross_t) and stage in ("spec", "tasks"):
            w.append("%s still has <placeholders>: fill in each concern or mark it n/a with the reason." % CROSS_FILE)
        if not sp:
            return w
        if (stage in ("tasks", "implement") and re.search(r"\(hostile\)", texts.get("tasks") or "", re.I)
                and not re.search(r"^\s*(?:[-*]\s+)?\**Test-Env\**\s*:\s*[^<\s]", sp, re.I | re.M)):
            w.append("tasks.md has (hostile) tasks but spec.md names no 'Test-Env:': say where tests that attack "
                     "or exhaust the machine may run (a cloud dev box, a VM, CI), and never run them elsewhere "
                     "(profiles/prototype.md, 'Reusable artifacts').")
        w.extend(reuse_warnings(stage, sp))
        if out["profile"] == "prototype":
            return w
        acn = sorted(set(ACN_REF.findall(sp)), key=lambda x: int(x[4:]))
        if stage == "spec":
            if NFR_REF.search(sp) and not acn:
                w.append("spec.md cites NFR ids but has no AC-N criteria: turn each NFR the feature must meet into a "
                         "measurable 'AC-N1 (NFR-…): Given …, when …, then …, measured by …'.")
            if cross_t is not None and not bullets(section(sp, "Cross-cutting")):
                w.append("spec.md has no filled-in '## Cross-cutting' section: say which concerns in %s this "
                         "feature touches and what it does for each." % CROSS_FILE)
        elif stage in ("tasks", "implement") and texts.get("tasks") is not None:
            miss = [a for a in acn if a not in texts["tasks"]]
            if miss:
                w.append("No task measures %s: each AC-N criterion needs a task whose Done when measures it." %
                         ", ".join(miss))
        elif stage in ("validate", "done") and texts.get("val") is not None:
            miss = [a for a in acn if a not in texts["val"]]
            if miss:
                w.append("validation.md has no evidence for %s: measure each AC-N criterion and record the number."
                         % ", ".join(miss))
        return w

    def reuse_warnings(stage, sp):
        """An artifact others run (spec.md '## Reuse'): its AC-U criteria (held-out target, cold start from the
        README, cost report) carried from spec to plan to validation."""
        body = section(sp, "Reuse")
        if body is None:
            return []
        w, acu = [], sorted(set(ACU_REF.findall(sp)), key=lambda x: int(x[4:]))
        if stage == "spec":
            if re.search(r"<[^<>\n]*\s[^<>\n]*>|^\s*[-*]\s+[^:\n]+:\s*<", body, re.M):  # a template phrase,
                # not a command's <arg>
                w.append("spec.md's '## Reuse' section still has <placeholders>: fill each line, or delete the "
                         "section if nobody else will run this.")
            miss = [k for k in REUSE_KEYS if not re.search(r"^\s*[-*]?\s*\**%s\**\s*:" % re.escape(k), body, re.I | re.M)]
            if miss:
                w.append("spec.md's '## Reuse' section has no %s line (templates/spec.md)." % ", ".join(miss))
            if not acu:
                w.append("spec.md has a '## Reuse' section but no AC-U criteria: it runs on the held-out target "
                         "unchanged (AC-U1), from a fresh clone and the README alone (AC-U2), and reports model, "
                         "tokens and time within its budget (AC-U3).")
        elif stage in ("tasks", "implement") and texts.get("tasks") is not None:
            miss = [a for a in acu if a not in texts["tasks"]]
            if miss:
                w.append("No task checks %s: each AC-U criterion needs a task whose Done when checks it "
                         "(profiles/prototype.md, 'Reusable artifacts')." % ", ".join(miss))
        elif stage in ("validate", "done") and texts.get("val") is not None:
            miss = [a for a in acu if a not in texts["val"]]
            if miss:
                w.append("validation.md has no evidence for %s: run the held-out target, the cold start and the "
                         "cost report for real and record what they printed." % ", ".join(miss))
        return w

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
    texts.update(spec=spec, tasks=tasks, val=val)
    adir = artifact_dir(spec)
    if adir:  # code outside the artifact's folder is reference material: no project map, no baseline for it
        code = existing_code(root, adir)
        unmapped = bool(code) and not ctx
        out["project"].update(existing_code=bool(code), artifact_dir=adir)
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

    for vp in [d / "validation.md"] + sorted(d.glob("validation-*.md")):
        vt = val if vp.name == "validation.md" else read(vp)
        if field(vt, "Verdict") == "fail" and field(vt, "Route") == "spec" and field(vt, "Spec-Hash") == sh:
            return finish("spec", "revision_requested",
                          "Validation found requirement gaps. Revise spec.md per %s and get re-approval." % vp.name,
                          read=[vp.name], gate="user must re-approve spec")

    impact[0] = bool(code) and not bullets(section(spec, "Impact")) and out["profile"] == "standard"
    cited = adr_refs(spec)
    out["decisions"]["cited"] = cited
    impact[1] = not cited and not code and not adrs and out["profile"] == "standard"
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
    pending = [a for a in cited if a not in adrs or adrs[a]["state"] != "accepted"]
    if pending:
        why = "; ".join("%s %s" % (a, "does not exist" if a not in adrs else {
            "proposed": "is proposed", "approval_unstamped": "says accepted but has no Approved-Hash",
            "approval_stale": "changed after it was accepted", "approval_unlogged": "has no logged acceptance",
            "superseded": "is superseded%s" % (" by " + adrs[a]["superseded_by"] if adrs[a]["superseded_by"] else ""),
            "deprecated": "is deprecated", "rejected": "was rejected"}[adrs[a]["state"]]) for a in pending)
        return finish("spec", "adr_pending",
                      "spec.md rests on decisions the user has not accepted: %s. Write or fix each ADR "
                      "(templates/adr.md), show the user the options and the decision, and ask them to accept it "
                      "(Status: accepted + Approved-Hash from --stamp). A superseded or rejected ADR means the spec "
                      "must cite the decision that replaced it, which is a spec change the user re-approves." % why,
                      read=[adrs[a]["file"] for a in pending if a in adrs], gate="user accepts %s" % ", ".join(pending))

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
    cuts = prog["releases"]
    out["releases"] = []
    for r in cuts:
        rv = read(d / r["file"])
        shipped = field(rv, "Verdict") == "pass" and field(rv, "Integration") in INCREMENT_SHIPPED
        out["releases"].append({"name": r["name"], "file": r["file"], "tasks": len(r["tasks"]),
                                "done": len(r["done"]) + len(r["descoped"]),
                                "state": ("shipped: %s" % field(rv, "Integration") if shipped else
                                          "validating" if rv is not None and not r["open"] else
                                          "ready to validate" if not r["open"] else "in progress")})

    def implement(cut):
        cp = prog["current_phase"]
        prompts = ["prompts/implementer.md", "prompts/task-reviewer.md"] if mode == "subagent" else []
        if out["profile"] == "prototype":
            scope = ("Run every remaining phase up to the release cut-line '%s' in this invocation (prototype "
                     "profile), then validate that increment." % cut["name"] if cut else
                     "Run every remaining phase in this invocation (prototype profile).")
        else:
            scope = "Finish this phase, then hand off."
            if cut and set(cut["open"]) <= set(cp["open_tasks"]):
                scope += " It is the last phase of increment '%s': hand off to validation." % cut["name"]
        if not bl and not begun and code:
            scope = ("First record the baseline on the untouched code: `sdd-task.py baseline %s` (runs project.md's "
                     "Test command, or pass --test). " % name) + scope
        return finish("implement", "in_progress",
                      "Mode %s. Implement %s: open tasks %s. %s"
                      % (mode, cp["name"], ", ".join(cp["open_tasks"]), scope),
                      read=["disciplines/test-driven-development.md", "disciplines/verification-before-completion.md",
                            "protocols/ledger-and-rulings.md"] + prompts)

    def validate(v, cut):
        """Stage 4 for one increment (cut) or for the whole feature (cut None). None when the increment shipped."""
        fname = cut["file"] if cut else "validation.md"
        if v is None:
            if cut:
                return finish("validate", "increment_pending",
                              "Increment '%s' is complete (%s). Run Stage 4 for this increment: the full suite, a "
                              "final review of its diff, and acceptance evidence for the stories it covers. Write "
                              "%s with Increment: %s. Later phases wait until it ships."
                              % (cut["name"], ", ".join(cut["tasks"]), fname, cut["name"]),
                              read=["prompts/final-reviewer.md"])
            return finish("validate", "pending", "All tasks done. Run Stage 4: verification, final review, acceptance "
                          "evidence matrix, then write validation.md.", read=["prompts/final-reviewer.md"])
        verdict, integ = field(v, "Verdict"), field(v, "Integration")
        if verdict == "pass" and integ in (INCREMENT_SHIPPED if cut else INCREMENT_SHIPPED + ("discarded",)):
            if cut:
                return None  # shipped: later increments are meant to change the code it validated
            return finish("done", "done", "Feature complete (integration: %s). Summarize rulings and deferred "
                          "items." % integ)  # closed: later features may change the code it validated
        stale = []
        if field(v, "Tasks-State") != out["hashes"]["tasks_state"]:
            stale.append("tasks.md changed")
        if field(v, "Spec-Hash") != sh:
            stale.append("spec changed")
        changed = code_changed_since(field(v, "Commit"), [root.as_posix().rstrip("/") + "/", ".sdd/"]
                                     ) if g["available"] else None  # SDD docs (any feature's) are not code
        if changed:
            stale.append("code changed since validated commit")
        if stale:
            return finish("validate", "stale", "Validation%s is out of date (%s). Re-validate."
                          % (" of increment '%s' (%s)" % (cut["name"], fname) if cut else "", "; ".join(stale)),
                          read=["prompts/final-reviewer.md"])
        if verdict == "pass":
            if cut:
                return finish("validate", "increment_finish_pending",
                              "Increment '%s' PASSED. Present the finishing menu for it (merge / PR / keep going on "
                              "this branch) and record the choice as Integration: in %s. Keep the branch: the next "
                              "increment continues on it." % (cut["name"], fname),
                              read=["disciplines/finishing-the-branch.md"],
                              gate="user picks how increment '%s' ships" % cut["name"])
            return finish("done", "finish_pending", "Validation PASSED. Present the finishing menu (merge / PR / keep) "
                          "and record the choice as Integration: in validation.md.",
                          read=["disciplines/finishing-the-branch.md"], gate="user picks integration option")
        where = ("under '## Fixes: %s' directly above the '## Release: %s' line" % (cut["name"], cut["name"])
                 if cut else "under '## Fixes' in tasks.md")
        return finish("implement", "fixes_needed", "Validation FAILED (route: implement) but no open fix tasks exist. "
                      "Add FIX tasks %s from %s, then implement them." % (where, fname), read=[fname])

    for cut in cuts:
        if cut["open"]:
            return implement(cut)
        res = validate(read(d / cut["file"]), cut)
        if res is not None:
            return res
    if prog["remaining"]:
        return implement(None)
    return validate(val, None)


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
    dec = r.get("decisions") or {}
    if dec.get("adrs"):
        by = {}
        for a in dec["adrs"]:
            by.setdefault(a["state"], []).append(a["id"])
        L.append("adrs    : %s%s" % ("; ".join("%s %s" % (k, ", ".join(v)) for k, v in sorted(by.items())),
                                     "; spec cites %s" % ", ".join(dec["cited"]) if dec.get("cited") else ""))
    for c in r.get("releases") or []:
        L.append("release : %s, %d/%d tasks (%s), %s" % (c["name"], c["done"], c["tasks"], c["file"], c["state"]))
    dcp = r.get("discovery")
    if dcp:
        L.append("discover: %s (%s)%s" % (dcp["path"], dcp["approval"], ", %d open question(s)" % dcp["open"]
                                          if dcp["open"] else ""))
    rmp = r.get("roadmap")
    if rmp:
        L.append("roadmap : %s (%s)" % (rmp["path"], rmp["approval"]))
        for rel in rmp["releases"]:
            L.append("  %-12s %d/%d done: %s" % (rel["name"][:12], rel["done"], rel["total"], ", ".join(
                "%s (%s)" % (f["name"], "%s/%s" % (f["stage"], f["status"]) if f["stage"] else f["status"])
                for f in rel["features"])))
    if r.get("lanes"):
        L.append("lanes   : %s" % ", ".join("%s → %s" % (t, l.get("path")) for t, l in r["lanes"].items()))
    L += ["warning : %s" % w for w in r["warnings"]]
    if r["other_features"]:
        L.append("others  : %s" % ", ".join(r["other_features"]))
    return "\n".join(L)


def main(argv):
    ap = argparse.ArgumentParser(description="Assess spec-driven-development state (read-only).")
    ap.add_argument("--root", default="docs/sdd", help="folder holding <feature>/ dirs (default docs/sdd)")
    ap.add_argument("--feature", help="feature folder (default: most recently modified; with a roadmap, the next roadmap "
                    "feature once that one is done)")
    ap.add_argument("--format", choices=["json", "text"], default="json")
    ap.add_argument("--stamp", action="store_true", help="print values to stamp into artifacts")
    ap.add_argument("--list", action="store_true", help="list features with their stage")
    a = ap.parse_args(argv)
    if a.feature and ("/" in a.feature or "\\" in a.feature or a.feature in (".", "..")):
        print("error: --feature must be a plain folder name", file=sys.stderr)
        return 2
    root = Path(a.root)
    if a.list:
        rows = [_assess(root, f) for f in features(root)]
        data = [{"feature": r["feature"], "stage": r["stage"], "status": r["status"]} for r in rows]
        rm = parse_roadmap(root)
        if rm:
            on = {f["name"]: rel["name"] for rel in rm["releases"] for f in rel["features"]}
            have = {x["feature"] for x in data}
            data += [{"feature": n, "stage": None, "status": "not started"} for n in on if n not in have]
            for x in data:
                x["release"] = on.get(x["feature"])
        print(json.dumps(data, indent=2) if a.format == "json" else
              "\n".join("%-30s %-10s %-16s%s" % (x["feature"], x["stage"] or "-", x["status"],
                                                 " release: %s" % x["release"] if x.get("release") else "")
                         for x in data) or "(no features)")
        return 0
    r = assess(root, a.feature)
    if a.stamp:
        s = {"Discovery-Hash": r["hashes"].get("discovery"), "Roadmap-Hash": r["hashes"].get("roadmap"), "Spec-Hash": r["hashes"].get("spec"), "Tasks-Hash": r["hashes"].get("plan"),
             "Tasks-State": r["hashes"].get("tasks_state"), "Commit": r["git"].get("head"),
             "Now": now().isoformat(timespec="minutes")}
        s.update(("%s-Hash" % a["id"], a["hash"]) for a in parse_adrs(root).values() if a["state"] != "accepted")
        print(json.dumps(s, indent=2) if a.format == "json" else
              "\n".join("%s: %s" % (k, v) for k, v in s.items() if v))
        return 0
    print(render_text(r) if a.format == "text" else json.dumps(r, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
