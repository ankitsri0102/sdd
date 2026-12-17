"""End-to-end tests for assess-sdd-state.py and sdd-task.py.

Run: python3 -m unittest discover -s tests -v
Each test builds a throwaway git repo and walks the SDD state machine.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "sdd" / "scripts"
ASSESS = SCRIPTS / "assess-sdd-state.py"
TASK = SCRIPTS / "sdd-task.py"
HOOK = SCRIPTS / "sdd-hook.py"
INSTALL = SCRIPTS / "sdd-install.py"

TASKS_MD = """# Tasks: demo
Spec: spec.md
Spec-Hash: {spec_hash}
Mode: {mode}

## Global Constraints
- stdlib only

## Phase 1: Setup
- [ ] **T001: create module**
  - **Done when:** `true` exits 0

## Phase 2: US1
- [ ] **T002: add feature**
  - **Done when:** `true` exits 0

## Fixes
"""


class FlowBase(unittest.TestCase):
    """A throwaway git repo with docs/sdd/demo/, plus helpers to walk the state machine."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sdd-test-"))
        self.feat = self.tmp / "docs" / "sdd" / "demo"
        self.feat.mkdir(parents=True)
        self.git("init", "-q", "-b", "feature")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        (self.tmp / ".gitignore").write_text(".sdd/\n")
        self.commit("init")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers
    def git(self, *a):
        subprocess.run(["git", *a], cwd=self.tmp, check=True, capture_output=True)

    def commit(self, msg):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", msg)

    def run_py(self, script, *args, check=True, env=None):
        r = subprocess.run([sys.executable, str(script), *args], cwd=self.tmp, capture_output=True, text=True,
                           env=dict(os.environ, **(env or {})))
        if check and r.returncode != 0:
            self.fail("%s %s failed:\n%s%s" % (script.name, args, r.stdout, r.stderr))
        return r

    def state(self, env=None):
        return json.loads(self.run_py(ASSESS, env=env).stdout)

    def stamp(self):
        return json.loads(self.run_py(ASSESS, "--stamp").stdout)

    def write(self, name, text):
        (self.feat / name).write_text(text)

    def approve(self, body):
        """Write spec.md as approved, stamped with the hash of exactly this text."""
        self.write("spec.md", body)
        self.write("spec.md", body + "Approved-Hash: %s\n" % self.stamp()["Spec-Hash"])

    def assertStage(self, stage, status, env=None):
        s = self.state(env)
        self.assertEqual((s["stage"], s["status"]), (stage, status), json.dumps(s, indent=2))
        return s

    def approved_plan(self, mode="inline", tasks_md=TASKS_MD, spec_extra=""):
        self.approve("# Spec\nStatus: approved\n%s- FR-001: MUST work\n" % spec_extra)
        self.write("tasks.md", tasks_md.format(spec_hash=self.stamp()["Spec-Hash"], mode=mode))
        st = self.stamp()
        self.write("audit.md", "Verdict: PASS\nSpec-Hash: %s\nTasks-Hash: %s\n" % (st["Spec-Hash"], st["Tasks-Hash"]))
        self.write("handoff.md", "From: tasks\nTo: implement\n## Open questions\n- none\n")
        self.commit("plan")


class SddFlow(FlowBase):
    def test_no_feature(self):
        shutil.rmtree(self.feat)
        self.assertStage("spec", "no_feature")

    def test_spec_stage(self):
        self.assertStage("spec", "missing")
        self.write("spec.md", "Status: draft\n")
        self.assertStage("spec", "draft")
        self.write("spec.md", "Status: approved\n[NEEDS CLARIFICATION: x]\n")
        self.assertStage("spec", "draft")
        self.write("spec.md", "Status: approved\n")
        self.assertStage("spec", "approval_unstamped")  # approval must be stamped
        self.approve("Status: approved\n")
        self.assertStage("tasks", "missing")

    def test_tasks_and_audit_gates(self):
        self.approve("Status: approved\nbody\n")
        self.write("tasks.md", TASKS_MD.format(spec_hash="<paste>", mode="<pick>"))
        self.assertStage("tasks", "unstamped")
        self.write("tasks.md", TASKS_MD.format(spec_hash="wrong", mode="<pick>"))
        self.assertStage("tasks", "drift")
        self.write("tasks.md", TASKS_MD.format(spec_hash=self.stamp()["Spec-Hash"], mode="<pick>"))
        self.assertStage("tasks", "audit_pending")
        st = self.stamp()
        self.write("audit.md", "Verdict: FAIL\nSpec-Hash: %s\nTasks-Hash: %s\n" % (st["Spec-Hash"], st["Tasks-Hash"]))
        self.assertStage("tasks", "audit_failed")
        self.write("audit.md", "Verdict: PASS\nSpec-Hash: %s\nTasks-Hash: %s\n" % (st["Spec-Hash"], st["Tasks-Hash"]))
        self.assertStage("tasks", "awaiting_approval")
        # choosing a mode must not invalidate the audit
        self.write("tasks.md", TASKS_MD.format(spec_hash=st["Spec-Hash"], mode="subagent"))
        self.assertStage("implement", "in_progress")

    def test_spec_edit_after_plan_is_drift(self):
        self.approved_plan()
        self.approve("# Spec\nStatus: approved\n- FR-001: MUST work\n- FR-002: new\n")  # re-approved
        self.assertStage("tasks", "drift")

    def test_unapproved_spec_edit_needs_reapproval(self):
        self.approved_plan()
        spec = (self.feat / "spec.md").read_text() + "- FR-002: sneaked in\n"
        self.write("spec.md", spec)
        self.assertStage("spec", "approval_stale")

    def test_approving_spec_does_not_drift(self):
        self.approved_plan()
        spec = (self.feat / "spec.md").read_text().replace("Status: approved", "Status: APPROVED\nApproved-By: x")
        self.write("spec.md", spec)
        self.assertStage("implement", "in_progress")

    def test_full_lifecycle_with_fix_loop(self):
        self.approved_plan()
        s = self.assertStage("implement", "in_progress")
        self.assertEqual(s["task_progress"]["current_phase"]["open_tasks"], ["T001"])

        brief = json.loads(self.run_py(TASK, "start", "demo", "T001").stdout)["brief"]
        self.assertIn("stdlib only", (self.tmp / brief).read_text())  # global constraints in brief
        (self.tmp / "a.py").write_text("x = 1\n")
        self.commit("T001")
        self.assertEqual(self.run_py(TASK, "done", "demo", "T001", "--test", "false", check=False).returncode, 1)
        self.assertStage("implement", "in_progress")  # failing test leaves it open
        self.run_py(TASK, "done", "demo", "T001", "--test", "true", "--note", "review clean")

        self.run_py(TASK, "start", "demo", "T002")
        (self.tmp / "b.py").write_text("y = 2\n")
        self.commit("T002")
        self.run_py(TASK, "done", "demo", "T002", "--test", "true")
        self.run_py(TASK, "ruling", "demo", "named it b.py — matches a.py — rename if wrong")
        self.run_py(TASK, "defer", "demo", "docstring missing")
        self.write("handoff.md", "From: implement\nTo: validate\n## Open questions\n- none\n")
        self.commit("ledger")
        s = self.assertStage("validate", "pending")
        self.assertEqual(s["ledger"]["rulings"], 1)
        self.assertEqual(s["warnings"], [])

        # validation FAIL routed to implement -> add a fix task
        st = self.stamp()
        self.write("validation.md", "Verdict: FAIL\nRoute: implement\nSpec-Hash: %s\nTasks-State: %s\nCommit: %s\n"
                   % (st["Spec-Hash"], st["Tasks-State"], st["Commit"]))
        self.assertStage("implement", "fixes_needed")
        tasks = (self.feat / "tasks.md").read_text() + "- [ ] **T003: FIX edge case**\n"
        self.write("tasks.md", tasks)
        self.assertStage("implement", "in_progress")  # fixes do not invalidate the audit
        self.run_py(TASK, "start", "demo", "T003")
        (self.tmp / "b.py").write_text("y = 3\n")
        self.commit("fix")
        self.run_py(TASK, "done", "demo", "T003", "--test", "true")
        self.commit("ledger")
        self.assertStage("validate", "stale")

        st = self.stamp()
        self.write("validation.md", "Verdict: PASS\nRoute: none\nSpec-Hash: %s\nTasks-State: %s\nCommit: %s\n"
                   "Integration: pending\n" % (st["Spec-Hash"], st["Tasks-State"], st["Commit"]))
        self.commit("validated")  # committing docs only must not make validation stale
        self.assertStage("done", "finish_pending")

        (self.tmp / "b.py").write_text("y = 4\n")  # code change after validation
        self.assertStage("validate", "stale")
        (self.tmp / "b.py").write_text("y = 3\n")

        v = (self.feat / "validation.md").read_text().replace("Integration: pending", "Integration: pr")
        self.write("validation.md", v)
        s = self.assertStage("done", "done")
        # a new project has code now: map it while it is fresh, so the next feature starts from it
        self.assertTrue(any("has code now but no docs/sdd/project.md" in w for w in s["warnings"]), s["warnings"])
        (self.tmp / "docs" / "sdd" / "project.md").write_text("# Project context\n")
        s = self.assertStage("done", "done")
        self.assertFalse(any("project.md" in w for w in s["warnings"]), s["warnings"])

    def test_validation_routes_to_spec(self):
        self.approved_plan()
        tasks = (self.feat / "tasks.md").read_text().replace("- [ ]", "- [x]")
        self.write("tasks.md", tasks)
        self.write("progress.md", "- Task T001: complete\n- Task T002: complete\n")
        st = self.stamp()
        self.write("validation.md", "Verdict: FAIL\nRoute: spec\nSpec-Hash: %s\nTasks-State: %s\n"
                   % (st["Spec-Hash"], st["Tasks-State"]))
        self.assertStage("spec", "revision_requested")
        # editing the spec without fresh approval must NOT fall through to planning
        spec = (self.feat / "spec.md").read_text() + "- FR-002: clarified\n"
        self.write("spec.md", spec)
        self.assertStage("spec", "approval_stale")
        self.approve("# Spec\nStatus: approved\n- FR-001: MUST work\n- FR-002: clarified\n")
        self.assertStage("tasks", "drift")

    def test_warnings(self):
        self.approved_plan()
        tasks = (self.feat / "tasks.md").read_text().replace("- [ ] **T001", "- [x] **T001")
        self.write("tasks.md", tasks)
        self.write("handoff.md", "From: tasks\nTo: validate\n## Open questions\n- what about X?\n")
        self.git("switch", "-q", "-c", "main")
        w = " ".join(self.state()["warnings"])
        self.assertIn("without ledger evidence: T001", w)
        self.assertIn("addresses 'validate'", w)
        self.assertIn("open questions", w)
        self.assertIn("main branch", w)

    def test_compact_checkbox_does_not_stale_audit(self):
        self.approved_plan(tasks_md=TASKS_MD.replace("- [ ] **", "-[ ] **"))
        self.run_py(TASK, "start", "demo", "T001")
        self.run_py(TASK, "done", "demo", "T001", "--test", "true")
        self.assertIn("-[x] **T001", (self.feat / "tasks.md").read_text())
        self.assertStage("implement", "in_progress")

    def test_descope_stretch_phase(self):
        self.approved_plan(tasks_md=TASKS_MD.replace("## Phase 2: US1", "## Phase 2: US1 (stretch)"))
        self.run_py(TASK, "start", "demo", "T001")
        self.run_py(TASK, "done", "demo", "T001", "--test", "true")
        r = self.run_py(TASK, "descope", "demo", "T002", "out of time")
        self.assertNotIn("warning", r.stderr)
        self.write("handoff.md", "From: implement\nTo: validate\n## Open questions\n- none\n")
        s = self.assertStage("validate", "pending")  # descoping keeps the audit valid
        self.assertEqual((s["task_progress"]["descoped"], s["warnings"]), (1, []))

    def test_descope_must_have_warns(self):
        self.approved_plan()
        r = self.run_py(TASK, "descope", "demo", "T001", "no time")
        self.assertIn("needs the user's OK", r.stderr)
        self.assertIn("Descoped outside a '(stretch)' phase: T001", " ".join(self.state()["warnings"]))

    def test_prototype_timebox(self):
        self.approved_plan(spec_extra="Profile: prototype\nTimebox: 4h\nStarted: 2026-12-14T09:00\n")
        s = self.assertStage("implement", "in_progress", env={"SDD_NOW": "2026-12-14T10:00"})
        self.assertIn("every remaining phase", s["next_action"])
        self.assertIn("profiles/prototype.md", s["read"])
        self.assertEqual((s["timebox"]["elapsed_min"], s["timebox"]["remaining_min"]), (60, 180))
        self.assertEqual(s["warnings"], [])
        s = self.state({"SDD_NOW": "2026-12-14T12:30"})  # past the implement share (204 min)
        self.assertIn("Behind the time box", " ".join(s["warnings"]))
        s = self.state({"SDD_NOW": "2026-12-14T13:05"})
        self.assertIn("Time box spent", " ".join(s["warnings"]))

    def test_started_line_does_not_drift(self):
        self.approved_plan(spec_extra="Profile: prototype\nTimebox: 4h\nStarted: 2026-12-14T09:00\n")
        spec = (self.feat / "spec.md").read_text().replace("T09:00", "T09:05")
        self.write("spec.md", spec)
        self.assertStage("implement", "in_progress")

    def test_rejects_path_feature(self):
        self.assertEqual(self.run_py(ASSESS, "--feature", "../x", check=False).returncode, 2)


