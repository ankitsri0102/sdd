#!/usr/bin/env python3
"""sdd-task — Stage 3 execution helper. Makes evidence mechanical.

Python 3.8+ stdlib only. Run from the repository root.

  sdd-task.py start  FEATURE T003            write task brief, record BASE commit
  sdd-task.py done   FEATURE T003 --test CMD run CMD; on exit 0 check the box + append ledger line
  sdd-task.py review FEATURE --base SHA      write a diff package for a reviewer (default base: task BASE)
  sdd-task.py ruling FEATURE "decision — why — cost if wrong"
  sdd-task.py defer  FEATURE "minor finding left for later"
  sdd-task.py descope FEATURE T009 "reason"   mark [-] + ledger line (prototype stretch scope only)

In a repository with no commits yet, BASE is git's empty tree, so the first task can be reviewed.

Workspace (scratch, git-ignored): .sdd/<feature>/<task>/{brief.md,base,report.md,tests.log}
Ledger (committed):               <root>/<feature>/progress.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
from pathlib import Path

TASK_LINE = re.compile(r"^(\s*-\s*\[)( |x|X|-)(\]\s+\**\s*)(T\d{3,})\b")
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
HEADING = re.compile(r"^#{1,3}\s")


def die(msg, code=1):
    print("error: " + msg, file=sys.stderr)
    sys.exit(code)


def git(*args):
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


def current_base():
    """HEAD, or the empty tree in a repo with no commits yet, or 'no-git' outside a repo."""
    if git("rev-parse", "--git-dir") is None:
        return "no-git"
    return git("rev-parse", "--verify", "-q", "HEAD") or EMPTY_TREE


def short(sha):
    return "(root)" if sha == EMPTY_TREE else sha[:7]


def paths(root, feature, task=None):
    if "/" in feature or feature in (".", ".."):
        die("feature must be a plain folder name", 2)
    fdir = Path(root) / feature
    if not (fdir / "tasks.md").is_file():
        die("%s/tasks.md not found" % fdir)
    work = Path(".sdd") / feature / (task or "")
    return fdir, work


def warn_if_not_ignored():
    if git("rev-parse", "--git-dir") and git("check-ignore", "-q", ".sdd/x") is None:
        print("warning: .sdd/ is not git-ignored. Add '.sdd/' to .gitignore.", file=sys.stderr)


def task_block(lines, task):
    """Return (index_of_task_line, block_lines) for task id."""
    for i, l in enumerate(lines):
        m = TASK_LINE.match(l)
        if m and m.group(4) == task:
            j = i + 1
            while j < len(lines) and not TASK_LINE.match(lines[j]) and not HEADING.match(lines[j]):
                j += 1
            return i, lines[i:j]
    die("task %s not found in tasks.md" % task)


def header(lines):
    """Everything before the first phase/fixes heading: goal, constraints, file map, review focus."""
    out = []
    for l in lines:
        if re.match(r"^##\s+(Phase\b|Fixes\b)", l, re.I):
            break
        out.append(l)
    return out


def cmd_start(a):
    fdir, work = paths(a.root, a.feature, a.task)
    lines = (fdir / "tasks.md").read_text(encoding="utf-8").splitlines()
    i, block = task_block(lines, a.task)
    box = TASK_LINE.match(lines[i]).group(2).lower()
    if box in ("x", "-"):
        die("%s is already %s" % (a.task, "checked off" if box == "x" else "descoped"))
    warn_if_not_ignored()
    work.mkdir(parents=True, exist_ok=True)
    base = current_base()
    if base == "no-git":
        print("warning: not a git repository; reviews and commit ranges are unavailable.", file=sys.stderr)
    (work / "base").write_text(base + "\n", encoding="utf-8")
    brief = work / "brief.md"
    brief.write_text("\n".join(
        ["# Task brief: %s / %s" % (a.feature, a.task),
         "", "Spec: %s" % (fdir / "spec.md"), "BASE: %s" % base,
         "Report file: %s" % (work / "report.md"), "",
         "## Plan header (global constraints apply to this task)", ""] + header(lines) +
        ["", "-" * 60, "## Your task", ""] + block) + "\n", encoding="utf-8")
    print(json.dumps({"task": a.task, "brief": str(brief), "base": base,
                      "report": str(work / "report.md")}, indent=2))


def cmd_done(a):
    fdir, work = paths(a.root, a.feature, a.task)
    tasks_p = fdir / "tasks.md"
    lines = tasks_p.read_text(encoding="utf-8").splitlines()
    i, _ = task_block(lines, a.task)
    work.mkdir(parents=True, exist_ok=True)
    log = work / "tests.log"
    r = subprocess.run(a.test, shell=True, capture_output=True, text=True)
    output = (r.stdout or "") + (r.stderr or "")
    log.write_text("$ %s\n%s\nexit %d\n" % (a.test, output, r.returncode), encoding="utf-8")
    last = next((l.strip() for l in reversed(output.splitlines()) if l.strip()), "(no output)")[:160]
    if r.returncode != 0:
        print("FAIL: `%s` exited %d — %s\nlog: %s\n%s is NOT complete. Use disciplines/systematic-debugging.md."
              % (a.test, r.returncode, last, log, a.task))
        sys.exit(1)
    base_f = work / "base"
    base = base_f.read_text().strip() if base_f.exists() else None
    head = git("rev-parse", "--verify", "-q", "HEAD")
    rng = "%s..%s" % (short(base), head[:7]) if base and head and base != "no-git" else "no-git"
    if base and head and base == head:
        print("warning: no commits since BASE. Did you commit the task?", file=sys.stderr)
    m = TASK_LINE.match(lines[i])
    lines[i] = m.group(1) + "x" + lines[i][m.end(2):]
    tasks_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    append_ledger(fdir, "Task %s: complete (commits %s, tests: `%s` → exit 0 — %s)%s"
                  % (a.task, rng, a.test, last, " " + a.note if a.note else ""))
    print("PASS: %s checked off and recorded in %s" % (a.task, fdir / "progress.md"))


def cmd_review(a):
    fdir, work = paths(a.root, a.feature)
    base = a.base
    if not base and a.task:
        bf = Path(".sdd") / a.feature / a.task / "base"
        base = bf.read_text().strip() if bf.exists() else None
    if not base:
        die("give --base SHA (or --task with a recorded BASE)")
    if base == "no-git":
        die("this task was started outside a git repository; there is nothing to diff")
    head = git("rev-parse", a.head) or die("not a git repo or bad --head")
    stat = git("diff", "--stat", base, head) or ""
    diff = git("diff", base, head)
    if diff is None:
        die("git diff failed for %s..%s" % (base, head))
    work.mkdir(parents=True, exist_ok=True)
    out = work / ("review-%s-%s.diff" % (short(base).strip("()"), head[:7]))
    out.write_text("# Review package %s..%s\n\n%s\n\n%s\n" % (base, head, stat, diff), encoding="utf-8")
    print(json.dumps({"diff_file": str(out), "base": base, "head": head,
                      "files_changed": len([l for l in stat.splitlines()[:-1] if l.strip()])}, indent=2))


def append_ledger(fdir, line):
    p = fdir / "progress.md"
    if not p.exists():
        p.write_text("# SDD ledger — %s\n\n" % fdir.name, encoding="utf-8")
    with p.open("a", encoding="utf-8") as f:
        f.write("- %s  <!-- %s -->\n" % (line, dt.datetime.now().strftime("%Y-%m-%d %H:%M")))


def cmd_note(kind):
    def run(a):
        fdir, _ = paths(a.root, a.feature)
        append_ledger(fdir, "%s: %s" % (kind, a.text))
        print("recorded %s in %s" % (kind.lower(), fdir / "progress.md"))
    return run


def cmd_descope(a):
    fdir, _ = paths(a.root, a.feature)
    tasks_p = fdir / "tasks.md"
    lines = tasks_p.read_text(encoding="utf-8").splitlines()
    i, _ = task_block(lines, a.task)
    m = TASK_LINE.match(lines[i])
    if m.group(2).lower() != " ":
        die("%s is not open" % a.task)
    phase = next((l for l in reversed(lines[:i]) if re.match(r"^##\s", l)), "")
    if not re.search(r"stretch", phase, re.I):
        print("warning: %s is not in a '(stretch)' phase; descoping must-have scope needs the user's OK."
              % a.task, file=sys.stderr)
    lines[i] = m.group(1) + "-" + lines[i][m.end(2):]
    tasks_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    append_ledger(fdir, "Descoped: %s — %s" % (a.task, a.reason))
    print("descoped %s and recorded it in %s" % (a.task, fdir / "progress.md"))


def main(argv):
    ap = argparse.ArgumentParser(description="SDD Stage 3 execution helper.")
    ap.add_argument("--root", default="docs/sdd")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("feature"); s.add_argument("task"); s.set_defaults(fn=cmd_start)
    d = sub.add_parser("done"); d.add_argument("feature"); d.add_argument("task")
    d.add_argument("--test", required=True, help="command that proves the task (exit 0 = pass)")
    d.add_argument("--note", default="", help="e.g. 'review clean' or '1 deferred'")
    d.set_defaults(fn=cmd_done)
    r = sub.add_parser("review"); r.add_argument("feature"); r.add_argument("--base"); r.add_argument("--task")
    r.add_argument("--head", default="HEAD"); r.set_defaults(fn=cmd_review)
    for k in ("ruling", "defer"):
        n = sub.add_parser(k); n.add_argument("feature"); n.add_argument("text")
        n.set_defaults(fn=cmd_note("Ruling" if k == "ruling" else "Deferred"))
    x = sub.add_parser("descope"); x.add_argument("feature"); x.add_argument("task"); x.add_argument("reason")
    x.set_defaults(fn=cmd_descope)
    a = ap.parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
