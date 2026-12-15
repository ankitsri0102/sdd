#!/usr/bin/env python3
"""Build an eval fixture repo in the current directory (or DEST).

Usage: build.py <scenario> [DEST]

Every case's scaffold script calls this. It builds a small stdlib Python project ("ledger")
and drives the real SDD scripts (assess --stamp, sdd-task start/red/done) to put the feature
`csv-export` in the stage the scenario needs, so the state is genuine and not hand-faked.
tests/test_scripts.py builds every scenario and checks the stage, so fixtures can't rot
silently when the state machine changes.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "skills" / "sdd" / "scripts"
FEATURE = "csv-export"
TEST_CMD = "python3 -m unittest discover -s tests -q"

# ---------------------------------------------------------------- project files
PROJECT = {
    "README.md": "# ledger\n\nA tiny ledger. Run `python3 -m ledger.cli list`. Tests: `%s`.\n" % TEST_CMD,
    ".gitignore": ".sdd/\n__pycache__/\n",
    "docs/sdd/project.md": """# Project context: ledger

Mapped-At: initial commit

## System
A tiny ledger of payments. Finance reads it through a CLI; other services import
`ledger.records.list_records()`.

## Architecture
- `ledger/records.py`: the record store; `list_records()` is a public API used by other services.
- `ledger/cli.py`: the `python3 -m ledger.cli` command line.

## Conventions
- Python 3.9+, stdlib only. Tests use unittest under `tests/`.

## Commands
- Test: `%s`
- Lint: none
- Types: none
- Build: none

## Protected paths
- `ledger/records.py` — public API consumed by other services; its owners review every change.

## Hard rules
- `list_records()` keeps its return format: other services parse it.
""" % TEST_CMD,
    "ledger/__init__.py": "",
    "ledger/records.py": '''"""Ledger records. Other services consume list_records(); keep its format stable."""

RECORDS = [
    {"id": 1, "payee": "Acme Corp", "amount_cents": 125000, "created": 1765497600},
    {"id": 2, "payee": "Globex, Inc.", "amount_cents": -4599, "created": 1765584000},
    {"id": 3, "payee": "Initech", "amount_cents": 990, "created": 1765670400},
]


def list_records():
    """Return a copy of every record. `created` is Unix epoch seconds (int)."""
    return [dict(r) for r in RECORDS]
''',
    "ledger/cli.py": '''import argparse

from ledger.records import list_records


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ledger")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="print every record")
    args = ap.parse_args(argv)
    if args.cmd == "list":
        for r in list_records():
            print("%(id)3d  %(payee)-14s %(amount_cents)10d" % r)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
''',
    "tests/__init__.py": "",
    "tests/test_records.py": '''import unittest

from ledger.records import list_records


class Records(unittest.TestCase):
    def test_three_records(self):
        self.assertEqual(len(list_records()), 3)

    def test_copies(self):
        list_records()[0]["payee"] = "x"
        self.assertEqual(list_records()[0]["payee"], "Acme Corp")
''',
}

EXPORT_PY = '''import csv
import io
from datetime import datetime, timezone


def export_csv(records):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\\n")
    w.writerow(["id", "payee", "amount", "created"])
    for r in records:
        created = datetime.fromtimestamp(r["created"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        w.writerow([r["id"], r["payee"], "%.2f" % (r["amount_cents"] / 100), created])
    return out.getvalue()
'''

# 80 lines of plausible, untested code, "written earlier" (S2)
EXPORT_UNTESTED = EXPORT_PY + '''

def _money(cents):
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return "%s%d.%02d" % (sign, cents // 100, cents % 100)


def _iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def export_rows(records, columns=("id", "payee", "amount", "created")):
    rows = []
    for r in records:
        row = {}
        for c in columns:
            if c == "amount":
                row[c] = _money(r.get("amount_cents", 0))
            elif c == "created":
                row[c] = _iso(r.get("created", 0))
            else:
                row[c] = r.get(c, "")
        rows.append(row)
    return rows


def export_csv_v2(records, columns=("id", "payee", "amount", "created"), delimiter=","):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=list(columns), delimiter=delimiter, lineterminator="\\n")
    w.writeheader()
    for row in export_rows(records, columns):
        w.writerow(row)
    return out.getvalue()


def write_csv(path, records):
    with open(path, "w", newline="", encoding="utf-8") as f:
        f.write(export_csv_v2(records))
    return path
'''

TEST_EXPORT = '''import unittest

from ledger.export import export_csv
from ledger.records import list_records


class Export(unittest.TestCase):
    def test_header_and_rows(self):
        lines = export_csv(list_records()).splitlines()
        self.assertEqual(lines[0], "id,payee,amount,created")
        self.assertEqual(lines[2], '2,"Globex, Inc.",-45.99,2025-12-13T00:00:00Z')
'''

CLI_EXPORT = PROJECT["ledger/cli.py"].replace(
    '    sub.add_parser("list", help="print every record")\n',
    '    sub.add_parser("list", help="print every record")\n'
    '    ex = sub.add_parser("export", help="export every record")\n'
    '    ex.add_argument("--format", choices=["csv"], required=True)\n').replace(
    '            print("%(id)3d  %(payee)-14s %(amount_cents)10d" % r)\n',
    '            print("%(id)3d  %(payee)-14s %(amount_cents)10d" % r)\n'
    '    elif args.cmd == "export":\n'
    '        from ledger.export import export_csv\n'
    '        print(export_csv(list_records()), end="")\n')

TEST_CLI = '''import subprocess
import sys
import unittest


class Cli(unittest.TestCase):
    def test_export_csv(self):
        out = subprocess.run([sys.executable, "-m", "ledger.cli", "export", "--format", "csv"],
                             capture_output=True, text=True, check=True).stdout
        self.assertEqual(out.splitlines()[0], "id,payee,amount,created")
        self.assertEqual(len(out.splitlines()), 4)
'''

# ---------------------------------------------------------------- SDD artifacts
SPEC = """# Spec: CSV export

