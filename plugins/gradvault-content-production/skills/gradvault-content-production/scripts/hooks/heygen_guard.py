#!/usr/bin/env python3
"""PreToolUse guard for HeyGen MCP tools. Registered by the plugin
(hooks/hooks.json, always on while the plugin is enabled) and by the SKILL.md
frontmatter of both TheGradVault skills (for a linked, not installed, copy),
matcher `^mcp__.*[Hh][Ee][Yy][Gg][Ee][Nn]`. Several copies may run for one
call; the spend log makes the second copy agree with the first.

Registered commands use --host to request interactive confirmation after
a gated call passes local checks. A cancelled prompt still consumes the
local reservation. Reconcile status before approving another attempt.
Reads the hook payload on stdin. Prints nothing and exits 0 to let a call
through; prints a PreToolUse "deny" decision to refuse it. It never returns
"allow", so the user's own permission settings still apply on top.

Refuses always: publishing, social accounts, subscriptions, deleting, and
creating or changing avatars or voices, except a Look Pack or an uploaded
photo added to the user's own avatar. Lets through: reads and status checks.
Everything else (renders, translation, uploads, new looks, voice-only
narration in the user's own voice) needs the production phase and an unspent approval for that exact request, given in
this session. Any internal error refuses every call except plain reads.

Standard library only, Python 3.8+.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True  # no __pycache__ in the skill folder


def deny(reason: str) -> int:
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "TheGradVault guard: " + reason,
    }}))
    return 0


def main() -> int:
    try:
        return _main()
    except BaseException as e:  # never let a crash become Claude Code's non-blocking error
        return deny(f"the guard failed and refuses by default ({e.__class__.__name__}: {e})")


def _main() -> int:
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except ValueError:
        return deny("the hook payload was not JSON, so the call cannot be checked")
    if not isinstance(payload, dict):
        return deny("the hook payload was not a JSON object, so the call cannot be checked")
    tool = str(payload.get("tool_name", ""))
    try:
        from gvlib import gate
    except Exception as e:  # cannot load the rules: allow reads only
        name = tool.rsplit("__", 1)[-1]
        if name.startswith(("get_", "list_", "lookup_")) and not any(w in name for w in ("social", "publish")):
            return 0
        return deny(f"the guard could not load its rules ({e.__class__.__name__}: {e})")
    try:
        d = gate.evaluate(tool, payload.get("tool_input"), payload.get("session_id"), payload.get("cwd"),
                          tool_use_id=payload.get("tool_use_id"))
    except Exception as e:
        if gate.is_heygen(tool) and gate.classify(tool) == "read":
            return 0
        if not gate.is_heygen(tool):
            return 0
        return deny(f"the guard hit an error and refuses by default ({e.__class__.__name__}: {e})")
    if d.allow:
        if "--host" in sys.argv and gate.is_heygen(tool) and gate.classify(tool) == "gated":
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "ask",
                "permissionDecisionReason": (
                    "Confirm this exact HeyGen request. Check presenter, voice, cost and available "
                    "allowance. Decline if any required detail is unknown. A local approval "
                    "has been reserved, so check status before any retry."
                ),
            }}))
        return 0
    return deny(d.reason)


if __name__ == "__main__":
    sys.exit(main())
