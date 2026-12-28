#!/usr/bin/env python3
"""Stop hook: before Claude ends its turn, is there a finished video, picture
or set of documents without its title, picture and posts? Then Claude is
asked, once, to make them (skill gradvault-social-media-visibility).

A safety net. The commands that finish something already say what comes next;
this also sees what no command finished, such as a picture saved into one of
the folders in gradvault.toml, [visibility]. Registered in the SKILL.md
header of the TheGradVault skills, so it runs only in a conversation that
uses one of them.

It asks once for each finished file in a session, only within twelve hours
after it was finished, and never when the user turned the step off
(visibility.automatic = false). It makes nothing, and it never stands in the
way: whatever goes wrong here, Claude may stop.

Reads the hook's JSON on stdin. Standard library only, Python 3.8+.
"""
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))
sys.dont_write_bytecode = True  # no __pycache__ in the skill folder
FRESH, KEEP = dt.timedelta(hours=12), dt.timedelta(days=3)


def main() -> int:
    try:
        text = reason(json.loads(sys.stdin.read() or "{}"))
    except BaseException:
        return 0
    if text:
        print(json.dumps({"decision": "block", "reason": text}))
    return 0


def _age(then: str) -> dt.timedelta:
    at = dt.datetime.strptime(then, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
    return dt.datetime.now(dt.timezone.utc) - at


def _read(path: Path) -> dict:
    """A small file of the tool's own notes; {} when it is missing or damaged."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def reason(call) -> str:
    """Why Claude should go on; '' when it may stop."""
    if call.get("stop_hook_active"):                    # it was asked a moment ago: never twice in a row
        return ""
    from gvlib import jsonio
    from gvlib.workspace import Layout, find_workspace

    root = find_workspace(cwd=call.get("cwd"))
    if root is None:
        return ""
    lay = Layout(root)
    if _read(lay.visibility_due).get("automatic") is False:
        return ""
    # Look again: a picture may have been saved since the last command ran.
    r = subprocess.run([sys.executable, str(SCRIPTS / "gv.py"), "-w", str(root), "visibility", "due", "--json"],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=25)
    now = _read(lay.visibility_due)
    if r.returncode != 0 or not now.get("automatic"):
        return ""
    asked_file = lay.state / "visibility-asked.json"
    session = str(call.get("session_id") or "")
    with jsonio.locked(lay.state / "visibility-asked.lock", 5):     # two skills in one session: only one of them asks
        asked = {s: x for s, x in _read(asked_file).items() if _age(x["at"]) < KEEP}
        done = set((asked.get(session) or {}).get("items", []))
        rows = [d for d in now.get("due", []) if f"{d['key']} {d['finished']}" not in done and _age(d["finished"]) < FRESH]
        if not rows:
            return ""
        asked[session] = {"at": jsonio.now(), "items": sorted(done | {f"{d['key']} {d['finished']}" for d in rows})}
        jsonio.write_json(asked_file, asked)
    names = "; ".join(d["name"] + (" (its documents)" if d["kind"] == "downloads" else "") + f" [id: {d['key']}]" for d in rows[:5])
    more = f"; and {len(rows) - 5} more (gv.py visibility due)" if len(rows) > 5 else ""
    lack = "alt text and posts" if {d["kind"] for d in rows} == {"picture"} else "title, picture, texts and posts"
    guide = Path(str(now.get("guide")))
    return (f"TheGradVault: finished, but still without {lack}: {names}{more}. The user wants these made without having to ask. Use the "
            f"skill {guide.parent.name} (Skill tool), or read {guide}, and make them now; nothing gets published. If the user has to look at "
            "it or answer something first, or if more files of the same lesson are still to come, say in one sentence that this "
            "follows afterwards, and end your turn. You are told this once.")


if __name__ == "__main__":
    sys.exit(main())