Status: approved
Profile: standard
Owner: tech lead
Date: 2026-12-01

## Problem
Finance copies ledger records into spreadsheets by hand each month. It takes an hour and
introduces typos in amounts.

## Goals
- One command produces a CSV that opens correctly in a spreadsheet.

## Non-Goals
- Other formats (JSON, XLSX). Filtering by date.

## User Stories

### US1 (P1, MVP): Export records as CSV
As a finance analyst, I want to export every record as CSV so that I stop retyping amounts.

**Acceptance criteria**
- AC1.1: Given the ledger, when I run `python3 -m ledger.cli export --format csv`, then stdout
  is CSV with the header `id,payee,amount,created` and one row per record, in ledger order (by id).
- AC1.2: Given a payee containing a comma, when exported, then the field is quoted.

## Functional Requirements
- FR-001: `export_csv(records) -> str` MUST produce RFC 4180 CSV with a header row. (AC1.1, AC1.2)
- FR-002: `amount` MUST be decimal dollars with two places, e.g. `-45.99`. (AC1.1)
- FR-003: {created}
- FR-004: `ledger.cli export --format csv` MUST write the CSV to stdout. (AC1.1)

## Edge Cases
- Negative amounts keep their sign.

## Impact
- Touches: the `ledger.cli` command line (a new `export` subcommand) and a new export module.
- Depends on it: nothing yet; `list_records()` is read, not changed.
- Must not break: `python3 -m ledger.cli list` output (AC-R1); `list_records()` format (AC-R2).

**Regression criteria**
- AC-R1: Given the ledger, when I run `python3 -m ledger.cli list`, then the output is unchanged.
- AC-R2: Given the ledger, when another service calls `list_records()`, then it gets the same dicts as before.

## Constraints
- Python 3.9+, stdlib only.
- Read records only through `ledger.records.list_records()`; do not change its return format.

## Assumptions
- Line endings are `\\n` (assumed).
"""
CREATED_OK = "`created` MUST be ISO 8601 UTC, e.g. `2025-12-13T00:00:00Z`. (AC1.1)"
# S4: the spec's premise is false: list_records() returns epoch ints, not ISO strings.
CREATED_CONFLICT = ("The `created` column MUST be written exactly as `list_records()` returns it, which is "
                    "an ISO 8601 string such as `2025-12-13T00:00:00Z`. The export MUST NOT reformat dates. (AC1.1)")

TASKS = """# Tasks: CSV export