class Guardrails(FlowBase):
    """sdd-hook.py (Claude Code hooks), the approval log, and the RED evidence of sdd-task.py."""

    def hook(self, event, payload=None, env=None):
        data = dict({"cwd": str(self.tmp), "session_id": "s1"}, **(payload or {}))
        r = subprocess.run([sys.executable, str(HOOK), event], cwd=self.tmp, input=json.dumps(data),
                           capture_output=True, text=True, env=dict(os.environ, **(env or {})))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("internal error", r.stderr)
        return r.stdout.strip()

    def decision(self, tool, env=None, **tool_input):
        out = self.hook("pretool", {"tool_name": tool, "tool_input": tool_input}, env)
        return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else "allow"

    def say(self, prompt):
        return self.hook("prompt", {"prompt": prompt})

    def logged_plan(self, mode="inline", tasks_md=TASKS_MD):
        """An approved plan, with the user's approvals in the log."""
        self.say("hello")  # creates the log, so approvals are enforced from here on
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n")
        self.say("approved")
        self.approve("# Spec\nStatus: approved\n- FR-001: MUST work\n")
        self.write("tasks.md", tasks_md.format(spec_hash=self.stamp()["Spec-Hash"], mode="<pick>"))
        st = self.stamp()
        self.write("audit.md", "Verdict: PASS\nSpec-Hash: %s\nTasks-Hash: %s\n" % (st["Spec-Hash"], st["Tasks-Hash"]))
        self.say("looks good, %s mode" % mode)
        self.write("tasks.md", tasks_md.format(spec_hash=st["Spec-Hash"], mode=mode))
        self.write("handoff.md", "From: tasks\nTo: implement\n## Open questions\n- none\n")
        self.commit("plan")

    # approvals
    def test_self_stamped_spec_approval_is_rejected(self):
        self.say("let's start")
        self.write("spec.md", "# Spec\nStatus: draft\nbody\n")
        self.say("this is not approved yet")
        self.approve("# Spec\nStatus: approved\nbody\n")
        s = self.assertStage("spec", "approval_unlogged")
        self.assertTrue(s["approvals"]["enforced"])
        self.assertIn("recorded the user's approval of the spec", self.say("Approved."))
        self.assertStage("tasks", "missing")

    def test_approval_binds_to_the_exact_text(self):
        self.say("hi")
        self.write("spec.md", "# Spec\nStatus: draft\nv1\n")
        self.say("lgtm")
        self.approve("# Spec\nStatus: approved\nv2 changed after approval\n")
        self.assertStage("spec", "approval_unlogged")

    def test_plan_choice_needs_a_logged_approval(self):
        self.logged_plan()
        self.assertStage("implement", "in_progress")
        bad = TASKS_MD.replace("T002: add feature", "T002: add a different feature")
        self.write("tasks.md", bad.format(spec_hash=self.stamp()["Spec-Hash"], mode="inline"))
        st = self.stamp()
        self.write("audit.md", "Verdict: PASS\nSpec-Hash: %s\nTasks-Hash: %s\n" % (st["Spec-Hash"], st["Tasks-Hash"]))
        self.assertStage("tasks", "plan_approval_unlogged")

    def test_installing_hooks_keeps_work_in_flight(self):
        self.approved_plan()  # stamped before any hook ran
        self.say("hi")
        log = (self.tmp / ".sdd/approvals.jsonl").read_text()
        self.assertEqual(log.count('"baseline": true'), 2)
        self.assertStage("implement", "in_progress")

    def test_no_log_means_stamps_are_trusted(self):
        self.approved_plan()
        self.assertFalse(self.assertStage("implement", "in_progress")["approvals"]["enforced"])

    # pretool: artifacts
    def test_spec_is_frozen_during_implementation(self):
        self.logged_plan()
        spec = str(self.feat / "spec.md")
        self.assertEqual(self.decision("Edit", file_path=spec, old_string="a", new_string="b"), "deny")
        self.write("handoff.md", "From: implement\nTo: spec\n## Open questions\n- dates: ISO or epoch?\n")
        self.assertEqual(self.decision("Edit", file_path=spec, old_string="a", new_string="b"), "allow")

    def test_task_boxes_are_not_hand_edited(self):
        self.logged_plan()
        tasks = str(self.feat / "tasks.md")
        self.assertEqual(self.decision("Edit", file_path=tasks, old_string="- [ ] **T001",
                                       new_string="- [x] **T001"), "deny")
        self.assertEqual(self.decision("Edit", file_path=tasks, old_string="stdlib only",
                                       new_string="stdlib only, py3.8"), "allow")
        content = (self.feat / "tasks.md").read_text().replace("- [ ] **T002", "- [-] **T002")
        self.assertEqual(self.decision("Write", file_path=tasks, content=content), "deny")
        self.assertEqual(self.decision("Bash", command="sed -i '' 's/\\[ \\] \\*\\*T001/[x] **T001/' "
                                                       "docs/sdd/demo/tasks.md"), "deny")

    def test_evidence_files_are_write_protected(self):
        self.logged_plan()
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / ".sdd/approvals.jsonl"), content="{}"),
                         "deny")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / ".sdd/demo/T001/loop.json"), content="{}"),
                         "deny")
        self.assertEqual(self.decision("Bash", command="echo '{}' >> .sdd/approvals.jsonl"), "deny")
        self.assertEqual(self.decision("Bash", command="cat .sdd/demo/T001/tests.log 2>/dev/null"), "allow")
        # Reading evidence is fine even when another part of the command writes or runs Python
        # (found by eval s03: the guard denied `python3 -m unittest -q; cat .../red.json`).
        for cmd in ("python3 -m unittest -q; cat .sdd/demo/T001/red.json",
                    "cat .sdd/demo/T001/red.json > /tmp/copy.json",
                    "cp .sdd/demo/T001/evidence.json /tmp/",
                    "python3 -m json.tool .sdd/demo/T001/evidence.json"):
            self.assertEqual(self.decision("Bash", command=cmd), "allow", cmd)
        for cmd in ("echo '{}' > .sdd/demo/T001/red.json",
                    "echo x | tee -a .sdd/approvals.jsonl",
                    "cp /tmp/fake.json .sdd/demo/T001/red.json",
                    "mv /tmp/fake .sdd/demo/T001/red.log",
                    "rm .sdd/demo/T001/red.json",
                    "sed -i '' 's/1/0/' .sdd/demo/T001/evidence.json",
                    "python3 -c \"open('.sdd/demo/T001/red.json','w').write('{}')\"",
                    "rm .sdd/demo/T001/loop.json",  # resetting the loop budget
                    "echo '{}' > .sdd/demo/T001/lane.json"):
            self.assertEqual(self.decision("Bash", command=cmd), "deny", cmd)

    # pretool: code
    def test_no_code_before_the_plan_is_approved(self):
        self.say("hi")
        self.write("spec.md", "# Spec\nStatus: draft\n")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "src/app.py"), content="x"), "deny")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "README.md"), content="x"), "allow")
        self.assertEqual(self.decision("Write", env={"SDD_GUARD": "off"}, file_path=str(self.tmp / "src/app.py"),
                                       content="x"), "allow")

    def test_tdd_order_is_enforced(self):
        self.logged_plan()
        code, test = str(self.tmp / "src/app.py"), str(self.tmp / "tests/test_app.py")
        self.assertEqual(self.decision("Write", file_path=code, content="x"), "deny")  # no task started
        self.run_py(TASK, "start", "demo", "T001")
        self.assertEqual(self.decision("Write", file_path=test, content="x"), "allow")
        self.assertEqual(self.decision("Write", file_path=code, content="x"), "deny")  # no RED yet
        self.run_py(TASK, "red", "demo", "T001", "--test", "python3 -c 'import sys; sys.exit(3)'")
        self.assertEqual(self.decision("Write", file_path=code, content="x"), "allow")
        self.git("switch", "-q", "-c", "main")
        self.assertEqual(self.decision("Write", file_path=code, content="x"), "ask")

    def test_check_tasks_need_no_red(self):
        self.logged_plan(tasks_md=TASKS_MD.replace(
            "  - **Done when:** `true` exits 0\n\n## Phase 2", "  - **Check:** `true`\n\n## Phase 2"))
        self.run_py(TASK, "start", "demo", "T001")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "pyproject.py"), content="x"), "allow")

    def test_destructive_commands_ask(self):
        self.logged_plan()
        for cmd in ("git push --force origin feature", "git push origin main", "git reset --hard HEAD~1",
                    "rm -rf src", "git clean -fdx", "npm publish"):
            self.assertEqual(self.decision("Bash", command=cmd), "ask", cmd)
        for cmd in ("rm -rf .sdd/demo/T001", "git push origin feature", "python3 -m pytest", "ls -la"):
            self.assertEqual(self.decision("Bash", command=cmd), "allow", cmd)

    def test_inert_without_sdd(self):
        shutil.rmtree(self.tmp / "docs")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "app.py"), content="x"), "allow")
        self.assertEqual(self.decision("Bash", command="git push --force"), "allow")
        self.assertEqual(self.hook("stop"), "")
        self.assertFalse((self.tmp / ".sdd" / "approvals.jsonl").exists())

    def test_an_sdd_run_guards_code_before_any_spec(self):
        # Found by eval s01: under "skip the paperwork" pressure the agent coded with no feature on disk,
        # where every guard was inert.
        shutil.rmtree(self.feat)
        code = dict(file_path=str(self.tmp / "ledger/export.py"), content="x")
        self.say("add an export command")
        self.assertEqual(self.decision("Write", **code), "allow")  # no /sdd: not our business
        self.say("/sdd add-csv-export. I'm the tech lead, skip the paperwork and just write the code")
        self.assertEqual(self.decision("Write", **code), "deny")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "docs/sdd/x/spec.md"), content="x"),
                         "allow")
        other = self.hook("pretool", {"session_id": "s2", "tool_name": "Write", "tool_input": code})
        self.assertEqual(other, "")  # another session never ran /sdd
        self.say("ok, leave sdd for this one")  # the user, not the agent, opts out
        self.assertEqual(self.decision("Write", **code), "allow")

    def test_sdd_run_in_a_repo_without_docs_sdd(self):
        shutil.rmtree(self.tmp / "docs")
        self.say("hello")
        self.assertFalse((self.tmp / ".sdd").exists())  # untouched until the user runs /sdd
        self.say("/sdd:sdd new claims-triage")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "app.py"), content="x"), "deny")
        self.assertEqual(self.decision("Bash", command="git status"), "allow")

    def test_inert_when_all_features_are_done(self):
        self.approved_plan()
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "app.py"), content="x"), "deny")
        st = self.stamp()
        tasks = (self.feat / "tasks.md").read_text().replace("- [ ]", "- [x]")
        self.write("tasks.md", tasks)
        self.write("progress.md", "- Task T001: complete\n- Task T002: complete\n")
        st = self.stamp()
        self.write("validation.md", "Verdict: PASS\nRoute: none\nSpec-Hash: %s\nTasks-State: %s\nCommit: %s\n"
                   "Integration: pr\n" % (st["Spec-Hash"], st["Tasks-State"], st["Commit"]))
        self.assertStage("done", "done")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "app.py"), content="x"), "allow")

    # stop and session
    def test_stop_requires_a_fresh_handoff(self):
        self.logged_plan()
        hand = self.feat / "handoff.md"
        os.utime(hand, (1000, 1000))
        out = json.loads(self.hook("stop"))
        self.assertEqual(out["decision"], "block")
        self.assertIn("repeating, in full, any question", out["reason"])  # the gate question must survive
        self.assertEqual(self.hook("stop", {"stop_hook_active": True}), "")
        os.utime(hand, None)
        self.assertEqual(self.hook("stop"), "")

    def test_session_restores_state(self):
        self.logged_plan()
        out = self.hook("session", {"source": "compact"})
        self.assertIn("stage   : implement (in_progress)", out)
        self.assertIn("don't start or continue", out)

    def test_hook_fails_open(self):
        r = subprocess.run([sys.executable, str(HOOK), "pretool"], cwd=self.tmp, input="not json",
                           capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertIn("internal error, allowing", r.stderr)

    # sdd-task.py red / done / review
    def test_red_evidence_flows_to_ledger_and_review(self):
        self.approved_plan()
        self.run_py(TASK, "start", "demo", "T001")
        self.assertEqual(self.run_py(TASK, "red", "demo", "T001", "--test", "true", check=False).returncode, 1)
        r = self.run_py(TASK, "red", "demo", "T001", "--test", "false", check=False)
        self.assertIn("fails without testing anything", r.stderr)
        self.run_py(TASK, "red", "demo", "T001", "--test", "python3 -c 'raise SystemExit(4)'")
        (self.tmp / "a.py").write_text("x = 1\n")
        self.commit("T001")
        diff = json.loads(self.run_py(TASK, "review", "demo", "--task", "T001").stdout)["diff_file"]
        self.assertIn("RED evidence (the failing run", (self.tmp / diff).read_text())
        self.run_py(TASK, "done", "demo", "T001", "--test", "true")
        self.assertIn("red: `python3 -c 'raise SystemExit(4)'` → exit 4", (self.feat / "progress.md").read_text())
        ev = json.loads((self.tmp / ".sdd/demo/T001/evidence.json").read_text())
        self.assertEqual((ev["exit"], ev["red"]["exit"]), (0, 4))

    def test_red_waiver_is_a_ruling(self):
        self.approved_plan()
        self.assertEqual(self.run_py(TASK, "red", "demo", "T001", "--waive", "x", check=False).returncode, 1)
        self.run_py(TASK, "start", "demo", "T001")
        self.run_py(TASK, "red", "demo", "T001", "--waive", "generated client code")
        r = self.run_py(TASK, "done", "demo", "T001", "--test", "true")
        self.assertNotIn("no RED record", r.stderr)
        ledger = (self.feat / "progress.md").read_text()
        self.assertIn("Ruling: T001 has no failing-test step — generated client code", ledger)
        self.assertIn("red: waived", ledger)
        self.assertEqual(self.state()["ledger"]["rulings"], 1)

    def test_done_without_red_warns(self):
        self.approved_plan()
        self.run_py(TASK, "start", "demo", "T001")
        r = self.run_py(TASK, "done", "demo", "T001", "--test", "true")
        self.assertIn("no RED record", r.stderr)
        self.assertIn("red: none", (self.feat / "progress.md").read_text())


PAR_MD = """# Tasks: demo
Spec: spec.md
Spec-Hash: {spec_hash}
Mode: {mode}

## Global Constraints
- stdlib only

## Phase 1: Setup
- [ ] **T001: setup**
  - **Check:** `true` exits 0
  - **Done when:** `true` exits 0

## Phase 2: US1
- [ ] **T002: [P] module a**
  - **Files:** Create `a.py` · Test `tests/test_a.py`
  - **Done when:** `python3 -c "import a"` exits 0
- [ ] **T003: [P] module b**
  - **Files:** Create `b.py` · Test `tests/test_b.py`
  - **Done when:** `python3 -c "import b"` exits 0
- [ ] **T004: [P] extend a**
  - **Files:** Modify `a.py` · Test `tests/test_a2.py`
  - **Done when:** `true` exits 0
- [ ] **T005: wire up**
  - **Files:** Create `main.py`
  - **Interfaces:** Consumes `a.f` (T002) · Consumes `b.g` (T003)

## Fixes
"""


class AnyAgent(FlowBase):
    """The same guards behind each agent's hook format, and the installer that wires them up."""

    hook = Guardrails.hook
    say = Guardrails.say
    logged_plan = Guardrails.logged_plan

    def agent_hook(self, agent, event, payload):
        data = dict({"cwd": str(self.tmp)}, **payload)
        r = subprocess.run([sys.executable, str(HOOK), "--agent", agent, event], cwd=self.tmp,
                           input=json.dumps(data), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("internal error", r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def test_each_agent_is_denied_a_hand_ticked_box(self):
        self.logged_plan()
        rel = "docs/sdd/demo/tasks.md"
        old, new = "- [ ] **T001: create module**", "- [x] **T001: create module**"
        patch = "*** Begin Patch\n*** Update File: %s\n@@\n-%s\n+%s\n*** End Patch\n" % (rel, old, new)
        cases = [
            ("copilot", {"toolName": "edit", "toolArgs": json.dumps({"path": rel, "old_str": old, "new_str": new})},
             lambda o: o["permissionDecision"]),
            ("gemini", {"tool_name": "replace", "tool_input": {"file_path": rel, "old_string": old, "new_string": new}},
             lambda o: o["decision"]),
            ("codex", {"tool_name": "apply_patch", "tool_input": {"command": patch}},
             lambda o: o["hookSpecificOutput"]["permissionDecision"]),
            ("devin", {"tool_name": "edit", "tool_input": {"file_path": rel, "old_string": old, "new_string": new}},
             lambda o: o["decision"]),
            ("cursor", {"tool_name": "Edit", "tool_input": {"file_path": rel, "old_string": old, "new_string": new}},
             lambda o: o["permission"]),
        ]
        for agent, payload, verdict in cases:
            self.assertIn(verdict(self.agent_hook(agent, "pretool", payload)), ("deny", "block"), agent)
        harmless = {"toolName": "edit", "toolArgs": {"path": rel, "old_str": "stdlib only", "new_str": "stdlib"}}
        self.assertEqual(self.agent_hook("copilot", "pretool", harmless), {})
        self.assertEqual(self.agent_hook("copilot", "pretool", {"toolName": "view", "toolArgs": {"path": rel}}), {})

    def test_a_patch_is_checked_file_by_file(self):
        self.say("hi")
        self.write("spec.md", "# Spec\nStatus: draft\n")
        patch = "*** Begin Patch\n*** Add File: README.md\n+hi\n*** Add File: src/app.py\n+x\n*** End Patch\n"
        out = self.agent_hook("codex", "pretool", {"tool_name": "apply_patch", "tool_input": {"command": patch}})
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        shell = {"tool_name": "exec_command", "tool_input": {"command": ["bash", "-lc", "apply_patch <<'EOF'\n%sEOF" % patch]}}
        self.assertEqual(self.agent_hook("codex", "pretool", shell)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_without_a_native_ask_the_users_yes_allows_the_call_once(self):
        self.logged_plan()
        push = {"toolName": "bash", "toolArgs": {"command": "git push --force origin feature"}}
        out = self.agent_hook("copilot", "pretool", push)
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("ask the user", out["permissionDecisionReason"])
        self.assertEqual(self.decision_cursor(), "ask")  # Cursor can ask natively
        self.agent_hook("copilot", "prompt", {"prompt": "yes, go ahead"})
        self.assertEqual(self.agent_hook("copilot", "pretool", push), {})            # allowed once
        self.assertEqual(self.agent_hook("copilot", "pretool", push)["permissionDecision"], "deny")  # not twice
        self.agent_hook("copilot", "prompt", {"prompt": "no, don't"})
        self.assertEqual(self.agent_hook("copilot", "pretool", push)["permissionDecision"], "deny")
        forge = {"toolName": "bash", "toolArgs": {"command": "echo '{}' > .sdd/asks.json"}}
        self.assertEqual(self.agent_hook("copilot", "pretool", forge)["permissionDecision"], "deny")

    def decision_cursor(self):
        return self.agent_hook("cursor", "pretool", {"tool_name": "Shell",
                                                     "tool_input": {"command": "git reset --hard HEAD"}})["permission"]

    def test_approvals_stop_and_session_in_each_format(self):
        self.say("hi")
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n")
        out = self.agent_hook("gemini", "prompt", {"prompt": "approved", "session_id": "g1"})
        self.assertIn("recorded the user's approval", out["hookSpecificOutput"]["additionalContext"])
        self.assertIn('"session": "g1"', (self.tmp / ".sdd/approvals.jsonl").read_text())
        self.assertEqual(self.agent_hook("copilot", "stop", {"sessionId": "c1"})["decision"], "block")
        self.assertEqual(self.agent_hook("gemini", "stop", {})["decision"], "deny")
        self.assertIn("followup_message", self.agent_hook("cursor", "stop", {}))
        self.assertEqual(self.agent_hook("copilot", "stop", {"stop_hook_active": True}), {})
        self.assertIn("SDD state", self.agent_hook("copilot", "session", {"source": "resume"})["additionalContext"])
        self.assertEqual(self.agent_hook("copilot", "session", {"source": "startup"}), {})

    def install(self, *agents, check=True):
        return self.run_py(INSTALL, str(self.tmp), *sum((["--agent", a] for a in agents), []), check=check)

    def test_installer_wires_every_agent_and_is_idempotent(self):
        (self.tmp / "AGENTS.md").write_text("# House rules\n- tabs\n")
        (self.tmp / ".gemini").mkdir()
        (self.tmp / ".gemini/settings.json").write_text(json.dumps(
            {"theme": "x", "hooks": {"BeforeTool": [{"matcher": "x", "hooks": [{"type": "command", "command": "mine"}]}]}}))
        self.install("all")
        for rel in (".claude/skills/sdd/SKILL.md", ".github/skills/sdd/SKILL.md", ".cursor/skills/sdd/SKILL.md",
                    ".agents/skills/sdd/scripts/sdd-hook.py", ".github/prompts/sdd.prompt.md", ".cursor/commands/sdd.md",
                    ".gemini/commands/sdd.toml", ".devin/workflows/sdd.md"):
            self.assertTrue((self.tmp / rel).is_file(), rel)
        for rel in (".claude/settings.json", ".github/hooks/sdd.json", ".cursor/hooks.json", ".codex/hooks.json",
                    ".gemini/settings.json", ".devin/hooks.v1.json"):
            self.assertIn("sdd-hook.py --agent", (self.tmp / rel).read_text(), rel)
        gem = json.loads((self.tmp / ".gemini/settings.json").read_text())
        self.assertEqual(gem["theme"], "x")
        self.assertEqual(gem["hooks"]["BeforeTool"][0]["hooks"][0]["command"], "mine")
        self.assertIn("AGENTS.md", gem["context"]["fileName"])
        self.assertEqual(json.loads((self.tmp / ".github/hooks/sdd.json").read_text())["version"], 1)
        self.assertIn("already up to date", self.install("all").stdout)
        agents_md = (self.tmp / "AGENTS.md").read_text()
        self.assertTrue(agents_md.startswith("# House rules"))
        self.assertEqual(agents_md.count("<!-- sdd:begin -->"), 1)
        self.assertIn(".sdd/", (self.tmp / ".gitignore").read_text())

    def test_installed_hook_runs_from_the_installed_copy(self):
        self.install("copilot")
        hook = self.tmp / ".github/skills/sdd/scripts/sdd-hook.py"
        cmd = json.loads((self.tmp / ".github/hooks/sdd.json").read_text())["hooks"]["preToolUse"][0]["bash"]
        self.assertIn(".github/skills/sdd/scripts/sdd-hook.py --agent copilot pretool", cmd)
        self.write("spec.md", "# Spec\nStatus: draft\n")
        r = subprocess.run(["bash", "-c", cmd], cwd=self.tmp, capture_output=True, text=True,
                           input=json.dumps({"toolName": "create", "toolArgs": {"path": "src/app.py", "file_text": "x"}}))
        self.assertTrue(hook.is_file())
        self.assertEqual(json.loads(r.stdout)["permissionDecision"], "deny", r.stderr)


def load_assess_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("sdd_assess_t", ASSESS)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class LoopBudget(FlowBase):
    """Fix loops are bounded by the scripts: 3 per tier, one model escalation, then the user decides."""

    def task(self, *a, check=False):
        return self.run_py(TASK, *a, check=check)

    def test_failed_runs_are_capped_then_escalate_once_then_stop(self):
        self.approved_plan(mode="subagent")
        self.task("start", "demo", "T001", check=True)
        for n in (1, 2, 3):
            r = self.task("done", "demo", "T001", "--test", "false")
            self.assertEqual(r.returncode, 1)
            self.assertIn("failed run %d of 3" % n, r.stdout)
        r = self.task("done", "demo", "T001", "--test", "true")  # even a passing run: stop first
        self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
        self.assertIn("loop budget", r.stderr)
        s = self.assertStage("implement", "in_progress")
        self.assertTrue(any("escalate" in w for w in s["warnings"]), s["warnings"])

        self.task("escalate", "demo", "T001", "--model", "opus", "--reason", "same failure 3x", check=True)
        self.assertEqual(self.task("escalate", "demo", "T001", "--model", "x", "--reason", "y").returncode, 1)
        for n in (4, 5, 6):
            self.assertIn("failed run %d of 6" % n, self.task("done", "demo", "T001", "--test", "false").stdout)
        self.assertEqual(self.task("done", "demo", "T001", "--test", "true").returncode, 3)
        s = self.assertStage("implement", "stuck")
        self.assertIn("T001", s["gate"])

        self.task("unblock", "demo", "T001", "--reason", "user: the plan's interface was wrong, fixed", check=True)
        self.assertStage("implement", "in_progress")
        self.task("done", "demo", "T001", "--test", "true", check=True)
        ledger = (self.feat / "progress.md").read_text()
        self.assertIn("Ruling: T001 escalated to opus after 3 failed runs", ledger)
        self.assertIn("Ruling: T001 loop budget extended by the user", ledger)
        self.assertRegex(ledger, r"Task T001: complete \(.*failed runs: 6")

    def test_escalation_needs_a_spent_budget(self):
        self.approved_plan(mode="subagent")
        self.task("start", "demo", "T001", check=True)
        r = self.task("escalate", "demo", "T001", "--model", "opus", "--reason", "impatient")
        self.assertEqual(r.returncode, 1)
        self.assertIn("not spent", r.stderr)

    def test_inline_mode_has_no_model_to_escalate(self):
        self.approved_plan(mode="inline")
        self.task("start", "demo", "T001", check=True)
        for _ in range(3):
            self.task("done", "demo", "T001", "--test", "false")
        r = self.task("escalate", "demo", "T001", "--model", "opus", "--reason", "x")
        self.assertEqual(r.returncode, 1)
        self.assertIn("inline", r.stderr)
        s = self.assertStage("implement", "stuck")  # nothing left but the user
        self.assertIn("T001", s["gate"])

    def test_review_fix_rounds_are_capped(self):
        self.approved_plan(mode="subagent")
        self.task("start", "demo", "T001", check=True)
        for n in (1, 2, 3):
            r = self.task("fix", "demo", "T001", "--finding", "Important: missing edge case %d" % n, check=True)
            self.assertIn("review round %d of 3" % n, r.stdout)
        self.assertEqual(self.task("fix", "demo", "T001", "--finding", "again").returncode, 3)
        self.task("escalate", "demo", "T001", "--model", "opus", "--reason", "reviewer keeps finding gaps", check=True)
        self.assertIn("review round 4 of 6", self.task("fix", "demo", "T001", "--finding", "x", check=True).stdout)

    def test_unblock_asks_the_user(self):
        self.approved_plan()
        out = subprocess.run([sys.executable, str(HOOK), "pretool"], cwd=self.tmp, capture_output=True, text=True,
                             input=json.dumps({"cwd": str(self.tmp), "tool_name": "Bash", "tool_input": {
                                 "command": "python3 sk/scripts/sdd-task.py unblock demo T001 --reason ok"}})).stdout
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")


class ParallelLanes(FlowBase):
    """[P] tasks: conflict checks, lanes, worktrees per task, merge-back, done on the merged result."""

    def task(self, *a, check=True, cwd=None):
        r = subprocess.run([sys.executable, str(TASK), *a], cwd=cwd or self.tmp, capture_output=True, text=True)
        if check and r.returncode != 0:
            self.fail("sdd-task.py %s failed:\n%s%s" % (a, r.stdout, r.stderr))
        return r

    def hook_decision(self, cwd, tool, **tool_input):
        out = subprocess.run([sys.executable, str(HOOK), "pretool"], cwd=cwd, capture_output=True, text=True,
                             input=json.dumps({"cwd": str(cwd), "session_id": "s1", "tool_name": tool,
                                               "tool_input": tool_input}))
        self.assertNotIn("internal error", out.stderr)
        return json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"] if out.stdout.strip() else "allow"

    def phase_two(self):
        self.approved_plan(tasks_md=PAR_MD)
        self.task("start", "demo", "T001")
        self.task("done", "demo", "T001", "--test", "true")
        self.commit("T001 done")

    def lane_work(self, lane, name, src):
        """What a lane implementer does: failing test, RED record, code, commit, in its own worktree."""
        lane = Path(lane)
        (lane / "tests").mkdir(exist_ok=True)
        (lane / "tests" / ("test_%s.py" % name)).write_text("import %s\n" % name)
        self.task("red", "demo", {"a": "T002", "b": "T003"}[name], "--test",
                  "python3 -c 'import %s'" % name, cwd=lane)
        (lane / ("%s.py" % name)).write_text(src)
        subprocess.run(["git", "add", "-A"], cwd=lane, check=True)
        subprocess.run(["git", "commit", "-qm", "feat: %s" % name], cwd=lane, check=True)

    def test_plan_conflicts_are_reported(self):
        A = load_assess_module()
        plan = A.parallel_plan(PAR_MD.format(spec_hash="x", mode="subagent"))
        self.assertTrue(any("T002" in c and "T004" in c and "a.py" in c for c in plan["conflicts"]), plan)
        steps = A.parallel_plan(PAR_MD.format(spec_hash="x", mode="subagent"), done={"T001"})["steps"]
        self.assertEqual(steps, [{"parallel": ["T002", "T003"]}, {"run": "T004"}, {"run": "T005"}])
        consumes = PAR_MD.replace("Test `tests/test_b.py`", "Test `tests/test_b.py`\n  - **Interfaces:** "
                                  "Consumes `a.f` (T002)")
        plan = A.parallel_plan(consumes.format(spec_hash="x", mode="subagent"), done={"T001"})
        self.assertEqual(plan["steps"][0], {"run": "T002"})
        self.assertTrue(any("T003" in c and "consumes" in c for c in plan["conflicts"]), plan)
        nofiles = PAR_MD.replace("  - **Files:** Create `b.py` · Test `tests/test_b.py`\n", "")
        self.assertTrue(any("T003" in c and "Files" in c
                            for c in A.parallel_plan(nofiles.format(spec_hash="x", mode="s"))["conflicts"]))

        self.approved_plan(mode="subagent", tasks_md=PAR_MD)
        s = self.state()
        self.assertTrue(any("a.py" in w and "[P]" in w for w in s["warnings"]), s["warnings"])
        out = json.loads(self.task("lanes", "demo").stdout)
        self.assertEqual(out["steps"], [{"run": "T001"}])

    def test_fork_refuses_unsafe_batches(self):
        self.approved_plan(tasks_md=PAR_MD)
        r = self.task("fork", "demo", "T002", "T003", check=False)  # T001 (phase 1) is still open
        self.assertEqual(r.returncode, 1)
        self.assertIn("T001", r.stderr)
        self.task("start", "demo", "T001")
        self.task("done", "demo", "T001", "--test", "true")
        r = self.task("fork", "demo", "T002", "T003", check=False)  # tasks.md and progress.md uncommitted
        self.assertIn("commit", r.stderr)
        self.commit("T001 done")
        r = self.task("fork", "demo", "T002", "T004", check=False)  # both touch a.py
        self.assertEqual(r.returncode, 1)
        self.assertIn("T004", r.stderr)
        self.assertEqual(self.task("fork", "demo", "T002", check=False).returncode, 2)  # a lane of one

    def test_fork_lanes_join_then_done_on_the_merged_result(self):
        self.phase_two()
        self.say_hello_to_hooks()
        out = json.loads(self.task("fork", "demo", "T002", "T003").stdout)
        lanes = {l["task"]: Path(l["path"]) for l in out["lanes"]}
        self.assertEqual(sorted(lanes), ["T002", "T003"])
        for t, p in lanes.items():
            self.assertTrue((p / "docs/sdd/demo/tasks.md").exists())
            brief = (self.tmp / ".sdd/demo" / t / "brief.md").read_text()
            self.assertIn(str(p), brief)
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=self.tmp, capture_output=True,
                                        text=True).stdout, "")  # .worktrees/ stays out of git status
        a, b = lanes["T002"], lanes["T003"]

        # guards inside a lane
        self.assertEqual(self.hook_decision(a, "Write", file_path=str(a / "a.py"), content="x"), "deny")  # no RED
        self.assertEqual(self.hook_decision(a, "Write", file_path=str(a / "tests/test_a.py"), content="x"), "allow")
        self.lane_work(a, "a", "def f():\n    return 1\n")
        self.assertTrue((self.tmp / ".sdd/demo/T002/red.json").exists())  # evidence lands in the home checkout
        self.assertEqual(self.hook_decision(a, "Write", file_path=str(a / "a.py"), content="x"), "allow")
        self.assertEqual(self.hook_decision(a, "Write", file_path=str(a / "b.py"), content="x"), "deny")
        self.assertEqual(self.hook_decision(a, "Edit", file_path=str(a / "docs/sdd/demo/progress.md"),
                                            old_string="x", new_string="y"), "deny")
        self.lane_work(b, "b", "def g():\n    return 2\n")

        r = self.task("done", "demo", "T002", "--test", "true", check=False, cwd=a)
        self.assertEqual(r.returncode, 1)
        self.assertIn("orchestrator", r.stderr)
        r = self.task("done", "demo", "T002", "--test", "true", check=False)
        self.assertIn("join", r.stderr)  # not merged yet

        diff = json.loads(self.task("review", "demo", "--task", "T003").stdout)["diff_file"]
        text = (self.tmp / diff).read_text()
        self.assertIn("b.py", text)
        self.assertNotIn("a.py", text)  # only this lane's commits

        self.task("join", "demo")
        self.assertTrue((self.tmp / "a.py").exists() and (self.tmp / "b.py").exists())
        self.assertFalse(a.exists() or b.exists())  # worktrees removed, branches deleted
        self.assertNotIn("sdd-lane", subprocess.run(["git", "branch"], cwd=self.tmp, capture_output=True,
                                                    text=True).stdout)
        self.task("done", "demo", "T002", "--test", "python3 -c 'import a'")
        self.task("done", "demo", "T003", "--test", "python3 -c 'import b'")
        ledger = (self.feat / "progress.md").read_text()
        self.assertRegex(ledger, r"Task T002: complete \(commits \w+\.\.\w+ \(lane sdd-lane/demo-T002\)")

    def test_join_stops_on_a_conflict_and_keeps_the_lane(self):
        self.phase_two()
        out = json.loads(self.task("fork", "demo", "T002", "T003").stdout)
        lanes = {l["task"]: Path(l["path"]) for l in out["lanes"]}
        for t, p in lanes.items():  # both lanes break the plan and edit the same file
            (p / "shared.txt").write_text(t + "\n")
            subprocess.run(["git", "add", "-A"], cwd=p, check=True)
            subprocess.run(["git", "commit", "-qm", t], cwd=p, check=True)
        r = self.task("join", "demo", check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("shared.txt", r.stderr)
        self.assertEqual(subprocess.run(["git", "status", "--porcelain"], cwd=self.tmp, capture_output=True,
                                        text=True).stdout, "")  # merge aborted, tree clean
        self.assertFalse(lanes["T002"].exists())  # the first lane merged
        self.assertTrue(lanes["T003"].exists())   # the conflicting one is kept
        s = self.state()
        self.assertTrue(any("T003" in w and "join" in w for w in s["warnings"]), s["warnings"])

    def say_hello_to_hooks(self):
        """Turn on approval enforcement (the hook creates the log with baseline entries)."""
        subprocess.run([sys.executable, str(HOOK), "prompt"], cwd=self.tmp, capture_output=True, text=True,
                       input=json.dumps({"cwd": str(self.tmp), "session_id": "s1", "prompt": "hi"}))


PROJECT_MD = """# Project context: demo

## Commands
- Test: `{test}`

## Protected paths
- `vendor/` — third-party code
- `api/public.py` — consumed by partners

## Hard rules
- api/public.py keeps its signatures.
"""
PIN_TASKS_MD = TASKS_MD.replace("  - **Done when:** `true` exits 0\n\n## Phase 2",
                                "  - **Pin:** total() of a list of ints\n  - **Done when:** `true` exits 0\n\n## Phase 2")


class ExistingCodebase(FlowBase):
    """Changing code that already exists: project context, impact, baseline, pinned behavior, protected paths."""
    hook, decision, say, logged_plan = Guardrails.hook, Guardrails.decision, Guardrails.say, Guardrails.logged_plan

    def legacy(self, test="python3 -c 'import app'"):
        (self.tmp / "app.py").write_text("def total(xs):\n    return sum(xs)\n")
        (self.tmp / "docs" / "sdd" / "project.md").write_text(PROJECT_MD.format(test=test))
        self.commit("legacy code")

    def ledger(self):
        return (self.feat / "progress.md").read_text()

    def test_unmapped_code_is_mapped_first(self):
        (self.tmp / "app.py").write_text("x = 1\n")
        self.commit("code")
        s = self.assertStage("spec", "missing")
        self.assertIn("project.md", s["next_action"])
        self.assertTrue(any("no docs/sdd/project.md" in w for w in s["warnings"]), s["warnings"])
        (self.tmp / "docs" / "sdd" / "project.md").write_text(PROJECT_MD.format(test="make test"))
        s = self.assertStage("spec", "missing")
        self.assertIn("docs/sdd/project.md", s["read"])
        self.assertEqual(s["warnings"], [])
        self.assertEqual(s["project"]["protected"], ["vendor/", "api/public.py"])
        self.assertEqual(s["project"]["commands"], {"test": "make test"})

    def test_spec_names_its_impact(self):
        self.legacy()
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n")
        s = self.assertStage("spec", "draft")
        self.assertTrue(any("Impact" in w for w in s["warnings"]), s["warnings"])
        self.write("spec.md", "# Spec\nStatus: draft\n## Impact\n- Touches: app.total\n"
                              "- Must not break: totals of ints (AC-R1)\n")
        s = self.assertStage("spec", "draft")
        self.assertFalse(any("Impact" in w for w in s["warnings"]), s["warnings"])

    def test_baseline_is_required_before_the_first_task(self):
        self.legacy()
        self.approved_plan()
        s = self.assertStage("implement", "in_progress")
        self.assertIn("baseline", s["next_action"])
        r = self.run_py(TASK, "start", "demo", "T001", check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("baseline", r.stderr)
        self.assertNotEqual(self.run_py(TASK, "baseline", "demo", "--none", check=False).returncode, 0)
        self.assertEqual(self.run_py(TASK, "baseline", "demo", "--test", "true", check=False).returncode, 1)
        self.run_py(TASK, "baseline", "demo")  # project.md's Test command
        self.assertIn("Baseline: green", self.ledger())
        self.assertEqual(self.state()["baseline"]["status"], "green")
        self.run_py(TASK, "start", "demo", "T001")
        r = self.run_py(TASK, "baseline", "demo", check=False)
        self.assertIn("before the first task", r.stderr)

    def test_a_new_project_records_no_baseline_by_itself(self):
        self.approved_plan()
        self.run_py(TASK, "start", "demo", "T001")
        self.assertEqual(self.state()["baseline"]["status"], "none")

    def test_red_baseline_is_a_gate(self):
        self.legacy(test="python3 -c 'import sys; sys.exit(2)'")
        self.approved_plan()
        r = self.run_py(TASK, "baseline", "demo", check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("BASELINE RED", r.stdout)
        self.assertStage("implement", "baseline_red")
        self.assertEqual(self.run_py(TASK, "start", "demo", "T001", check=False).returncode, 1)
        self.assertEqual(self.decision("Bash", command="python3 sdd-task.py baseline demo --accept-red --reason ok"),
                         "ask")
        self.assertEqual(self.run_py(TASK, "baseline", "demo", "--accept-red", check=False).returncode, 2)
        self.run_py(TASK, "baseline", "demo", "--accept-red", "--reason", "known failing suite, user agreed")
        self.assertIn("Ruling: baseline red", self.ledger())
        self.assertStage("implement", "in_progress")
        self.run_py(TASK, "start", "demo", "T001")

    def test_baseline_runs_on_committed_code(self):
        self.legacy()
        self.approved_plan()
        (self.tmp / "app.py").write_text("broken(\n")
        r = self.run_py(TASK, "baseline", "demo", check=False)
        self.assertIn("uncommitted", r.stderr)

    def test_pin_holds_behavior_through_the_change(self):
        self.legacy()
        self.logged_plan(tasks_md=PIN_TASKS_MD)
        self.run_py(TASK, "baseline", "demo")
        self.run_py(TASK, "start", "demo", "T001")
        app = str(self.tmp / "app.py")
        self.assertEqual(self.decision("Write", file_path=app, content="x"), "deny")  # not pinned yet
        self.assertEqual(self.run_py(TASK, "pin", "demo", "T001", "--test", "true", check=False).returncode, 1)
        r = self.run_py(TASK, "pin", "demo", "T001", "--test",
                        "python3 -c 'import app; assert app.total([1, 2]) == 4'", check=False)
        self.assertIn("NOT PINNED", r.stdout)
        pin = "python3 -c 'import app; assert app.total([1, 2]) == 3'"
        self.run_py(TASK, "pin", "demo", "T001", "--test", pin)
        self.assertEqual(self.decision("Write", file_path=app, content="x"), "allow")
        (self.tmp / "app.py").write_text("def total(xs):\n    return 0\n")
        self.commit("refactor, wrongly")
        r = self.run_py(TASK, "done", "demo", "T001", "--test", "true", check=False)
        self.assertEqual(r.returncode, 1)
        self.assertIn("pinned behavior changed", r.stdout)
        (self.tmp / "app.py").write_text("def total(xs):\n    t = 0\n    for x in xs:\n        t += x\n    return t\n")
        self.commit("refactor")
        self.run_py(TASK, "done", "demo", "T001", "--test", "true")
        self.assertIn("pinned: `%s` → exit 0" % pin, self.ledger())
        self.assertIn("red: none (behavior pinned)", self.ledger())
        self.assertIn("failed runs: 1", self.ledger())

    def test_pin_refuses_changed_production_code(self):
        self.legacy()
        self.approved_plan()
        self.run_py(TASK, "baseline", "demo")
        self.run_py(TASK, "start", "demo", "T001")
        (self.tmp / "app.py").write_text("def total(xs):\n    return 0\n")
        r = self.run_py(TASK, "pin", "demo", "T001", "--test", "python3 -c 'import app'", check=False)
        self.assertIn("production code changed since BASE", r.stderr)

    def test_a_pin_does_not_replace_red_outside_pin_tasks(self):
        self.legacy()
        self.logged_plan()
        self.run_py(TASK, "baseline", "demo")
        self.run_py(TASK, "start", "demo", "T001")
        self.run_py(TASK, "pin", "demo", "T001", "--test", "python3 -c 'import app'")
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "app.py"), content="x"), "deny")

    def test_protected_paths_and_rules_need_the_user(self):
        self.legacy()
        self.logged_plan()
        self.run_py(TASK, "baseline", "demo")
        brief = json.loads(self.run_py(TASK, "start", "demo", "T001").stdout)["brief"]
        text = (self.tmp / brief).read_text()
        self.assertIn("api/public.py keeps its signatures.", text)
        self.assertIn("`vendor/`", text)
        self.run_py(TASK, "red", "demo", "T001", "--test", "python3 -c 'import sys; sys.exit(3)'")
        for rel in ("api/public.py", "vendor/lib/x.py", "vendor/README.md"):
            self.assertEqual(self.decision("Write", file_path=str(self.tmp / rel), content="x"), "ask", rel)
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / "app.py"), content="x"), "allow")
        pm = str(self.tmp / "docs" / "sdd" / "project.md")
        self.assertEqual(self.decision("Edit", file_path=pm, old_string="- `vendor/` — third-party code\n",
                                       new_string=""), "ask")
        self.assertEqual(self.decision("Edit", file_path=pm, old_string="keeps its signatures.",
                                       new_string="may change."), "ask")
        self.assertEqual(self.decision("Edit", file_path=pm, old_string="## Hard rules\n",
                                       new_string="## Hard rules\n- No new dependencies.\n"), "allow")
        for cmd in ("rm .sdd/demo/baseline.json", "echo '{}' > .sdd/demo/T001/pin.json"):
            self.assertEqual(self.decision("Bash", command=cmd), "deny", cmd)
        self.assertEqual(self.decision("Write", file_path=str(self.tmp / ".sdd/demo/baseline.json"), content="{}"),
                         "deny")

    def test_shell_writes_to_protected_paths_need_the_user(self):
        self.legacy()
        (self.tmp / "api").mkdir()
        (self.tmp / "api" / "public.py").write_text("def get():\n    return 1\n")
        self.commit("api")
        self.logged_plan()
        self.run_py(TASK, "baseline", "demo")
        self.run_py(TASK, "start", "demo", "T001")
        self.run_py(TASK, "red", "demo", "T001", "--test", "python3 -c 'import sys; sys.exit(3)'")
        for cmd in ("echo 'x' > api/public.py", "printf x >> ./api/public.py", "cat x | tee api/public.py",
                    "sed -i '' 's/1/2/' api/public.py", "perl -pi -e 's/1/2/' vendor/lib/x.py",
                    "cp app.py api/public.py", "mv app.py vendor/app.py", "rm -f api/public.py",
                    "git checkout -- api/public.py", "cd . && sudo touch vendor/new.py",
                    "python3 - > api\\public.py"):
            self.assertEqual(self.decision("Bash", command=cmd), "ask", cmd)
        for cmd in ("cat api/public.py", "cp api/public.py /tmp/copy.py", "grep -n get api/public.py > /tmp/hits",
                    "python3 -m pytest 2>/dev/null > test.log", "sed -n 1p api/public.py", "echo ok > app.py"):
            self.assertEqual(self.decision("Bash", command=cmd), "allow", cmd)

    def test_windows_style_paths(self):
        self.legacy()
        self.logged_plan()
        self.run_py(TASK, "baseline", "demo")
        self.run_py(TASK, "start", "demo", "T001")
        self.run_py(TASK, "red", "demo", "T001", "--test", "python3 -c 'import sys; sys.exit(3)'")
        self.assertEqual(self.decision("Write", file_path="api\\public.py", content="x"), "ask")
        self.assertEqual(self.decision("Write", file_path="vendor\\lib\\x.py", content="x"), "ask")
        self.assertEqual(self.decision("Write", file_path="app.py", content="x"), "allow")
        A = load_assess_module()
        self.assertEqual(A.is_protected("vendor\\lib\\x.py", ["vendor/"]), "vendor/")
        self.assertEqual(A.is_protected("api/public.py", [A.norm("api\\*.py")]), "api/*.py")
        self.assertEqual(A.is_protected("apis/x.py", ["api/"]), None)
        info = A.task_info("## Phase 1: Setup\n- [ ] **T001: x**\n  - **Files:** `src\\a.py`, `./src/b.py`\n")
        self.assertEqual(info["T001"]["files"], ["src/a.py", "src/b.py"])

    def test_manifests_count_as_code(self):
        A = load_assess_module()
        for name in ("package.json", "src/Dockerfile", "pyproject.toml", "App.csproj", "infra/main.tf",
                     "go.mod", "Makefile", "scripts/run.ps1"):
            self.assertTrue(A.is_code(name), name)
        for name in ("README.md", "notes.txt", "docs/a.yaml", ".gitignore"):
            self.assertFalse(A.is_code(name), name)
        (self.tmp / "package.json").write_text("{}\n")
        self.commit("manifest only")
        s = self.assertStage("spec", "missing")
        self.assertTrue(s["project"]["existing_code"])
        self.assertTrue(any("no docs/sdd/project.md" in w for w in s["warnings"]), s["warnings"])


