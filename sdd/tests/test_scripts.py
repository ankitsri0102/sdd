"""End-to-end tests for assess-sdd-state.py and sdd-task.py.

Run: python3 -m unittest discover -s tests -v
Each test builds a throwaway git repo and walks the SDD state machine.
"""
import json
import os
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


class SddFlow(unittest.TestCase):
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

    # tests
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
        self.assertStage("done", "done")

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

    def test_no_stale_install_paths(self):
        for path in [ROOT / "README.md", ROOT / "AGENTS.md", *(ROOT / "skills").rglob("*.md")]:
            for line in path.read_text().splitlines():
                if "python3 .claude/skills/sdd" in line:
                    self.fail(f"{path.name}: hard-coded project path: {line.strip()}")


if __name__ == "__main__":
    unittest.main()