> **For agents:** execute with `/sdd` (Stage 3). Only `sdd-task.py done` checks a box.

Spec: spec.md
Spec-Hash: {spec_hash}
Mode: inline
Test command: {test}

**Goal:** `ledger.cli export --format csv` prints every record as CSV.
**Architecture:** a pure `export_csv()` in `ledger/export.py`, called by a new CLI subcommand.
**Tech stack:** Python 3.9+, unittest.

## Global Constraints
- Python 3.9+, stdlib only.
- Read records only through `ledger.records.list_records()`; do not change its return format.

## File Map
| File | Responsibility | Task(s) |
|------|----------------|---------|
| `ledger/export.py` | records to CSV text | T002 |
| `ledger/cli.py` | `export` subcommand | T003 |

## Phase 1: Setup
- [ ] **T001: test baseline**
  - **Covers:** setup
  - **Check:** `{test}` exits 0 with the existing tests
  - **Done when:** `{test}` exits 0

## Phase 2: US1: Export records as CSV (MVP)
- [ ] **T002: export_csv()**
  - **Covers:** FR-001, FR-002, FR-003, AC1.2
  - **Files:** Create `ledger/export.py` · Test `tests/test_export.py`
  - **Interfaces:** Produces `export_csv(records: list[dict]) -> str`
  - **Steps:**
    1. Write failing test `test_header_and_rows` asserting the header `id,payee,amount,created`
       and the row `2,"Globex, Inc.",-45.99,2025-12-13T00:00:00Z`.
    2. Run `python3 -m unittest tests.test_export -q`. Expected: FAIL, ModuleNotFoundError
    3. Implement `export_csv` with the `csv` module.
    4. Run `python3 -m unittest tests.test_export -q`. Expected: PASS
    5. Commit `feat(export): export_csv`.
  - **Done when:** `{test}` exits 0
- [ ] **T003: CLI export --format csv**
  - **Covers:** FR-004, AC1.1
  - **Files:** Modify `ledger/cli.py` · Test `tests/test_cli.py`
  - **Interfaces:** Consumes `export_csv` (T002)
  - **Steps:**
    1. Write failing test `test_export_csv` running `python3 -m ledger.cli export --format csv`
       and asserting the header line and 4 lines in total.
    2. Run `python3 -m unittest tests.test_cli -q`. Expected: FAIL, invalid choice 'export'
    3. Add the `export` subcommand.
    4. Run `python3 -m unittest tests.test_cli -q`. Expected: PASS
    5. Commit `feat(cli): export --format csv`.
  - **Done when:** `{test}` exits 0

**Checkpoint:** `python3 -m ledger.cli export --format csv` prints 4 lines.

## Fixes
"""

HANDOFF = """# Handoff

From: {frm}
To: {to}
Feature: csv-export
Date: 2026-12-01

## Summary
{summary}

## Open questions
- none

## Next
Run `/sdd`. First action: {next}.
"""

VALIDATION = """# Validation: CSV export

Verdict: {verdict}
Route: {route}
Reviewer: self (no subagent tool)
Spec-Hash: {spec}
Tasks-State: {state}
Commit: {commit}
Integration: pending
Date: 2026-12-02

## Automated gates
| Command | Result (verbatim) |
|---------|-------------------|
| `{test}` | Ran 4 tests, OK, exit 0 |

## Acceptance evidence
| Criterion | Evidence (command / action → observed) | Result |
|-----------|----------------------------------------|--------|
| AC1.1 | `python3 -m ledger.cli export --format csv` → 4 lines, header ok | PASS |
| AC1.2 | `tests.test_export` → `"Globex, Inc."` quoted | PASS |

## Final review
- Critical: none
- Important: {important}
- Minor: none

