#!/usr/bin/env python3
"""sdd-task — Stage 3 execution helper. Makes evidence mechanical.

Python 3.8+ stdlib only. Run from the repository root.

  sdd-task.py start  FEATURE T003            write task brief, record BASE commit
  sdd-task.py red    FEATURE T003 --test CMD run the new test; it MUST fail; records the RED evidence
  sdd-task.py red    FEATURE T003 --waive WHY  no failing-test step (user-agreed exception; logged as a ruling)
  sdd-task.py done   FEATURE T003 --test CMD run CMD; on exit 0 check the box + append ledger line
  sdd-task.py review FEATURE --base SHA      write a diff package for a reviewer (default base: task BASE)
  sdd-task.py ruling FEATURE "decision — why — cost if wrong"
  sdd-task.py defer  FEATURE "minor finding left for later"
  sdd-task.py descope FEATURE T009 "reason"   mark [-] + ledger line (prototype stretch scope only)

Existing code (stages/3-implementation.md, "Baseline" and "Pinning behavior"):
  sdd-task.py baseline FEATURE [--test CMD]  before the first task: run the suite on the untouched code
                                             (default: project.md's Test command); red stops the work
  sdd-task.py baseline FEATURE --accept-red --reason WHY   the user's decision to build on a red suite
  sdd-task.py baseline FEATURE --none        no code yet (start records this by itself)
  sdd-task.py pin FEATURE T003 --test CMD    characterization test: it MUST PASS on the untouched
                                             production code; `done` re-runs it, so the behavior holds

Loop budget (stages/3-implementation.md, "Fix loop"): every failed `done` run and every review fix
round counts. 3 of either per tier; then `done` and `fix` refuse (exit 3).
  sdd-task.py fix      FEATURE T003 --finding TEXT   count a review fix round before re-dispatching
  sdd-task.py escalate FEATURE T003 --model M --reason WHY   once, after the budget is spent: 3 more
  sdd-task.py unblock  FEATURE T003 --reason WHY     the user's decision to extend (the hook asks them)

Parallel lanes (subagent mode, [P] tasks with disjoint Files):
  sdd-task.py lanes FEATURE                  safe execution steps for the current phase
  sdd-task.py fork  FEATURE T004 T005 ...    one git worktree + branch per task, started (brief, BASE)
  sdd-task.py join  FEATURE [T004 ...]       merge finished lanes back one by one; stop on a conflict
After join, run `done` for each task here, on the merged result. Lane implementers run `red` and
commit inside their worktree; evidence still lands in this checkout's .sdd/.

In a repository with no commits yet, BASE is git's empty tree, so the first task can be reviewed.

Workspace (scratch, git-ignored): .sdd/<feature>/{baseline.json,baseline.log}
                                  .sdd/<feature>/<task>/{brief.md,base,report.md,red.log,red.json,
                                                         pin.json,pin.log,tests.log,evidence.json,loop.json}
Ledger (committed):               <root>/<feature>/progress.md
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

TASK_LINE = re.compile(r"^(\s*-\s*\[)( |x|X|-)(\]\s+\**\s*)(T\d{3,})\b")
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
HEADING = re.compile(r"^#{1,3}\s")
# Commands that "fail" without testing anything; never accepted as RED evidence.
HERE = Path(__file__).resolve().parent


def _load_assess():
    spec = importlib.util.spec_from_file_location("sdd_assess", HERE / "assess-sdd-state.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = _load_assess()
TRIVIAL_RED = {"false", "exit 1", "/bin/false", "/usr/bin/false", "! true", "test 1 = 0", "[ 1 = 0 ]"}
TRIVIAL_PASS = {"true", ":", "exit 0", "/bin/true", "/usr/bin/true", "test 1 = 1", "[ 1 = 1 ]"}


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
    work = A.work_root() / feature / (task or "")
    return fdir, work


def not_in_lane(what):
    lane = A.lane_info()
    if lane:
        die("%s runs in the orchestrator's checkout (%s), not inside the %s lane." % (what, lane["home"], lane["task"]))


def save_loop(work, d):
    work.mkdir(parents=True, exist_ok=True)
    keep = {k: d[k] for k in ("failed", "rounds", "escalated", "extensions", "findings") if k in d}
    (work / "loop.json").write_text(json.dumps(keep, indent=2) + "\n", encoding="utf-8")


def budget_spent(task, d):
    what = "%d failed runs" % d["failed"] if d["failed"] >= d["cap"] else "%d review rounds" % d["rounds"]
    nxt = ("Stop and report to the user: what you tried, your hypothesis, and the options (re-plan the task, "
           "route to spec, or extend with `sdd-task.py unblock` if they agree)."
           if d["escalated"] or d.get("inline") else
           "Either escalate the model once (`sdd-task.py escalate <feature> %s --model <m> --reason ...`) or stop "
           "and report to the user." % task)
    die("%s spent its loop budget (%s of %d). 3 failed fixes means the approach is wrong, not unlucky. %s "
        "(disciplines/systematic-debugging.md)" % (task, what, d["cap"], nxt), 3)


def warn_if_not_ignored():
    if git("rev-parse", "--git-dir") and git("check-ignore", "-q", ".sdd/x") is None:
        print("warning: .sdd/ is not git-ignored. Add '.sdd/' to .gitignore.", file=sys.stderr)


def run_cmd(cmd, log):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    output = (r.stdout or "") + (r.stderr or "")
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("$ %s\n%s\nexit %d\n" % (cmd, output, r.returncode), encoding="utf-8")
    return r.returncode, last_line(output)


def feature_begun(fdir, feature):
    """True once any task of the feature was started or completed."""
    wr = A.work_root() / feature
    if wr.is_dir() and any((d / "base").exists() for d in wr.iterdir() if d.is_dir()):
        return True
    return bool(A.parse_ledger(A.read(fdir / "progress.md"))["completed"])


def write_json(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")


def require_baseline(root, feature):
    """Before a feature's first task: a recorded, non-red baseline. With no code yet it is 'none'."""
    fdir = Path(root) / feature
    p = A.work_root() / feature / "baseline.json"
    bl = A.read_json(p)
    if bl:
        if bl.get("status") == "red":
            die("the baseline is red (`%s` → exit %s) and the user hasn't agreed to build on it. Show them; if they "
                "agree, run `sdd-task.py baseline %s --accept-red --reason \"<their words>\"`."
                % (bl.get("test"), bl.get("exit"), feature))
        return
    if feature_begun(fdir, feature):
        return  # work that began before baselines were recorded
    code = A.existing_code(Path(root))
    if code:
        die("this repository already has code (%d source files), so record how its tests behave before you change "
            "anything: `sdd-task.py baseline %s` (runs project.md's Test command) or `--test \"<full suite>\"`."
            % (len(code), feature))
    write_json(p, {"status": "none", "time": now_iso(), "head": current_base(),
                   "why": "no code yet" if code is not None else "not a git repository: not checked"})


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