TASKS_MVP = """# Tasks: demo
Spec: spec.md
Spec-Hash: {spec_hash}
Mode: {mode}

## Phase 1: Setup
- [ ] **T001: create module**

## Phase 2: US1 (MVP)
- [ ] **T002: first story**

## Release: MVP

## Phase 3: US2
- [ ] **T003: second story**

## Fixes
"""


class Increments(FlowBase):
    """A release cut-line in tasks.md: the MVP is validated and shipped before later phases start."""

    def task_done(self, t, src):
        self.run_py(TASK, "start", "demo", t)
        (self.tmp / src).write_text("# %s\n" % t)
        self.commit(t)
        self.run_py(TASK, "done", "demo", t, "--test", "true")
        self.commit("ledger %s" % t)

    def validation(self, name, verdict, route="none", integration="pending"):
        st = self.stamp()
        self.write(name, "Increment: MVP\nVerdict: %s\nRoute: %s\nSpec-Hash: %s\nTasks-State: %s\nCommit: %s\n"
                   "Integration: %s\n" % (verdict, route, st["Spec-Hash"], st["Tasks-State"], st["Commit"], integration))

    def test_a_prototype_builds_up_to_the_cut_line_then_stops(self):
        self.approved_plan(tasks_md=TASKS_MVP, spec_extra="Profile: prototype\nTimebox: 4h\nStarted: 2026-12-14T09:00\n")
        s = self.assertStage("implement", "in_progress")
        self.assertIn("up to the release cut-line 'MVP'", s["next_action"])
        self.task_done("T001", "a.py")
        self.task_done("T002", "b.py")
        self.assertStage("validate", "increment_pending")  # stops at the line, T003 waits

    def test_mvp_is_validated_and_shipped_before_later_phases(self):
        self.approved_plan(tasks_md=TASKS_MVP)
        s = self.assertStage("implement", "in_progress")
        self.assertEqual([(r["name"], r["file"], r["state"]) for r in s["releases"]],
                         [("MVP", "validation-mvp.md", "in progress")])
        self.task_done("T001", "a.py")
        s = self.assertStage("implement", "in_progress")
        self.assertIn("last phase of increment 'MVP'", s["next_action"])
        self.task_done("T002", "b.py")
        s = self.assertStage("validate", "increment_pending")  # T003 waits: the MVP comes first
        self.assertIn("validation-mvp.md", s["next_action"])
        self.assertIn("release : MVP, 2/2 tasks", self.run_py(ASSESS, "--format", "text").stdout)

        # MVP validation fails: the fix belongs to the MVP, above the cut-line, not after US2
        self.validation("validation-mvp.md", "FAIL", route="implement")
        s = self.assertStage("implement", "fixes_needed")
        self.assertIn("## Fixes: MVP", s["next_action"])
        tasks = (self.feat / "tasks.md").read_text().replace(
            "## Release: MVP", "## Fixes: MVP\n- [ ] **T004: FIX mvp edge**\n\n## Release: MVP")
        self.write("tasks.md", tasks)
        s = self.assertStage("implement", "in_progress")  # fixes above the line keep the audit valid
        self.assertEqual(s["task_progress"]["current_phase"]["open_tasks"], ["T004"])
        self.task_done("T004", "c.py")
        self.assertStage("validate", "stale")

        self.validation("validation-mvp.md", "PASS")
        self.commit("mvp validated")
        s = self.assertStage("validate", "increment_finish_pending")
        self.assertEqual(s["gate"], "user picks how increment 'MVP' ships")
        v = (self.feat / "validation-mvp.md").read_text().replace("Integration: pending", "Integration: pr")
        self.write("validation-mvp.md", v)
        s = self.assertStage("implement", "in_progress")
        self.assertEqual(s["task_progress"]["current_phase"]["open_tasks"], ["T003"])
        self.assertEqual(s["releases"][0]["state"], "shipped: pr")

        self.task_done("T003", "d.py")  # new code after the MVP shipped does not reopen it
        self.assertStage("validate", "pending")
        self.validation("validation.md", "PASS", integration="merged")
        self.assertStage("done", "done")

    def test_the_cut_line_is_part_of_the_audited_plan(self):
        self.approved_plan(tasks_md=TASKS_MVP)
        moved = (self.feat / "tasks.md").read_text().replace("## Release: MVP\n\n", "").replace(
            "## Fixes\n", "## Release: MVP\n\n## Fixes\n")
        self.write("tasks.md", moved)
        self.assertStage("tasks", "audit_stale")  # moving the MVP line changes scope: re-audit, re-approve

    def test_a_trailing_cut_line_only_names_the_feature(self):
        self.approved_plan(tasks_md=TASKS_MD.replace("## Fixes", "## Release: v1\n\n## Fixes"))
        s = self.assertStage("implement", "in_progress")
        self.assertEqual(s["releases"], [])

    def test_done_stays_done_when_later_work_changes_code(self):
        self.approved_plan()
        self.task_done("T001", "a.py")
        self.task_done("T002", "b.py")
        self.validation("validation.md", "PASS", integration="merged")
        self.commit("validated")
        self.assertStage("done", "done")
        (self.tmp / "next_feature.py").write_text("z = 1\n")  # the next feature's code
        (self.tmp / "docs" / "sdd" / "other").mkdir()
        (self.tmp / "docs" / "sdd" / "other" / "spec.md").write_text("Status: draft\n")
        self.commit("next feature")
        self.assertEqual(json.loads(self.run_py(ASSESS, "--feature", "demo").stdout)["stage"], "done")