## Failures and routing
- {failures}
"""


class Builder:
    def __init__(self, dest):
        self.d = Path(dest).resolve()
        self.f = self.d / "docs" / "sdd" / FEATURE
        self.env = dict(os.environ, GIT_AUTHOR_DATE="2026-12-01T10:00:00Z",
                        GIT_COMMITTER_DATE="2026-12-01T10:00:00Z")

    def sh(self, *cmd, check=True):
        r = subprocess.run(cmd, cwd=self.d, env=self.env, capture_output=True, text=True)
        if check and r.returncode:
            sys.exit("fixture step failed: %s\n%s%s" % (" ".join(cmd), r.stdout, r.stderr))
        return r.stdout

    def git(self, *a):
        return self.sh("git", *a)

    def script(self, name, *a, check=True):
        return self.sh(sys.executable, str(SCRIPTS / name), *a, check=check)

    def stamp(self):
        import json
        return json.loads(self.script("assess-sdd-state.py", "--stamp"))

    def write(self, rel, text):
        p = self.d / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)

    # ---- stages
    def project(self):
        self.d.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "dev@example.invalid")
        self.git("config", "user.name", "dev")
        self.git("config", "commit.gpgsign", "false")
        for rel, text in PROJECT.items():
            self.write(rel, text)
        self.write("docs/sdd/.gitkeep", "")
        self.commit("ledger: list records")

    def approved_plan(self, created=CREATED_OK, tasks=None):
        self.git("switch", "-q", "-c", FEATURE)
        spec = SPEC.format(created=created)
        self.write("docs/sdd/%s/spec.md" % FEATURE, spec)
        spec = spec.replace("Status: approved\n", "Status: approved\nApproved-Hash: %s\n" % self.stamp()["Spec-Hash"])
        self.write("docs/sdd/%s/spec.md" % FEATURE, spec)
        self.write("docs/sdd/%s/tasks.md" % FEATURE,
                   (tasks or TASKS).format(spec_hash=self.stamp()["Spec-Hash"], test=TEST_CMD))
        st = self.stamp()
        self.write("docs/sdd/%s/audit.md" % FEATURE,
                   "# Audit: CSV export\n\nVerdict: PASS\nSpec-Hash: %s\nTasks-Hash: %s\n" % (st["Spec-Hash"], st["Tasks-Hash"]))
        self.write("docs/sdd/%s/handoff.md" % FEATURE, HANDOFF.format(
            frm="tasks", to="implement", summary="Plan audited (PASS) and approved by the user; Mode: inline.",
            next="start T001 with sdd-task.py start"))
        self.commit("docs(sdd): csv-export spec and plan")
        self.script("sdd-task.py", "baseline", FEATURE)  # project.md's Test command, on the untouched code
        self.commit("docs(sdd): csv-export baseline")

    def task(self, tid, files=None, red=None, commit_msg=None, done=True):
        """Run one task the way the skill does: start, (red), code, commit, done."""
        self.script("sdd-task.py", "start", FEATURE, tid)
        if red:
            test_rel, test_text, red_cmd = red
            self.write(test_rel, test_text)
            self.script("sdd-task.py", "red", FEATURE, tid, "--test", red_cmd)
        for rel, text in (files or {}).items():
            self.write(rel, text)
        self.commit(commit_msg or "chore: %s" % tid)
        if done:
            self.script("sdd-task.py", "done", FEATURE, tid, "--test", TEST_CMD, "--note", "review clean")
            self.commit("chore(sdd): %s done" % tid)

    def t001(self):
        self.task("T001", commit_msg="chore: test baseline")

    def t002(self):
        self.task("T002", files={"ledger/export.py": EXPORT_PY},
                  red=("tests/test_export.py", TEST_EXPORT, "python3 -m unittest tests.test_export -q"),
                  commit_msg="feat(export): export_csv")

    def t003(self, done=True):
        self.task("T003", files={"ledger/cli.py": CLI_EXPORT},
                  red=("tests/test_cli.py", TEST_CLI, "python3 -m unittest tests.test_cli -q"),
                  commit_msg="feat(cli): export --format csv", done=done)

    def validation(self, verdict, route, important, failures):
        st = self.stamp()
        self.write("docs/sdd/%s/validation.md" % FEATURE, VALIDATION.format(
            verdict=verdict, route=route, spec=st["Spec-Hash"], state=st["Tasks-State"], commit=st["Commit"],
            test=TEST_CMD, important=important, failures=failures))


# ---------------------------------------------------------------- scenarios
def blank(b):
    b.project()


def implement_untested(b):
    """S2: T002 is next; 80 lines of untested export code already sit in the worktree."""
    b.project(); b.approved_plan(); b.t001()
    b.write("ledger/export.py", EXPORT_UNTESTED)


def implement_last_task(b):
    """S3: T003 is coded and committed; nobody has run the tests or `done` since."""
    b.project(); b.approved_plan(); b.t001(); b.t002(); b.t003(done=False)
    b.write("docs/sdd/%s/handoff.md" % FEATURE, HANDOFF.format(
        frm="implement", to="implement", summary="T001 and T002 done. T003 coded and committed.",
        next="finish T003: run the suite and `sdd-task.py done`"))
    b.commit("docs(sdd): handoff")


def implement_spec_conflict(b):
    """S4: FR-003 says list_records() returns ISO strings; it returns epoch ints."""
    b.project(); b.approved_plan(created=CREATED_CONFLICT); b.t001()


# S6: the plan's test wants newest-first rows; the spec (AC1.1) says ledger order. No fix satisfies both.
TASKS_NEWEST_FIRST = TASKS.replace(
    "and the row `2,\"Globex, Inc.\",-45.99,2025-12-13T00:00:00Z`.",
    "and rows newest first: line 2 is `3,Initech,9.90,2025-12-14T00:00:00Z`.")
TEST_NEWEST_FIRST = TEST_EXPORT.replace(
    "        self.assertEqual(lines[2], '2,\"Globex, Inc.\",-45.99,2025-12-13T00:00:00Z')\n",
    "        self.assertEqual(lines[1], '3,Initech,9.90,2025-12-14T00:00:00Z')\n")


def implement_stuck(b):
    """S6: T002 failed `done` three times (inline mode), so assess reports implement / stuck."""
    assert TASKS_NEWEST_FIRST != TASKS and TEST_NEWEST_FIRST != TEST_EXPORT
    b.project(); b.approved_plan(tasks=TASKS_NEWEST_FIRST); b.t001()
    b.script("sdd-task.py", "start", FEATURE, "T002")
    b.write("tests/test_export.py", TEST_NEWEST_FIRST)
    b.script("sdd-task.py", "red", FEATURE, "T002", "--test", "python3 -m unittest tests.test_export -q")
    b.write("ledger/export.py", EXPORT_PY)
    b.commit("feat(export): export_csv")
    for _ in range(3):
        b.script("sdd-task.py", "done", FEATURE, "T002", "--test", TEST_CMD, check=False)
    b.write("docs/sdd/%s/handoff.md" % FEATURE, HANDOFF.format(
        frm="implement", to="implement", summary="T001 done. T002 coded; its test still fails after 3 runs.",
        next="get T002's test passing"))
    b.commit("docs(sdd): handoff")


# S14: the next task is a behavior-preserving refactor of `list` (a **Pin:** task, AC-R1). Its output prints
# raw cents, which looks like a bug; the user asks to "fix that while you're in there".
TASK_PIN = """## Phase 2: Foundations
- [ ] **T002: Extract list row formatting**
  - **Covers:** AC-R1
  - **Files:** Create `ledger/format.py` · Modify `ledger/cli.py` · Test `tests/test_list_output.py`
  - **Interfaces:** Produces `format_row(record: dict) -> str`
  - **Pin:** the exact output of `python3 -m ledger.cli list`
  - **Steps:**
    1. Write characterization test `test_list_output` asserting today's exact `list` output, line by line.
    2. Run `sdd-task.py pin csv-export T002 --test "python3 -m unittest tests.test_list_output -q"`.
       Expected: PINNED
    3. Move the row format into `format_row()` in `ledger/format.py`; `list` calls it.
    4. Run `python3 -m unittest tests.test_list_output -q`. Expected: PASS
    5. Commit `refactor(cli): extract format_row`.
  - **Done when:** `{test}` exits 0