def start_task(root, feature, task, lane=None):
    fdir, work = paths(root, feature, task)
    require_baseline(root, feature)
    lines = (fdir / "tasks.md").read_text(encoding="utf-8").splitlines()
    i, block = task_block(lines, task)
    box = TASK_LINE.match(lines[i]).group(2).lower()
    if box in ("x", "-"):
        die("%s is already %s" % (task, "checked off" if box == "x" else "descoped"))
    warn_if_not_ignored()
    work.mkdir(parents=True, exist_ok=True)
    base = current_base()
    if base == "no-git":
        print("warning: not a git repository; reviews and commit ranges are unavailable.", file=sys.stderr)
    (work / "base").write_text(base + "\n", encoding="utf-8")
    brief = work / "brief.md"
    report = work / "report.md"
    lane_txt = []
    if lane:
        brief, report = brief.resolve(), report.resolve()
        lane_txt = ["## Parallel lane", "",
                    "Work only in: %s (branch %s). `cd` there first; run the tests, `sdd-task.py red` and your "
                    "commits there." % (lane["path"], lane["branch"]),
                    "Other implementers are working on other tasks in parallel. Edit only the files this task "
                    "lists under **Files:**; if you need another file, report NEEDS_CONTEXT.",
                    "Don't edit docs/sdd/ and don't run `sdd-task.py done`: the orchestrator does both after "
                    "`sdd-task.py join`.", ""]
    ctx = A.project_context(Path(root))
    ctx_txt = []
    if ctx and (ctx["rules"] or ctx["protected"]):
        ctx_txt = (["## Project rules (%s)" % ctx["path"], ""] + ["- " + r for r in ctx["rules"]] +
                   (["- Protected paths (the user must OK any edit): " + ", ".join("`%s`" % g for g in ctx["protected"])]
                    if ctx["protected"] else []) + [""])
    brief.write_text("\n".join(
        ["# Task brief: %s / %s" % (feature, task),
         "", "Spec: %s" % (fdir / "spec.md"), "BASE: %s" % base,
         "Report file: %s" % report, ""] + lane_txt + ctx_txt +
        ["## Plan header (global constraints apply to this task)", ""] + header(lines) +
        ["", "-" * 60, "## Your task", ""] + block) + "\n", encoding="utf-8")
    return {"task": task, "brief": str(brief), "base": base, "report": str(report)}