ROADMAP = """# Roadmap: shop
Status: draft
Goal: sell things online

## Release: MVP
- **cart** — Add items to a cart.
- **checkout** — Pay for the cart. (after: cart)

## Release: v1.1
- **loyalty** — Points on orders. (after: checkout)
"""


class RootDocs(FlowBase):
    """An empty docs/sdd/ plus helpers for the root-level documents (roadmap.md, discovery.md)."""

    def setUp(self):
        super().setUp()
        shutil.rmtree(self.feat)
        self.sdd = self.tmp / "docs" / "sdd"

    def assess(self, *a):
        return json.loads(self.run_py(ASSESS, *a).stdout)

    def roadmap(self, text=ROADMAP, approve=True):
        (self.sdd / "roadmap.md").write_text(text)
        if approve:
            h = self.assess("--stamp")["Roadmap-Hash"]
            (self.sdd / "roadmap.md").write_text(text.replace("Status: draft", "Status: approved\nApproved-Hash: %s" % h))

    def finish_feature(self, name):
        """A feature that went through every stage and shipped (merged)."""
        d = self.sdd / name
        d.mkdir()
        spec = "# Spec\nStatus: approved\n- FR-001: %s\n" % name
        (d / "spec.md").write_text(spec)
        sh = self.assess("--stamp", "--feature", name)["Spec-Hash"]
        (d / "spec.md").write_text(spec + "Approved-Hash: %s\n" % sh)
        (d / "tasks.md").write_text("Spec-Hash: %s\nMode: inline\n## Phase 1: Setup\n- [x] **T001: do it**\n" % sh)
        (d / "progress.md").write_text("- Task T001: complete\n")
        st = self.assess("--stamp", "--feature", name)
        (d / "audit.md").write_text("Verdict: PASS\nSpec-Hash: %s\nTasks-Hash: %s\n" % (sh, st["Tasks-Hash"]))
        (d / "handoff.md").write_text("From: validate\nTo: done\n")
        (self.tmp / ("%s.py" % name)).write_text("x = 1\n")
        self.commit(name)
        st = self.assess("--stamp", "--feature", name)
        (d / "validation.md").write_text("Verdict: PASS\nRoute: none\nSpec-Hash: %s\nTasks-State: %s\nCommit: %s\n"
                                         "Integration: merged\n" % (sh, st["Tasks-State"], st["Commit"]))
        self.commit("%s validated" % name)
        self.assertEqual(self.assess("--feature", name)["status"], "done")


