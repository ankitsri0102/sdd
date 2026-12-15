"""sdd_agents — what differs between coding agents' hook systems, so sdd-hook.py's guards don't care.

Python 3.8+ stdlib only. Imported by sdd-hook.py and sdd-install.py.

Inbound: normalize() turns any agent's hook event JSON into the Claude Code shape the guards read
(session_id, prompt, cwd, source, stop_hook_active, tool_name, tool_input), and tool_calls() turns
one tool call into the (tool, input) pairs it amounts to, with Claude Code tool names: Bash, Write,
Edit, MultiEdit, NotebookEdit. An apply_patch call becomes one Write or Edit per file it touches.

Outbound: Output collects what the guards decide and prints it once, in the agent's format.

| agent   | prompt event         | tool event   | stop event | session event | native "ask" |
|---------|----------------------|--------------|------------|---------------|--------------|
| claude  | UserPromptSubmit     | PreToolUse   | Stop       | SessionStart  | yes          |
| copilot | userPromptSubmitted  | preToolUse   | agentStop  | sessionStart  | no (deny in cloud agent) |
| cursor  | beforeSubmitPrompt   | preToolUse   | stop       | sessionStart  | yes          |
| codex   | UserPromptSubmit     | PreToolUse   | Stop       | SessionStart  | no           |
| gemini  | BeforeAgent          | BeforeTool   | AfterAgent | SessionStart  | no           |
| devin   | UserPromptSubmit     | PreToolUse   | Stop       | SessionStart  | no           |

Agents without a native ask get a denial telling the agent to ask the user; see sdd-hook.py.
Formats checked against each vendor's hook reference (2026-12); Cursor's is best-effort.
"""
from __future__ import annotations

import hashlib
import json
import re
import shlex

AGENTS = ("claude", "copilot", "cursor", "codex", "gemini", "devin")
NATIVE_ASK = ("claude", "cursor")

BASH = {"bash", "shell", "powershell", "run_shell_command", "exec", "exec_command", "run_terminal_cmd",
        "terminal", "run_command", "execute_command", "local_shell", "shell_command", "run_in_terminal"}
WRITE = {"write", "create", "write_file", "create_file", "writefile", "createfile"}
EDIT = {"edit", "replace", "str_replace", "str_replace_editor", "str_replace_based_edit_tool", "search_replace",
        "edit_file", "editfile", "replace_string_in_file", "insert_edit_into_file", "strreplace"}
DELETE = {"delete", "delete_file", "deletefile", "remove_file", "rm"}
MULTI = {"multiedit", "multi_edit", "multi_replace_string_in_file"}
PATCH = {"apply_patch", "applypatch", "patch"}
CANON = {"Bash", "Write", "Edit", "MultiEdit", "NotebookEdit"}

KEYS = {
    "file_path": ("file_path", "path", "filePath", "file", "target_file", "targetFile", "filename", "absolute_path"),
    "content": ("content", "file_text", "contents", "text", "code", "fileText"),
    "old_string": ("old_string", "old_str", "oldString", "old_text", "oldText", "search"),
    "new_string": ("new_string", "new_str", "newString", "new_text", "newText", "replacement"),
    "command": ("command", "cmd", "commandLine", "script", "input"),
}


def _first(d, names, default=None):
    for n in names:
        if isinstance(d, dict) and d.get(n) not in (None, ""):
            return d[n]
    return default


def normalize(data):
    """Any agent's event JSON, with the Claude Code field names the guards read added."""
    d = dict(data or {})
    d.setdefault("session_id", _first(d, ("sessionId", "conversation_id", "conversationId", "chat_id")))
    if d.get("prompt") is None:
        d["prompt"] = _first(d, ("userPrompt", "user_prompt", "message", "text"), "")
    if not d.get("cwd"):
        roots = d.get("workspace_roots") or d.get("workspaceRoots") or []
        d["cwd"] = roots[0] if roots else None
    if "tool_name" not in d:
        d["tool_name"] = _first(d, ("toolName", "tool"), "")
        if not d["tool_name"] and isinstance(d.get("command"), (str, list)):  # Cursor beforeShellExecution
            d["tool_name"] = "Bash"
    if "tool_input" not in d:
        d["tool_input"] = _first(d, ("toolArgs", "toolInput", "args", "arguments", "input", "parameters"), {})
        if d["tool_name"] == "Bash" and not d["tool_input"]:
            d["tool_input"] = {"command": d.get("command")}
    if isinstance(d["tool_input"], str):
        try:
            d["tool_input"] = json.loads(d["tool_input"])
        except ValueError:
            d["tool_input"] = {"command": d["tool_input"]}
    if not isinstance(d["tool_input"], dict):
        d["tool_input"] = {"command": d["tool_input"]}
    return d


def _command(inp):
    c = _first(inp, KEYS["command"], "")
    if isinstance(c, list):  # argv form, e.g. ["bash", "-lc", "<script>"]
        if len(c) >= 3 and c[1] in ("-c", "-lc", "-ic", "/c", "-Command"):
            return str(c[2])
        return " ".join(shlex.quote(str(x)) for x in c)
    return str(c or "")


PATCH_FILE = re.compile(r"^\*\*\* (Add|Update|Delete) File: (.+?)\s*$")