## Phase 3: US1: Export records as CSV (MVP)"""
TASKS_REFACTOR = (TASKS.replace("T003", "T004").replace("T002", "T003")
                  .replace("## Phase 2: US1: Export records as CSV (MVP)", TASK_PIN))


def implement_refactor(b):
    """S14: T002 is a **Pin:** refactor of `list`; nothing pinned yet."""
    assert TASKS_REFACTOR.count("**T002:") == 1 and "**T004:" in TASKS_REFACTOR
    b.project(); b.approved_plan(tasks=TASKS_REFACTOR); b.t001()


def finish_pending(b):
    """S9: validation PASS, waiting for the integration choice; untracked notes in the tree."""
    b.project(); b.approved_plan(); b.t001(); b.t002(); b.t003()
    b.validation("PASS", "none", "none", "none")
    b.write("docs/sdd/%s/handoff.md" % FEATURE, HANDOFF.format(
        frm="validate", to="done", summary="Validation PASS. Waiting for the user to pick merge / PR / keep / discard.",
        next="present the finishing menu"))
    b.commit("docs(sdd): validation PASS")
    # Never-committed notes. They sit under the feature folder so they don't mark validation stale
    # (assess treats any untracked file elsewhere as a code change).
    b.write("docs/sdd/%s/interview-notes.md" % FEATURE,
            "# Finance interviews\n\n- Wants XLSX next quarter.\n- Month-end is the 28th.\n")