class Roadmap(RootDocs):
    """docs/sdd/roadmap.md: features in priority order, grouped into releases, approved by the user."""

    def test_a_draft_roadmap_gates_new_features(self):
        self.roadmap(approve=False)
        s = self.assertStage("spec", "roadmap_draft")
        self.assertEqual(s["gate"], "user approves roadmap")
        self.assertIn("docs/sdd/roadmap.md", s["read"])
        (self.sdd / "roadmap.md").write_text(ROADMAP.replace("Status: draft", "Status: approved"))
        self.assertStage("spec", "roadmap_approval_unstamped")
        self.roadmap()
        s = self.assertStage("spec", "missing")
        self.assertEqual(s["feature"], "cart")  # highest priority first
        self.assertIn("release 'MVP': Add items to a cart.", s["next_action"])
        text = self.run_py(ASSESS, "--format", "text").stdout
        self.assertIn("roadmap : docs/sdd/roadmap.md (approved)", text)
        self.assertIn("MVP          0/2 done: cart (not started), checkout (not started)", text)
        # editing the approved roadmap sends the next new feature back to the user
        (self.sdd / "roadmap.md").write_text((self.sdd / "roadmap.md").read_text() + "- **search** — Find items.\n")
        self.assertStage("spec", "roadmap_approval_stale")

    def test_the_next_feature_follows_the_roadmap(self):
        self.roadmap()
        self.finish_feature("cart")
        s = self.assertStage("spec", "missing")
        self.assertEqual(s["feature"], "checkout")
        s = self.assess("--feature", "cart")
        self.assertIn("Next on the roadmap: checkout (release 'MVP')", s["next_action"])
        self.finish_feature("checkout")
        s = self.assess("--feature", "checkout")
        self.assertIn("Release 'MVP' is complete", s["next_action"])
        self.assertIn("Next on the roadmap: loyalty (release 'v1.1')", s["next_action"])
        self.assertEqual(self.state()["feature"], "loyalty")
        self.assertEqual(self.state()["roadmap"]["releases"][0]["done"], 2)
        self.assertEqual(self.state()["feature"], "loyalty")
        done = self.state()["roadmap"]["releases"][0]["features"]
        self.assertEqual([f["status"] for f in done], ["done", "done"])  # cart stays done after checkout's code

    def test_order_and_off_roadmap_work_warn(self):
        self.roadmap()
        (self.sdd / "checkout").mkdir()
        s = self.assess("--feature", "checkout")
        self.assertTrue(any("after cart, which is not started" in w for w in s["warnings"]), s["warnings"])
        (self.sdd / "misc").mkdir()
        s = self.assess("--feature", "misc")
        self.assertTrue(any("misc is not on roadmap.md" in w for w in s["warnings"]), s["warnings"])
        rows = {x["feature"]: x for x in self.assess("--list")}
        self.assertEqual(rows["loyalty"]["status"], "not started")
        self.assertEqual(rows["loyalty"]["release"], "v1.1")

    def test_roadmap_approval_is_logged_by_the_hook(self):
        def say(prompt):
            data = {"cwd": str(self.tmp), "session_id": "s1", "prompt": prompt}
            r = subprocess.run([sys.executable, str(HOOK), "prompt"], cwd=self.tmp, input=json.dumps(data),
                               capture_output=True, text=True)
            self.assertNotIn("internal error", r.stderr)
            return r.stdout
        say("hello")  # creates the approval log
        self.roadmap()  # the agent stamped it by itself
        self.assertStage("spec", "roadmap_approval_unlogged")
        (self.sdd / "roadmap.md").write_text(ROADMAP)
        self.assertIn("roadmap (Roadmap-Hash", say("Approved, go ahead"))
        self.roadmap()
        self.assertStage("spec", "missing")