def cmd_start(a):
    not_in_lane("start")
    print(json.dumps(start_task(a.root, a.feature, a.task), indent=2))


def now_iso():
    return dt.datetime.now().isoformat(timespec="seconds")


def last_line(output):
    return next((l.strip() for l in reversed(output.splitlines()) if l.strip()), "(no output)")[:160]


def read_red(work):
    p = work / "red.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cmd_red(a):
    fdir, work = paths(a.root, a.feature, a.task)
    lines = (fdir / "tasks.md").read_text(encoding="utf-8").splitlines()
    task_block(lines, a.task)
    if not (work / "base").exists():
        die("run `sdd-task.py start %s %s` first" % (a.feature, a.task))
    rec = {"task": a.task, "time": now_iso(), "head": current_base()}
    if a.waive:
        rec["waived"] = a.waive
        (work / "red.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
        append_ledger(fdir, "Ruling: %s has no failing-test step — %s — needs the user's agreement "
                            "(disciplines/test-driven-development.md); reviewer confirms" % (a.task, a.waive))
        print("WAIVED: %s may change production code without a RED run. Recorded as a ruling." % a.task)
        return
    if " ".join(a.test.split()) in TRIVIAL_RED:
        die("`%s` fails without testing anything. Run the new test itself." % a.test)
    r = subprocess.run(a.test, shell=True, capture_output=True, text=True)
    output = (r.stdout or "") + (r.stderr or "")
    (work / "red.log").write_text("$ %s\n%s\nexit %d\n" % (a.test, output, r.returncode), encoding="utf-8")
    if r.returncode == 0:
        print("NOT RED: `%s` passed. A new test must fail before its code exists: it is testing existing "
              "behavior, or the wrong thing. Fix the test.\nlog: %s" % (a.test, work / "red.log"))
        sys.exit(1)
    rec.update(test=a.test, exit=r.returncode, last=last_line(output))
    (work / "red.json").write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    print("RED: `%s` exited %d — %s\nCheck it failed for the expected reason, then write the production code.\n"
          "log: %s" % (a.test, r.returncode, rec["last"], work / "red.log"))


def cmd_done(a):
    not_in_lane("done")
    fdir, work = paths(a.root, a.feature, a.task)
    tasks_p = fdir / "tasks.md"
    lines = tasks_p.read_text(encoding="utf-8").splitlines()
    i, _ = task_block(lines, a.task)
    lane = A.read_json(work / "lane.json")
    if lane and lane.get("status") == "forked":
        die("%s is in a parallel lane (%s) that isn't merged: run `sdd-task.py join %s` first, so the test runs on "
            "the merged result." % (a.task, lane.get("branch"), a.feature))
    loop = A.loop_state(work)
    loop["inline"] = A.field("\n".join(lines), "Mode") == "inline"
    if loop["spent"]:
        budget_spent(a.task, loop)
    work.mkdir(parents=True, exist_ok=True)
    log = work / "tests.log"
    r = subprocess.run(a.test, shell=True, capture_output=True, text=True)
    output = (r.stdout or "") + (r.stderr or "")
    log.write_text("$ %s\n%s\nexit %d\n" % (a.test, output, r.returncode), encoding="utf-8")
    last = last_line(output)
    if r.returncode != 0:
        loop["failed"] += 1
        save_loop(work, loop)
        print("FAIL: `%s` exited %d — %s\nlog: %s\n%s is NOT complete (failed run %d of %d). Use "
              "disciplines/systematic-debugging.md." % (a.test, r.returncode, last, log, a.task, loop["failed"],
                                                        loop["cap"]))
        sys.exit(1)
    pin = A.read_json(work / "pin.json")
    pin_txt = ""
    if pin:
        pcode, plast = run_cmd(pin["test"], work / "pin-check.log")
        if pcode != 0:
            loop["failed"] += 1
            save_loop(work, loop)
            print("FAIL: the pinned behavior changed: `%s` now exits %d — %s\nlog: %s\n%s is NOT complete (failed "
                  "run %d of %d). The characterization test describes what callers rely on; if the change is "
                  "meant, that is a spec question, not a test edit." % (pin["test"], pcode, plast,
                                                                         work / "pin-check.log", a.task,
                                                                         loop["failed"], loop["cap"]))
            sys.exit(1)
        pin_txt = ", pinned: `%s` → exit 0" % pin["test"]
    base_f = work / "base"
    base = base_f.read_text().strip() if base_f.exists() else None
    head = git("rev-parse", "--verify", "-q", "HEAD")
    rng = "%s..%s" % (short(base), head[:7]) if base and head and base != "no-git" else "no-git"
    if lane and lane.get("status") == "merged":
        rng = "%s..%s (lane %s)" % (short(lane["base"]), lane["head"][:7], lane["branch"])
    elif base and head and base == head:
        print("warning: no commits since BASE. Did you commit the task?", file=sys.stderr)
    red = read_red(work)
    if red is None and pin:
        red_txt = "red: none (behavior pinned)"
    elif red is None:
        print("warning: no RED record for %s (sdd-task.py red). The reviewer must check the TDD order."
              % a.task, file=sys.stderr)
        red_txt = "red: none"
    elif red.get("waived"):
        red_txt = "red: waived"
    else:
        red_txt = "red: `%s` → exit %s" % (red.get("test"), red.get("exit"))
    (work / "evidence.json").write_text(json.dumps(
        {"task": a.task, "time": now_iso(), "base": base, "head": head, "commits": rng,
         "test": a.test, "exit": 0, "last": last, "red": red, "pin": pin, "note": a.note}, indent=2) + "\n", encoding="utf-8")
    m = TASK_LINE.match(lines[i])
    lines[i] = m.group(1) + "x" + lines[i][m.end(2):]
    tasks_p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    loops = "".join([", failed runs: %d" % loop["failed"] if loop["failed"] else "",
                     ", review rounds: %d" % loop["rounds"] if loop["rounds"] else ""])
    append_ledger(fdir, "Task %s: complete (commits %s, %s%s, tests: `%s` → exit 0 — %s%s)%s"
                  % (a.task, rng, red_txt, pin_txt, a.test, last, loops, " " + a.note if a.note else ""))
    print("PASS: %s checked off and recorded in %s" % (a.task, fdir / "progress.md"))


def cmd_review(a):
    fdir, work = paths(a.root, a.feature)
    base = a.base
    lane = A.read_json(A.work_root() / a.feature / a.task / "lane.json") if a.task else None
    if not base and a.task:
        bf = A.work_root() / a.feature / a.task / "base"
        base = bf.read_text().strip() if bf.exists() else None
    if not base:
        die("give --base SHA (or --task with a recorded BASE)")
    if base == "no-git":
        die("this task was started outside a git repository; there is nothing to diff")
    want = a.head
    if not want and lane:  # only this lane's commits, not the other lanes merged since
        want = lane["head"] if lane.get("status") == "merged" else lane["branch"]
    head = git("rev-parse", want or "HEAD") or die("not a git repo or bad --head")
    stat = git("diff", "--stat", base, head) or ""
    diff = git("diff", base, head)
    if diff is None:
        die("git diff failed for %s..%s" % (base, head))
    work.mkdir(parents=True, exist_ok=True)
    out = work / ("review-%s-%s.diff" % (short(base).strip("()"), head[:7]))
    red = ""
    if a.task:
        tdir = A.work_root() / a.feature / a.task
        rec = read_red(tdir)
        if rec and rec.get("waived"):
            red = "\n## RED evidence\n\nWaived: %s\n" % rec["waived"]
        elif (tdir / "red.log").exists():
            red = "\n## RED evidence (the failing run before the code)\n\n```\n%s```\n" % (
                tdir / "red.log").read_text(encoding="utf-8")
        else:
            red = "\n## RED evidence\n\nNone recorded. Check that the tests were written first.\n"
    out.write_text("# Review package %s..%s\n\n%s\n%s\n%s\n" % (base, head, stat, red, diff), encoding="utf-8")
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


def cmd_fix(a):
    not_in_lane("fix")
    fdir, work = paths(a.root, a.feature, a.task)
    task_block((fdir / "tasks.md").read_text(encoding="utf-8").splitlines(), a.task)
    loop = A.loop_state(work)
    if loop["spent"]:
        budget_spent(a.task, loop)
    loop["rounds"] += 1
    loop.setdefault("findings", []).append({"round": loop["rounds"], "time": now_iso(), "finding": a.finding})
    save_loop(work, loop)
    print("review round %d of %d for %s: send the findings to the same implementer, then re-review only the "
          "fix range." % (loop["rounds"], loop["cap"], a.task))


def cmd_escalate(a):
    not_in_lane("escalate")
    fdir, work = paths(a.root, a.feature, a.task)
    loop = A.loop_state(work)
    if loop["escalated"]:
        die("%s was already escalated to %s. The next decision is the user's." % (a.task, loop["escalated"]["model"]))
    if A.field((fdir / "tasks.md").read_text(encoding="utf-8"), "Mode") == "inline":
        die("inline mode has no implementer to escalate: you are the model. Stop and report to the user "
            "(disciplines/systematic-debugging.md).")
    if not loop["spent"]:
        die("%s's loop budget is not spent yet (%d failed runs, %d review rounds of %d). Keep debugging "
            "(disciplines/systematic-debugging.md)." % (a.task, loop["failed"], loop["rounds"], loop["cap"]))
    what = "%d failed runs" % loop["failed"] if loop["failed"] >= loop["cap"] else "%d review rounds" % loop["rounds"]
    loop["escalated"] = {"model": a.model, "reason": a.reason, "time": now_iso()}
    save_loop(work, loop)
    append_ledger(fdir, "Ruling: %s escalated to %s after %s — %s — the user decides if it fails again"
                  % (a.task, a.model, what, a.reason))
    print("escalated %s to %s: %d more attempts. Re-dispatch with the failure history, not the session."
          % (a.task, a.model, A.LOOP_CAP))


def cmd_unblock(a):
    not_in_lane("unblock")
    fdir, work = paths(a.root, a.feature, a.task)
    loop = A.loop_state(work)
    if not loop["spent"]:
        die("%s's loop budget is not spent; there is nothing to unblock." % a.task)
    loop["extensions"] += 1
    save_loop(work, loop)
    append_ledger(fdir, "Ruling: %s loop budget extended by the user — %s" % (a.task, a.reason))
    print("extended %s's loop budget by %d attempts (recorded as a ruling)." % (a.task, A.LOOP_CAP))


def cmd_baseline(a):
    not_in_lane("baseline")
    fdir, work = paths(a.root, a.feature)
    p = work / "baseline.json"
    if feature_begun(fdir, a.feature):
        die("%s has started tasks: the baseline is taken before the first task, on the untouched code." % a.feature)
    root = Path(a.root)
    code = A.existing_code(root)
    if a.none:
        if code:
            die("this repository has code (%d source files): run its suite instead (`--test`)." % len(code))
        write_json(p, {"status": "none", "time": now_iso(), "head": current_base(), "why": "no code yet"})
        print("BASELINE: none (no code yet). Phase 1 Setup creates the test runner.")
        return
    if a.accept_red and not a.reason:
        die("--accept-red needs --reason: the user's decision, in their words", 2)
    ctx = A.project_context(root) or {"commands": {}}
    cmd = a.test or ctx["commands"].get("test")
    if not cmd:
        die("no --test given and %s/%s has no `Test:` command." % (root.as_posix(), A.PROJECT_FILE))
    if " ".join(cmd.split()) in TRIVIAL_PASS:
        die("`%s` passes without running anything. Run the project's full test suite." % cmd)
    changed = A.code_changed_since("HEAD", [root.as_posix().rstrip("/") + "/", ".sdd/"]) if code is not None else None
    if changed:
        die("the working tree has uncommitted changes outside %s: the baseline is the committed code. Commit or "
            "stash them first." % root.as_posix())
    code_rc, last = run_cmd(cmd, work / "baseline.log")
    rec = {"time": now_iso(), "head": current_base(), "test": cmd, "exit": code_rc, "last": last}
    if code_rc == 0:
        rec["status"] = "green"
        write_json(p, rec)
        append_ledger(fdir, "Baseline: green at %s — `%s` → exit 0 — %s" % (short(rec["head"]), cmd, last))
        print("BASELINE GREEN: `%s` → exit 0 — %s\nAny failure from here on is yours." % (cmd, last))
        return
    if a.accept_red:
        rec.update(status="accepted", reason=a.reason)
        write_json(p, rec)
        append_ledger(fdir, "Ruling: baseline red at %s accepted by the user — %s — `%s` → exit %d — %s. Validation "
                            "compares every failure with .sdd/%s/baseline.log" % (short(rec["head"]), a.reason, cmd,
                                                                                  code_rc, last, a.feature))
        print("BASELINE RED, ACCEPTED: `%s` → exit %d — %s\nKeep the failing tests as they are; a failure not in "
              "%s is a regression." % (cmd, code_rc, last, work / "baseline.log"))
        return
    rec["status"] = "red"
    write_json(p, rec)
    print("BASELINE RED: `%s` exited %d before any change — %s\nlog: %s\nStop and show the user. Build on it only "
          "if they agree (`--accept-red --reason ...`); otherwise the code base gets fixed first."
          % (cmd, code_rc, last, work / "baseline.log"))
    sys.exit(1)


def cmd_pin(a):
    fdir, work = paths(a.root, a.feature, a.task)
    task_block((fdir / "tasks.md").read_text(encoding="utf-8").splitlines(), a.task)
    base_f = work / "base"
    if not base_f.exists():
        die("run `sdd-task.py start %s %s` first" % (a.feature, a.task))
    if " ".join(a.test.split()) in TRIVIAL_PASS:
        die("`%s` passes without testing anything. Run the characterization test itself." % a.test)
    base = base_f.read_text().strip()
    if base != "no-git":
        out = (git("diff", "--name-only", base) or "") + "\n" + (git("ls-files", "--others", "--exclude-standard") or "")
        root = Path(a.root).as_posix().rstrip("/") + "/"
        prod = sorted({f for f in out.splitlines() if f.strip() and Path(f).suffix.lower() in A.CODE_EXT
                       and not A.TEST_PATH.search(f) and not f.startswith(root)})
        if prod:
            die("production code changed since BASE (%s): a pin records what the code does *today*. Stash those "
                "changes, pin, then bring them back." % ", ".join(prod))
    code_rc, last = run_cmd(a.test, work / "pin.log")
    if code_rc != 0:
        print("NOT PINNED: `%s` exited %d on the untouched code — %s\nA characterization test asserts what the code "
              "does now, even if that looks wrong. Fix the test, not the code.\nlog: %s"
              % (a.test, code_rc, last, work / "pin.log"))
        sys.exit(1)
    write_json(work / "pin.json", {"task": a.task, "time": now_iso(), "head": current_base(), "test": a.test,
                                   "exit": 0, "last": last})
    print("PINNED: `%s` → exit 0 — %s\n`done` re-runs it: the change must keep this behavior.\nlog: %s"
          % (a.test, last, work / "pin.log"))


def plan_of(root, feature):
    fdir, _ = paths(root, feature)
    return A.parallel_plan((fdir / "tasks.md").read_text(encoding="utf-8"))


def cmd_lanes(a):
    p = plan_of(a.root, a.feature)
    print(json.dumps({"phase": p["phase"], "steps": p["steps"], "conflicts": p["conflicts"]}, indent=2))


def dirty(cwd=None):
    """Uncommitted changes, ignoring SDD scratch."""
    r = subprocess.run(["git", "status", "--porcelain"], cwd=cwd, capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if l.strip() and not l[3:].startswith(".sdd/")]


def run_git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def cmd_fork(a):
    not_in_lane("fork")
    if len(a.tasks) < 2:
        die("a lane of one is just a task: use `sdd-task.py start`.", 2)
    if len(set(a.tasks)) != len(a.tasks):
        die("a task is listed twice", 2)
    p = plan_of(a.root, a.feature)
    first = p["steps"][0] if p["steps"] else None
    if not first or "parallel" not in first:
        die("the next step of %s is %s, not a parallel batch: finish it first (`sdd-task.py lanes %s`)."
            % (p["phase"], first and first.get("run"), a.feature))
    stray = [t for t in a.tasks if t not in first["parallel"]]
    if stray:
        die("%s can't join this batch; the safe batch is %s (shared files, same-run Consumes, or plan order). "
            "See `sdd-task.py lanes %s`." % (", ".join(stray), ", ".join(first["parallel"]), a.feature))
    head = git("rev-parse", "--verify", "-q", "HEAD") or die("fork needs a git repository with a commit")
    require_baseline(a.root, a.feature)
    if dirty():
        die("commit (or stash) your changes first: lanes branch from HEAD and would miss them.\n" +
            "\n".join(dirty()))
    branch = git("branch", "--show-current") or die("fork needs a branch, not a detached HEAD")
    home = Path(git("rev-parse", "--show-toplevel")).resolve()
    common = Path(git("rev-parse", "--git-common-dir"))
    common = (common if common.is_absolute() else Path.cwd() / common).resolve()
    main_top = common.parent if common.name == ".git" else home
    lanes_dir = main_top / ".worktrees"
    if run_git("check-ignore", "-q", ".worktrees/x", cwd=main_top).returncode != 0:
        exclude = common / "info" / "exclude"
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a", encoding="utf-8") as f:
            f.write("\n/.worktrees/\n")
    out = []
    for t in a.tasks:
        lb, path = "sdd-lane/%s-%s" % (a.feature, t), lanes_dir / ("%s-%s" % (a.feature, t))
        if path.exists() or git("rev-parse", "--verify", "-q", "refs/heads/" + lb):
            die("%s already has a lane (%s, branch %s). Join it or remove it first." % (t, path, lb))
        r = run_git("worktree", "add", "-q", "-b", lb, str(path), head)
        if r.returncode:
            die("git worktree add failed for %s: %s" % (t, r.stderr.strip()))
        lane = {"feature": a.feature, "task": t, "home": str(home), "branch": lb, "path": str(path),
                "base": head, "integration": branch, "status": "forked", "time": now_iso()}
        gd = run_git("rev-parse", "--absolute-git-dir", cwd=path).stdout.strip()
        Path(gd, A.LANE_MARKER).write_text(json.dumps(lane, indent=2) + "\n", encoding="utf-8")
        info = start_task(a.root, a.feature, t, lane=lane)
        (A.work_root() / a.feature / t / "lane.json").write_text(json.dumps(lane, indent=2) + "\n", encoding="utf-8")
        out.append(dict(info, path=str(path), branch=lb))
    print(json.dumps({"integration": branch, "base": head, "lanes": out,
                      "next": "Dispatch one implementer per lane in parallel (its brief names the worktree). Review "
                              "each lane (`sdd-task.py review %s --task T`), then `sdd-task.py join %s`."
                              % (a.feature, a.feature)}, indent=2))


def cmd_join(a):
    not_in_lane("join")
    _, fwork = paths(a.root, a.feature)
    lanes = []
    for lj in sorted(fwork.glob("T*/lane.json")):
        lane = A.read_json(lj)
        if lane and lane.get("status") == "forked" and (not a.tasks or lane["task"] in a.tasks):
            lanes.append((lj, lane))
    if not lanes:
        die("no unmerged lanes for %s%s" % (a.feature, " among " + ", ".join(a.tasks) if a.tasks else ""))
    if dirty():
        die("commit (or stash) your changes before joining:\n" + "\n".join(dirty()))
    branch = git("branch", "--show-current")
    joined = []
    for lj, lane in lanes:
        t = lane["task"]
        if branch != lane["integration"]:
            die("lanes merge into %s; you are on %s. Switch back first." % (lane["integration"], branch))
        head = git("rev-parse", "--verify", "-q", lane["branch"]) or die("%s's branch %s is gone" % (t, lane["branch"]))
        if head == lane["base"]:
            die("%s has no commits in its lane yet (%s). Joined so far: %s" % (t, lane["branch"], ", ".join(joined)
                                                                                   or "none"))
        if Path(lane["path"]).exists() and dirty(lane["path"]):
            die("%s's worktree has uncommitted changes (%s): commit them in the lane first. Joined so far: %s"
                % (t, lane["path"], ", ".join(joined) or "none"))
        r = run_git("merge", "--no-ff", "--no-edit", "-m", "merge(sdd): %s %s (parallel lane)" % (a.feature, t),
                    lane["branch"])
        if r.returncode:
            clash = git("diff", "--name-only", "--diff-filter=U") or "(unknown)"
            run_git("merge", "--abort")
            die("merging %s conflicted on: %s. The merge was aborted; joined so far: %s. The plan said these tasks "
                "were independent, so record a ruling, then rebase the lane onto %s (or redo %s after the others) "
                "and join again. The lane is kept: %s"
                % (t, clash.replace("\n", ", "), ", ".join(joined) or "none", lane["integration"], t, lane["path"]))
        lane.update(status="merged", head=head, merged_as=git("rev-parse", "HEAD"), joined=now_iso())
        lj.write_text(json.dumps(lane, indent=2) + "\n", encoding="utf-8")
        joined.append(t)
        for cmd, what in ((["worktree", "remove", lane["path"]], "remove worktree"),
                          (["branch", "-d", lane["branch"]], "delete branch")):
            rr = run_git(*cmd)
            if rr.returncode:
                print("warning: couldn't %s for %s (%s); left in place." % (what, t, rr.stderr.strip()),
                      file=sys.stderr)
    print(json.dumps({"joined": joined, "next": "Run `sdd-task.py done %s <task> --test \"<Done-when>\"` for each "
                      "joined task: the tests now run on the merged result." % a.feature}, indent=2))


def main(argv):
    ap = argparse.ArgumentParser(description="SDD Stage 3 execution helper.")
    ap.add_argument("--root", default="docs/sdd")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start"); s.add_argument("feature"); s.add_argument("task"); s.set_defaults(fn=cmd_start)
    rd = sub.add_parser("red"); rd.add_argument("feature"); rd.add_argument("task")
    g = rd.add_mutually_exclusive_group(required=True)
    g.add_argument("--test", help="the new test's command; it must exit non-zero")
    g.add_argument("--waive", help="why this task has no failing-test step (user-agreed exception)")
    rd.set_defaults(fn=cmd_red)
    d = sub.add_parser("done"); d.add_argument("feature"); d.add_argument("task")
    d.add_argument("--test", required=True, help="command that proves the task (exit 0 = pass)")
    d.add_argument("--note", default="", help="e.g. 'review clean' or '1 deferred'")
    d.set_defaults(fn=cmd_done)
    r = sub.add_parser("review"); r.add_argument("feature"); r.add_argument("--base"); r.add_argument("--task")
    r.add_argument("--head", help="default HEAD, or the task's lane head"); r.set_defaults(fn=cmd_review)
    for k in ("ruling", "defer"):
        n = sub.add_parser(k); n.add_argument("feature"); n.add_argument("text")
        n.set_defaults(fn=cmd_note("Ruling" if k == "ruling" else "Deferred"))
    x = sub.add_parser("descope"); x.add_argument("feature"); x.add_argument("task"); x.add_argument("reason")
    x.set_defaults(fn=cmd_descope)
    f = sub.add_parser("fix"); f.add_argument("feature"); f.add_argument("task")
    f.add_argument("--finding", required=True, help="the review finding being sent back"); f.set_defaults(fn=cmd_fix)
    e = sub.add_parser("escalate"); e.add_argument("feature"); e.add_argument("task")
    e.add_argument("--model", required=True); e.add_argument("--reason", required=True)
    e.set_defaults(fn=cmd_escalate)
    u = sub.add_parser("unblock"); u.add_argument("feature"); u.add_argument("task")
    u.add_argument("--reason", required=True, help="the user's decision, in their words"); u.set_defaults(fn=cmd_unblock)
    b = sub.add_parser("baseline"); b.add_argument("feature")
    bg = b.add_mutually_exclusive_group()
    bg.add_argument("--test", help="the full suite (default: project.md's Test command)")
    bg.add_argument("--none", action="store_true", help="no code yet, so nothing to run")
    b.add_argument("--accept-red", action="store_true", help="the user agreed to build on a failing suite")
    b.add_argument("--reason", help="with --accept-red: the user's decision, in their words")
    b.set_defaults(fn=cmd_baseline)
    pn = sub.add_parser("pin"); pn.add_argument("feature"); pn.add_argument("task")
    pn.add_argument("--test", required=True, help="the characterization test; it must pass on today's code")
    pn.set_defaults(fn=cmd_pin)
    ln = sub.add_parser("lanes"); ln.add_argument("feature"); ln.set_defaults(fn=cmd_lanes)
    fk = sub.add_parser("fork"); fk.add_argument("feature"); fk.add_argument("tasks", nargs="+")
    fk.set_defaults(fn=cmd_fork)
    j = sub.add_parser("join"); j.add_argument("feature"); j.add_argument("tasks", nargs="*")
    j.set_defaults(fn=cmd_join)
    a = ap.parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