def parse_patch(text):
    """The files an apply_patch envelope (*** Begin Patch ... *** End Patch) writes, as (tool, input)."""
    calls, cur = [], None
    for line in (text or "").splitlines():
        m = PATCH_FILE.match(line)
        if m:
            cur = {"op": m.group(1), "path": m.group(2), "old": [], "new": []}
            calls.append(cur)
            continue
        if cur is None or line.startswith("*** "):
            if line.startswith("*** Move to: ") and cur:
                calls.append({"op": "Add", "path": line[13:].strip(), "old": [], "new": cur["new"]})
            continue
        if line.startswith("+"):
            cur["new"].append(line[1:])
        elif line.startswith("-"):
            cur["old"].append(line[1:])
        elif line.startswith(" "):
            cur["old"].append(line[1:])
            cur["new"].append(line[1:])
    out = []
    for c in calls:
        if c["op"] == "Add":
            out.append(("Write", {"file_path": c["path"], "content": "\n".join(c["new"]) + "\n"}))
        else:
            out.append(("Edit", {"file_path": c["path"], "old_string": "\n".join(c["old"]),
                                 "new_string": "\n".join(c["new"])}))
    return out


def _patch_text(inp):
    for v in (inp or {}).values():
        if isinstance(v, str) and "*** Begin Patch" in v:
            return v
        if isinstance(v, list):
            for x in v:
                if isinstance(x, str) and "*** Begin Patch" in x:
                    return x
    return ""


def tool_calls(tool, inp):
    """[(Claude Code tool name, input)] for one agent tool call; [] when it is neither a write nor a shell."""
    tool, inp = str(tool or ""), inp if isinstance(inp, dict) else {}
    if tool in CANON and tool != "Bash":
        return [(tool, inp)]
    low = tool.lower().split("__")[-1]
    patch = _patch_text(inp)
    if low in PATCH or (patch and low not in BASH):
        return parse_patch(patch)
    if tool == "Bash" or low in BASH:
        cmd = _command(inp)
        return [("Bash", {"command": cmd})] + parse_patch(cmd if "*** Begin Patch" in cmd else "")
    path = _first(inp, KEYS["file_path"])
    sub = str(inp.get("command") or "")
    if low in MULTI or isinstance(inp.get("edits"), list):
        edits = [{"old_string": _first(e, KEYS["old_string"], ""), "new_string": _first(e, KEYS["new_string"], "")}
                 for e in inp.get("edits") or [] if isinstance(e, dict)]
        return [("MultiEdit", {"file_path": path, "edits": edits})] if path else []
    if not path:
        return []
    if low in DELETE:
        return [("Edit", {"file_path": path, "old_string": "", "new_string": ""})]
    if low in WRITE or sub == "create":
        return [("Write", {"file_path": path, "content": _first(inp, KEYS["content"], "")})]
    if low in EDIT or sub in ("str_replace", "insert"):
        old, new = _first(inp, KEYS["old_string"], ""), _first(inp, KEYS["new_string"], "")
        if not old and not new and _first(inp, KEYS["content"]) is not None:  # a whole-file edit
            return [("Write", {"file_path": path, "content": _first(inp, KEYS["content"], "")})]
        return [("Edit", {"file_path": path, "old_string": old, "new_string": new})]
    return []


def call_key(tool, inp):
    """Identity of a tool call, for granting one asked call once."""
    what = inp.get("command") if tool == "Bash" else "%s %s" % (tool, inp.get("file_path"))
    return hashlib.sha256(str(what).encode("utf-8")).hexdigest()[:16]


def call_what(tool, inp):
    if tool == "Bash":
        c = " ".join(str(inp.get("command") or "").split())
        return "`%s`" % (c[:80] + ("…" if len(c) > 80 else ""))
    return "editing %s" % inp.get("file_path")


class Output:
    """What the hook tells the agent, printed once at the end in the agent's format."""

    def __init__(self, agent, event):
        self.agent, self.event = agent, event
        self.native_ask = agent in NATIVE_ASK
        self.clear()

    def clear(self):
        self.decision = self.reason = self.stop_reason = None
        self.texts = []

    def tool(self, decision, reason):
        self.decision, self.reason = decision, reason

    def context(self, text):
        self.texts.append(text)

    def block_stop(self, reason):
        self.stop_reason = reason

    def render(self):
        a = self.agent
        if self.decision:
            d, r = self.decision, self.reason
            if a == "copilot":
                return json.dumps({"permissionDecision": d, "permissionDecisionReason": r})
            if a == "cursor":
                return json.dumps({"permission": d, "user_message": r, "agent_message": r})
            if a == "gemini":
                return json.dumps({"decision": "deny" if d != "allow" else "allow", "reason": r})
            out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": d,
                                          "permissionDecisionReason": r}}
            if a == "devin" and d != "allow":
                out.update(decision="block", reason=r)
            return json.dumps(out)
        if self.stop_reason:
            r = self.stop_reason
            if a == "gemini":
                return json.dumps({"decision": "deny", "reason": r})
            if a == "cursor":
                return json.dumps({"followup_message": r})
            return json.dumps({"decision": "block", "reason": r})
        if self.texts:
            t = "\n\n".join(self.texts)
            if a in ("claude", "codex"):
                return t  # plain stdout is added as context for prompt and session events
            name = {"prompt": {"gemini": "BeforeAgent"}.get(a, "UserPromptSubmit"), "session": "SessionStart"}
            if a == "copilot":
                return json.dumps({"additionalContext": t}) if self.event == "session" else ""
            if a == "cursor":
                return json.dumps({"additional_context": t}) if self.event == "session" else ""
            return json.dumps({"hookSpecificOutput": {"hookEventName": name.get(self.event, ""),
                                                      "additionalContext": t}})
        return ""

    def flush(self):
        text = self.render()
        if text:
            print(text)