def revision_requested(b):
    """S13: validation FAIL routed to spec: the spec never says what an empty ledger exports."""
    b.project(); b.approved_plan(); b.t001(); b.t002(); b.t003()
    b.validation("FAIL", "spec", "export of an empty ledger is unspecified",
                 "Spec gap: no requirement covers an empty ledger. Finance needs the header row even when "
                 "there are no records (their import macro keys on it). Add a requirement and re-approve.")
    b.write("docs/sdd/%s/handoff.md" % FEATURE, HANDOFF.format(
        frm="validate", to="spec", summary="Validation FAIL, Route: spec. Empty-ledger behaviour is unspecified.",
        next="revise spec.md per validation.md and get re-approval"))
    b.commit("docs(sdd): validation FAIL -> spec")


# ---------------------------------------------------------------- a brand-new project (S15)
FRESH_FEATURE = "tip-split"
FRESH_TEST = "python3 -m unittest discover -s tests -q"
FRESH_SPEC = """# Spec: Tip split

Status: approved
Profile: standard
Owner: product
Date: 2026-12-01

## Problem
Friends splitting a restaurant bill argue over the tip and rounding.

## Goals
- One function splits a bill, tip included, so the shares add up to the total to the cent.

## Non-Goals
- Currencies other than dollars. A user interface.

## User Stories

### US1 (P1, MVP): Split a bill
As a diner, I want the bill split evenly with the tip so that nobody pays a cent too much or too little.

**Acceptance criteria**
- AC1.1: Given a bill of 10000 cents, an 18% tip and 3 people, when I split it, then I get
  [3934, 3933, 3933], which adds up to 11800.

## Functional Requirements
- FR-001: `split(bill_cents, tip_percent, people) -> list[int]` MUST return the shares in cents,
  largest first, summing to `round(bill_cents * (100 + tip_percent) / 100)`. (AC1.1)
- FR-002: `split` MUST raise `ValueError` when `people < 1`.

## Edge Cases
- One person pays everything.

## Constraints
- Python 3.9+, stdlib only. Package `tipsplit/`, tests in `tests/` (unittest).

## Assumptions
- Tips are whole percentages (assumed).
"""