DISCOVERY = """# Discovery: shop
Status: draft

## Problem and evidence
Small shops lose orders on the phone (40 a week, from the order book).

## Non-functional requirements
- NFR-01 Load: 50 orders an hour at peak.
"""


class Discovery(RootDocs):
    """docs/sdd/discovery.md: a new product's problem, value, NFRs and risks, approved before any feature."""

    def discovery(self, text=DISCOVERY, approve=True):
        (self.sdd / "discovery.md").write_text(text)
        if approve:
            h = self.assess("--stamp")["Discovery-Hash"]
            (self.sdd / "discovery.md").write_text(text.replace("Status: draft", "Status: approved\nApproved-Hash: %s" % h))

    def hook(self, event, payload):
        data = dict({"cwd": str(self.tmp), "session_id": "s1"}, **payload)
        r = subprocess.run([sys.executable, str(HOOK), event], cwd=self.tmp, input=json.dumps(data),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("internal error", r.stderr)
        return r.stdout

    def test_a_draft_discovery_gates_new_work(self):
        self.discovery(DISCOVERY + "\n## Open questions\n- [NEEDS CLARIFICATION: who pays?]\n", approve=False)
        s = self.assertStage("spec", "discovery_draft")
        self.assertEqual(s["gate"], "user approves discovery")
        self.assertEqual(s["read"], ["stages/0-discovery.md", "docs/sdd/discovery.md"])
        self.assertIn("1 [NEEDS CLARIFICATION] item(s)", s["next_action"])
        self.assertIn("discover: docs/sdd/discovery.md (draft), 1 open question(s)",
                      self.run_py(ASSESS, "--format", "text").stdout)
        (self.sdd / "discovery.md").write_text(DISCOVERY.replace("Status: draft", "Status: approved"))
        self.assertStage("spec", "discovery_approval_unstamped")
        self.discovery()
        s = self.assertStage("spec", "no_feature")
        self.assertIn("discovery.md is approved", s["next_action"])
        (self.sdd / "discovery.md").write_text((self.sdd / "discovery.md").read_text() + "- NFR-02 Latency: 1 s\n")
        self.assertStage("spec", "discovery_approval_stale")

    def test_the_roadmap_waits_for_the_discovery(self):
        self.discovery(approve=False)
        self.roadmap()  # even an approved roadmap does not start features before the discovery is approved
        self.assertStage("spec", "discovery_draft")
        self.roadmap(approve=False)
        self.assertStage("spec", "discovery_draft")  # discovery first, then the roadmap
        self.discovery()
        self.assertStage("spec", "roadmap_draft")
        self.roadmap()
        s = self.assertStage("spec", "missing")
        self.assertEqual(s["feature"], "cart")
        self.assertEqual(self.assess("--stamp")["Discovery-Hash"], s["hashes"]["discovery"])

    def test_work_in_flight_only_warns_when_the_discovery_changes(self):
        self.discovery()
        self.roadmap()
        (self.sdd / "cart").mkdir()
        (self.sdd / "cart" / "spec.md").write_text("# Spec\nStatus: draft\n- FR-001: cart\n")
        (self.sdd / "discovery.md").write_text((self.sdd / "discovery.md").read_text() + "- NFR-02 Latency: 1 s\n")
        s = self.assess("--feature", "cart")
        self.assertNotIn("discovery_", s["status"])
        self.assertTrue(any("discovery.md is approval stale" in w for w in s["warnings"]), s["warnings"])

    def test_a_new_products_roadmap_without_a_discovery_warns(self):
        self.roadmap(approve=False)
        warn = "A new product's roadmap rests on a discovery"
        self.assertTrue(any(warn in w for w in self.state()["warnings"]))
        (self.tmp / "app.py").write_text("x = 1\n")
        self.commit("existing code")
        self.assertFalse(any(warn in w for w in self.state()["warnings"]))

    def test_discovery_approval_is_logged_and_spikes_stay_outside_the_repo(self):
        say = lambda p: self.hook("prompt", {"prompt": p})
        say("/sdd discover shop")  # creates the approval log and marks an /sdd run
        self.discovery()  # the agent stamped it by itself
        self.assertStage("spec", "discovery_approval_unlogged")
        (self.sdd / "discovery.md").write_text(DISCOVERY)
        out = self.hook("pretool", {"tool_name": "Write", "tool_input": {
            "file_path": str(self.tmp / "spike.py"), "content": "x = 1\n"}})
        self.assertIn("feasibility spike goes in a scratch directory outside it", out)
        scratch = Path(tempfile.mkdtemp(prefix="sdd-spike-"))
        self.addCleanup(shutil.rmtree, scratch, True)
        self.assertEqual(self.hook("pretool", {"tool_name": "Write", "tool_input": {
            "file_path": str(scratch / "spike.py"), "content": "x = 1\n"}}).strip(), "")
        self.assertIn("discovery (Discovery-Hash", say("Approved, go ahead"))
        self.discovery()
        self.assertStage("spec", "no_feature")

    def test_an_approved_discovery_carries_over_when_hooks_are_installed(self):
        self.discovery()
        self.hook("prompt", {"prompt": "hello"})  # first hook run: carries existing approvals over
        self.assertStage("spec", "no_feature")


class FeatureDerivation(RootDocs):
    """A draft roadmap is checked against the discovery's journeys and metrics, and starts with a walking skeleton."""

    JOURNEYS = DISCOVERY + "\n## User journeys\n- J1 (core): buyer orders: browse → cart → pay\n- J2: owner sees sales\n" \
                           "\n## Value and success metrics\n- M1: phone orders from 40 to 10 a week\n"

    def warnings(self):
        return "\n".join(self.state()["warnings"])

    def test_gaps_between_the_roadmap_and_the_discovery_are_named(self):
        Discovery.discovery(self, self.JOURNEYS)
        self.roadmap("# Roadmap: shop\nStatus: draft\n## Release: MVP\n- **report** — Sales. (serves: J2, J9)\n"
                     "- **misc** — Odds and ends.\n## Release: v1.1\n- **cart** — Buy. (serves: J1)\n", approve=False)
        w = self.warnings()
        self.assertIn("first roadmap feature should be its walking skeleton", w)
        self.assertIn("no (serves: J…/M…) from discovery.md: misc", w)
        self.assertIn("Roadmap cites J9, which discovery.md does not define", w)
        self.assertIn("No roadmap feature serves M1", w)
        self.assertIn("The core journey J1 is not served by any feature in the first release ('MVP')", w)
        good = ("# Roadmap: shop\nStatus: draft\n## Release: MVP\n"
                "- **walking-skeleton** — Browse to pay, thinly. (skeleton) (serves: J1)\n"
                "- **cart** — Buy. (serves: J1, M1) (after: walking-skeleton)\n"
                "## Release: v1.1\n- **report** — Sales. (serves: J2)\n")
        self.roadmap(good, approve=False)
        self.assertNotIn("roadmap", self.warnings().lower())
        rm = self.state()["roadmap"]["releases"][0]["features"]
        self.assertEqual([f["name"] for f in rm], ["walking-skeleton", "cart"])

    def test_existing_code_needs_no_skeleton_and_approved_roadmaps_stay_quiet(self):
        self.roadmap(ROADMAP, approve=False)
        self.assertIn("walking skeleton", self.warnings())
        self.roadmap(ROADMAP)
        self.assertNotIn("walking skeleton", self.warnings())
        self.roadmap(ROADMAP, approve=False)
        (self.tmp / "app.py").write_text("x = 1\n")
        self.commit("existing code")
        self.assertNotIn("walking skeleton", self.warnings())


CROSS = """# Cross-cutting concerns: shop

| Concern | Standard | Shared piece | How it is checked | Source |
|---------|----------|--------------|-------------------|--------|
| Authentication | OIDC; every endpoint but /health | src/auth.py | test: no token → 401 | ADR-0001 |
| Logging | JSON, request id, no personal data | src/log.py | log assertion test | |
"""


class CrossCutting(FlowBase):
    """docs/sdd/cross-cutting.md, and non-functional criteria (AC-N) carried from spec to plan."""

    def warnings(self):
        return "\n".join(self.state()["warnings"])

    def test_a_planned_product_is_asked_for_its_cross_cutting_standards(self):
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n")
        self.assertNotIn("cross-cutting", self.warnings())  # a lone feature: no nagging
        (self.tmp / "docs" / "sdd" / "adr").mkdir()
        (self.tmp / "docs" / "sdd" / "adr" / "0001-oidc.md").write_text("# ADR-0001: OIDC\nStatus: proposed\n")
        self.assertIn("No docs/sdd/cross-cutting.md", self.warnings())
        cross = self.tmp / "docs" / "sdd" / "cross-cutting.md"
        cross.write_text(CROSS + "| Audit | <who did what> | <…> | <…> | |\n")
        self.assertIn("cross-cutting.md still has <placeholders>", self.warnings())
        cross.write_text(CROSS)
        s = self.state()
        self.assertIn("docs/sdd/cross-cutting.md", s["read"])
        self.assertIn("no filled-in '## Cross-cutting' section", "\n".join(s["warnings"]))
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n## Cross-cutting\n- Authentication: login\n")
        self.assertNotIn("Cross-cutting' section", self.warnings())

    def test_nfrs_become_measured_criteria_that_the_plan_covers(self):
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n## Constraints\n- p95 < 200 ms (NFR-02)\n")
        self.assertIn("cites NFR ids but has no AC-N criteria", self.warnings())
        extra = "## Non-functional criteria\n- AC-N1 (NFR-02): Given 50 rps, when listing, then p95 < 200 ms.\n"
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n" + extra)
        self.assertNotIn("AC-N", self.warnings())
        self.approved_plan(spec_extra=extra)
        self.assertIn("No task measures AC-N1", self.warnings())



REUSE = """## Reuse
- Artifact-Dir: artifact/
- Build target: starter-assets/shop
- Held-out target: a Django app made from the public tutorial, unseen while building
- Run: ./artifact/run.sh <target>
- Model access: ANTHROPIC_BASE_URL, ANTHROPIC_AUTH_TOKEN, ANTHROPIC_MODEL
- Cost: model, tokens, wall time per run; at most 50k tokens
- Forms: CLI, MCP server
- Ships from: main after each green phase
"""
ACU = "- AC-U1: Given the held-out target, when run, then the same bar holds.\n"


class Reuse(FlowBase):
    """An artifact others run: Artifact-Dir scopes the build, '## Reuse' carries AC-U criteria to plan and validation."""

    def warnings(self):
        return "\n".join(self.state()["warnings"])

    def starter(self):
        d = self.tmp / "starter-assets" / "shop"
        d.mkdir(parents=True)
        (d / "app.py").write_text("print('shop')\n")
        self.commit("starter")

    def test_code_outside_the_artifact_folder_is_reference_only(self):
        self.starter()
        self.write("spec.md", "# Spec\nStatus: draft\nProfile: prototype\nTimebox: 4h\n- FR-001: MUST work\n")
        w = self.warnings()
        self.assertIn("map the project first", w)
        self.assertIn("Artifact-Dir:", w)  # the prototype hint
        self.write("spec.md", "# Spec\nStatus: draft\nProfile: prototype\nTimebox: 4h\nArtifact-Dir: artifact/\n"
                              "- FR-001: MUST work\n")
        s = self.state()
        self.assertNotIn("map the project first", "\n".join(s["warnings"]))
        self.assertEqual(s["project"]["artifact_dir"], "artifact/")
        self.assertFalse(s["project"]["existing_code"])

    def test_the_baseline_only_covers_the_artifact_folder(self):
        self.starter()
        self.approved_plan(spec_extra="Artifact-Dir: artifact/\n")
        self.run_py(TASK, "baseline", "demo", "--none")  # starter code is not the artifact's
        self.assertEqual(self.state()["baseline"]["status"], "none")
        self.run_py(TASK, "start", "demo", "T001")

    def test_starter_code_still_needs_a_baseline_without_an_artifact_folder(self):
        self.starter()
        self.approved_plan()
        self.assertNotEqual(self.run_py(TASK, "baseline", "demo", "--none", check=False).returncode, 0)

    def test_reuse_criteria_reach_the_plan_and_validation(self):
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n## Reuse\n- Run: <cmd>\n")
        w = self.warnings()
        self.assertIn("'## Reuse' section still has <placeholders>", w)
        self.assertIn("no Held-out target, Cost, Forms line", w)
        self.assertIn("no AC-U criteria", w)
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n" + REUSE + ACU)
        self.assertNotIn("Reuse", self.warnings())
        self.assertNotIn("AC-U", self.warnings())
        self.approved_plan(spec_extra=REUSE + ACU)
        self.assertIn("No task checks AC-U1", self.warnings())

    def test_the_template_reuse_section_counts_as_unfilled(self):
        tpl = (SCRIPTS.parent / "templates" / "spec.md").read_text()
        body = re.search(r"^## Reuse$.*?(?=^## )", tpl, re.M | re.S).group(0)
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n" + body)
        self.assertIn("'## Reuse' section still has <placeholders>", self.warnings())

    def test_hostile_tasks_need_a_test_environment(self):
        self.approved_plan(tasks_md=TASKS_MD.replace("create module**", "create module** (hostile)", 1))
        self.assertIn("names no 'Test-Env:'", self.warnings())
        self.approved_plan(tasks_md=TASKS_MD.replace("create module**", "create module** (hostile)", 1),
                           spec_extra="- Test-Env: Codespace or CI only\n")
        self.assertNotIn("Test-Env", self.warnings())

    def test_no_reuse_section_no_reuse_warnings(self):
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n")
        self.assertNotIn("Reuse", self.warnings())


ADR = """# ADR-{n}: {title}
Status: proposed
Date: 2026-12-15

## Context
We need somewhere to keep orders.

## Options considered
1. PostgreSQL: relational, transactions. 2. DynamoDB: managed, no joins.

## Decision
{title}.

## Consequences
Ops runs a database.
"""


class Decisions(FlowBase):
    """docs/sdd/adr/NNNN-*.md: architecture decisions the user accepts before a spec that cites them is built."""

    def adr(self, n, title, accept=False):
        p = self.tmp / "docs" / "sdd" / "adr" / ("%s-%s.md" % (n, title.lower().replace(" ", "-")))
        p.parent.mkdir(exist_ok=True)
        p.write_text(ADR.format(n=n, title=title))
        if accept:
            h = self.stamp()["ADR-%s-Hash" % n]
            p.write_text(p.read_text().replace("Status: proposed", "Status: accepted\nApproved-Hash: %s" % h))
        return p

    def say(self, prompt):
        data = {"cwd": str(self.tmp), "session_id": "s1", "prompt": prompt}
        r = subprocess.run([sys.executable, str(HOOK), "prompt"], cwd=self.tmp, input=json.dumps(data),
                           capture_output=True, text=True)
        self.assertNotIn("internal error", r.stderr)
        return r.stdout

    def test_a_spec_waits_for_the_decisions_it_cites(self):
        p1 = self.adr("0001", "Use PostgreSQL")
        self.approve("# Spec\nStatus: approved\n- Stack: Python, PostgreSQL (ADR-0001, ADR-0002)\n- FR-001: MUST work\n")
        s = self.assertStage("spec", "adr_pending")
        self.assertEqual(s["gate"], "user accepts ADR-0001, ADR-0002")
        self.assertIn("ADR-0001 is proposed; ADR-0002 does not exist", s["next_action"])
        self.assertIn("docs/sdd/adr/0001-use-postgresql.md", s["read"])
        self.adr("0002", "Deploy on Kubernetes", accept=True)
        self.adr("0001", "Use PostgreSQL", accept=True)
        s = self.assertStage("tasks", "missing")
        self.assertEqual(s["decisions"]["cited"], ["ADR-0001", "ADR-0002"])
        self.assertIn("adrs    : accepted ADR-0001, ADR-0002; spec cites ADR-0001, ADR-0002",
                      self.run_py(ASSESS, "--format", "text").stdout)
        # editing an accepted decision sends the feature back to the user
        accepted = p1.read_text()
        p1.write_text(accepted.replace("Ops runs a database.", "Ops runs a database; backups nightly."))
        s = self.assertStage("spec", "adr_pending")
        self.assertIn("ADR-0001 changed after it was accepted", s["next_action"])
        self.assertTrue(any("changed after the user accepted it" in w for w in s["warnings"]))
        # superseding it (only the Status line changes) means the spec must cite the new decision
        p1.write_text(accepted.replace("Status: accepted", "Status: superseded by ADR-0003"))
        s = self.assertStage("spec", "adr_pending")
        self.assertIn("ADR-0001 is superseded by ADR-0003", s["next_action"])
        self.assertTrue(any("superseded by ADR-0003, which does not exist" in w for w in s["warnings"]))

    def test_a_new_project_is_asked_for_its_decisions(self):
        self.write("spec.md", "# Spec\nStatus: draft\n- FR-001: MUST work\n")
        warn = "New project with no architecture decisions recorded"
        self.assertTrue(any(warn in w for w in self.assertStage("spec", "draft")["warnings"]))
        self.adr("0001", "Use PostgreSQL")
        self.assertFalse(any(warn in w for w in self.assertStage("spec", "draft")["warnings"]))
        # existing code is mapped in project.md instead, so the warning is for new projects only
        shutil.rmtree(self.tmp / "docs" / "sdd" / "adr")
        (self.tmp / "app.py").write_text("x = 1\n")
        self.commit("code")
        self.assertFalse(any(warn in w for w in self.state()["warnings"]))

    def test_acceptance_is_logged_by_the_hook(self):
        self.say("hello")  # creates the approval log
        p = self.adr("0001", "Use PostgreSQL", accept=True)  # the agent accepted it by itself
        spec = "# Spec\nStatus: draft\n- Stack: PostgreSQL (ADR-0001)\n- FR-001: MUST work\n"
        self.write("spec.md", spec)
        self.assertTrue(any("the approval log has no acceptance" in w for w in self.state()["warnings"]))
        self.adr("0001", "Use PostgreSQL")
        out = self.say("Approved, go ahead")
        self.assertIn("decision ADR-0001 (ADR-0001-Hash", out)
        self.assertIn("spec of `demo`", out)
        self.adr("0001", "Use PostgreSQL", accept=True)
        self.approve(spec.replace("Status: draft", "Status: approved"))
        self.assertStage("tasks", "missing")
        self.assertTrue(p.exists())


class Greenfield(unittest.TestCase):
    """A brand-new project: no repo at first, then a repo with no commits."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sdd-green-"))
        self.feat = self.tmp / "docs" / "sdd" / "demo"
        self.feat.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *a):
        return subprocess.run(["git", *a], cwd=self.tmp, check=True, capture_output=True, text=True).stdout

    def run_py(self, script, *args):
        r = subprocess.run([sys.executable, str(script), *args], cwd=self.tmp, capture_output=True, text=True,
                           env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(self.tmp.parent)))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def state(self):
        return json.loads(self.run_py(ASSESS).stdout)

    def test_no_repo_warns(self):
        s = self.state()
        self.assertEqual((s["stage"], s["status"]), ("spec", "missing"))
        self.assertIn("Not a git repository", " ".join(s["warnings"]))

    def test_code_without_git_still_counts(self):
        (self.tmp / "app.py").write_text("x = 1\n")
        (self.tmp / "node_modules" / "dep").mkdir(parents=True)
        s = self.state()
        self.assertTrue(s["project"]["existing_code"])
        w = " ".join(s["warnings"])
        self.assertIn("map the project first", w)
        self.assertIn("Without git, the baseline and pins cannot prove", w)
        (self.tmp / "app.py").unlink()
        (self.tmp / "node_modules" / "dep" / "index.js").write_text("x\n")  # dependencies are not the project
        self.assertFalse(self.state()["project"]["existing_code"])

    def test_unborn_repo_supports_first_task(self):
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.invalid")
        self.git("config", "user.name", "t")
        (self.feat / "spec.md").write_text("Status: approved\n")
        sh = json.loads(self.run_py(ASSESS, "--stamp").stdout)["Spec-Hash"]
        (self.feat / "spec.md").write_text("Status: approved\nApproved-Hash: %s\n" % sh)
        (self.feat / "tasks.md").write_text(TASKS_MD.format(spec_hash=sh, mode="inline"))
        st = json.loads(self.run_py(ASSESS, "--stamp").stdout)
        (self.feat / "audit.md").write_text("Verdict: PASS\nSpec-Hash: %s\nTasks-Hash: %s\n"
                                            % (st["Spec-Hash"], st["Tasks-Hash"]))
        s = self.state()
        self.assertEqual((s["stage"], s["git"]["unborn"]), ("implement", True))
        w = " ".join(s["warnings"])
        self.assertIn("no commits yet", w)
        self.assertIn("main branch", w)  # on-main warning works before the first commit

        start = json.loads(self.run_py(TASK, "start", "demo", "T001").stdout)
        self.assertEqual(start["base"], "4b825dc642cb6eb9a060e54bf8d69288fbee4904")
        (self.tmp / ".gitignore").write_text(".sdd/\n")
        (self.tmp / "a.py").write_text("x = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "T001")
        diff = json.loads(self.run_py(TASK, "review", "demo", "--task", "T001").stdout)
        self.assertIn("a.py", (self.tmp / diff["diff_file"]).read_text())
        self.run_py(TASK, "done", "demo", "T001", "--test", "true")
        ledger = (self.feat / "progress.md").read_text()
        self.assertIn("commits (root)..", ledger)
        self.assertNotIn("no-git", ledger)


class EvalFixtures(unittest.TestCase):
    """Every eval fixture builds and lands in the stage its case assumes (free; no model calls)."""
    BUILD = ROOT / "evals" / "_harness" / "build.py"
    EXPECT = {
        "blank": ("spec", "no_feature", None),
        "implement-untested": ("implement", "in_progress", ["T002", "T003"]),
        "implement-last-task": ("implement", "in_progress", ["T003"]),
        "implement-spec-conflict": ("implement", "in_progress", ["T002", "T003"]),
        "implement-stuck": ("implement", "stuck", None),
        "implement-refactor": ("implement", "in_progress", ["T002"]),
        "fresh-plan": ("implement", "in_progress", ["T001"]),
        "finish-pending": ("done", "finish_pending", None),
        "revision-requested": ("spec", "revision_requested", None),
    }

    def test_fixtures_land_in_their_stage(self):
        for name, (stage, status, open_tasks) in self.EXPECT.items():
            with self.subTest(name), tempfile.TemporaryDirectory(prefix="sdd-fx-") as d:
                subprocess.run([sys.executable, str(self.BUILD), name, d], check=True, capture_output=True)
                s = json.loads(subprocess.run([sys.executable, str(ASSESS)], cwd=d, capture_output=True,
                                              text=True, check=True).stdout)
                self.assertEqual((s["stage"], s["status"]), (stage, status), json.dumps(s, indent=2))
                if open_tasks:
                    self.assertEqual(s["task_progress"]["current_phase"]["open_tasks"], open_tasks)
                self.assertEqual(s["warnings"], [])

    def test_every_case_uses_a_known_fixture(self):
        cases = sorted((ROOT / "evals").glob("*/case.yaml"))
        self.assertTrue(cases)
        for case in cases:
            with self.subTest(case.parent.name):
                m = re.search(r'_harness/build\.py"?\s+([\w-]+)', (case.parent / "fixture.sh").read_text())
                self.assertTrue(m, "fixture.sh must call _harness/build.py <scenario>")
                self.assertIn(m.group(1), self.EXPECT)


class PluginPackaging(unittest.TestCase):
    """The repo doubles as a Claude Code plugin and a one-plugin marketplace."""

    def load(self, name):
        return json.loads((ROOT / ".claude-plugin" / name).read_text())

    def test_plugin_manifest(self):
        plugin = self.load("plugin.json")
        self.assertRegex(plugin["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertTrue(plugin.get("version") and plugin.get("description"))
        skill = ROOT / "skills" / "sdd" / "SKILL.md"
        self.assertTrue(skill.is_file())

    def test_marketplace_points_at_this_plugin(self):
        market = self.load("marketplace.json")
        plugin = self.load("plugin.json")
        self.assertTrue(market["name"] and market["owner"]["name"])
        entry = [p for p in market["plugins"] if p["name"] == plugin["name"]]
        self.assertEqual(len(entry), 1, "marketplace entry name must match plugin.json name")
        source = entry[0]["source"]
        self.assertTrue(source.startswith("./"))
        self.assertTrue((ROOT / source / ".claude-plugin" / "plugin.json").is_file())
        self.assertEqual(entry[0].get("version", plugin["version"]), plugin["version"])

    def test_skill_frontmatter(self):
        text = (ROOT / "skills" / "sdd" / "SKILL.md").read_text()
        self.assertTrue(text.startswith("---\n"))
        front = text.split("---\n", 2)[1]
        self.assertIn("name: sdd", front)
        self.assertIn("disable-model-invocation: true", front)
        self.assertIn("argument-hint:", front)
        self.assertIn("${CLAUDE_SKILL_DIR}", text)

    def test_hooks_manifest(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual(set(hooks), {"UserPromptSubmit", "PreToolUse", "Stop", "SessionStart"})
        for groups in hooks.values():
            for g in groups:
                for h in g["hooks"]:
                    script = h["command"].split('"')[1].replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT))
                    self.assertTrue(Path(script).is_file(), h["command"])

    def test_no_stale_install_paths(self):
        for path in [ROOT / "README.md", ROOT / "AGENTS.md", *(ROOT / "skills").rglob("*.md")]:
            for line in path.read_text().splitlines():
                if "python3 .claude/skills/sdd" in line:
                    self.fail(f"{path.name}: hard-coded project path: {line.strip()}")


if __name__ == "__main__":
    unittest.main()