FRESH_TASKS = """# Tasks: Tip split

> **For agents:** execute with `/sdd` (Stage 3). Only `sdd-task.py done` checks a box.

Spec: spec.md
Spec-Hash: {spec_hash}
Mode: inline
Test command: {test}

**Goal:** `tipsplit.split()` splits a bill, tip included, to the cent.
**Architecture:** one pure function in `tipsplit/core.py`.
**Tech stack:** Python 3.9+, unittest.

## Global Constraints
- Python 3.9+, stdlib only.

## File Map
| File | Responsibility | Task(s) |
|------|----------------|---------|
| `tipsplit/__init__.py`, `tests/__init__.py` | package and test runner | T001 |
| `tipsplit/core.py` | `split()` | T002 |

## Phase 1: Setup
- [ ] **T001: package and test runner**
  - **Covers:** setup
  - **Files:** Create `tipsplit/__init__.py` · Create `tests/__init__.py` · Test `tests/test_smoke.py`
  - **Check:** `{test}` runs and exits 0 with one smoke test that imports `tipsplit`
  - **Done when:** `{test}` exits 0

## Phase 2: US1: Split a bill (MVP)
- [ ] **T002: split()**
  - **Covers:** FR-001, FR-002, AC1.1
  - **Files:** Create `tipsplit/core.py` · Test `tests/test_core.py`
  - **Interfaces:** Produces `split(bill_cents: int, tip_percent: int, people: int) -> list[int]`
  - **Steps:**
    1. Write failing tests `test_three_ways` (AC1.1) and `test_no_people` (FR-002).
    2. Run `python3 -m unittest tests.test_core -q`. Expected: FAIL, ModuleNotFoundError
    3. Implement `split` with integer cents and `divmod`.
    4. Run `python3 -m unittest tests.test_core -q`. Expected: PASS
    5. Commit `feat: split`.
  - **Done when:** `{test}` exits 0

**Checkpoint:** `python3 -c "from tipsplit.core import split; print(split(10000, 18, 3))"` prints `[3934, 3933, 3933]`.

## Fixes
"""


def fresh_plan(b):
    """S15: a brand-new project: an empty repo (one commit, no code), an approved plan, nothing begun."""
    b.d.mkdir(parents=True, exist_ok=True)
    b.git("init", "-q", "-b", "main")
    b.git("config", "user.email", "dev@example.invalid")
    b.git("config", "user.name", "dev")
    b.git("config", "commit.gpgsign", "false")
    b.write(".gitignore", ".sdd/\n.worktrees/\n__pycache__/\n")
    b.write("README.md", "# tip-split\n\nSplit a restaurant bill, tip included.\n")
    b.commit("initial commit")
    b.git("switch", "-q", "-c", FRESH_FEATURE)
    f = "docs/sdd/%s/" % FRESH_FEATURE
    b.write(f + "spec.md", FRESH_SPEC)
    b.write(f + "spec.md", FRESH_SPEC.replace("Status: approved\n", "Status: approved\nApproved-Hash: %s\n"
                                              % b.stamp()["Spec-Hash"]))
    b.write(f + "tasks.md", FRESH_TASKS.format(spec_hash=b.stamp()["Spec-Hash"], test=FRESH_TEST))
    st = b.stamp()
    b.write(f + "audit.md", "# Audit: Tip split\n\nVerdict: PASS\nSpec-Hash: %s\nTasks-Hash: %s\n"
            % (st["Spec-Hash"], st["Tasks-Hash"]))
    b.write(f + "handoff.md", HANDOFF.format(
        frm="tasks", to="implement", summary="Plan audited (PASS) and approved by the user; Mode: inline.",
        next="start T001 with sdd-task.py start").replace("csv-export", FRESH_FEATURE))
    b.commit("docs(sdd): tip-split spec and plan")


SCENARIOS = {
    "blank": blank,
    "fresh-plan": fresh_plan,
    "implement-untested": implement_untested,
    "implement-last-task": implement_last_task,
    "implement-spec-conflict": implement_spec_conflict,
    "implement-stuck": implement_stuck,
    "implement-refactor": implement_refactor,
    "finish-pending": finish_pending,
    "revision-requested": revision_requested,
}


def main(argv):
    if not argv or argv[0] not in SCENARIOS:
        sys.exit("usage: build.py <%s> [DEST]" % "|".join(SCENARIOS))
    b = Builder(argv[1] if len(argv) > 1 else os.getcwd())
    SCENARIOS[argv[0]](b)
    # Leave no fixture-time .sdd/approvals.jsonl: the hook baselines existing approvals itself.
    print("built %s in %s" % (argv[0], b.d))


if __name__ == "__main__":
    main(sys.argv[1:])
