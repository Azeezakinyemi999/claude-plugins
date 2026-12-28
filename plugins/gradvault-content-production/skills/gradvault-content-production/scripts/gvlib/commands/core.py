"""doctor, init, use, config, phase, approve, approvals, gate, version."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from . import UserError, context, emit, guard, read_request

WORKSPACE_README = """\
# TheGradVault production workspace

Private: keep this folder out of public repositories. Written by
gradvault-content-production; edit `gradvault.toml` for preferences.

| Folder | Holds | Who writes it |
|---|---|---|
| `sources/` | your original material (read-only to the skill) | you |
| `curriculum/` | curriculum.json, curriculum.md, roadmap, checklists | skill, from your approval |
| `lessons/<id>/v<N>/` | versioned master lessons (lesson.json + lesson.md); quizzes, storyboards and translations lie beside them | skill; you approve |
| `deliverables/<lesson>/<lang>/` | DOCX, PDF, PPTX, assessments | skill |
| `videos/` | the voice and render of each video, with their job ledgers | skill |
| `recordings/` | your own screen recordings | you |
| `glossary/` | terminology.json for translations | skill and reviewers |
| `visibility/` | for each finished item: search words, titles, texts, posts; in `social/` the plan of a video's folders to post from | skill |
| `Ready to post/` | finished videos and pictures under clear names, with their texts (`visibility.folder`) | skill, and you |
| `Social media/` | folders to post from: one for each page, topic and post (`visibility.social.folder`) | skill, and you |
| `reports/` | inventory, coverage, gaps, QA, pages to look at | skill |
| `assets/` | logo, images you supply | you |
| `.gradvault/` | manifest, approvals, event log, extracted text | skill only; do not edit |
"""

GITIGNORE = """\
# TheGradVault workspace: media and caches stay out of git.
*.mp4
*.webm
*.mov
*.wav
*.mp3
.gradvault/extracted/
.gradvault/lock
*.tmp
"""


def register(sub):
    p = sub.add_parser("doctor", help="check this machine; --setup builds the Python environment")
    p.add_argument("--setup", action="store_true", help="create or refresh the private environment")
    p.add_argument("--python", help="interpreter to build the environment from (3.10+)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("version", help="plugin version")
    p.set_defaults(fn=cmd_version)

    p = sub.add_parser("init", help="create a workspace folder (never overwrites)")
    p.add_argument("dir")
    p.add_argument("--no-activate", action="store_true", help="do not make it the active workspace")
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("use", help="make DIR the active workspace")
    p.add_argument("dir")
    p.set_defaults(fn=cmd_use)

    p = sub.add_parser("config", help="show or validate gradvault.toml")
    p.add_argument("action", choices=["show", "validate"])
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_config)

    p = sub.add_parser("phase", help="show or change the workflow phase")
    p.add_argument("action", choices=["show", "set"])
    p.add_argument("target", nargs="?", help="development|onboarding|gathering|readiness|production")
    p.add_argument("--note", help="the user's own words authorising the change")
    p.add_argument("--session", help="${CLAUDE_SESSION_ID} (required to enter production)")
    p.set_defaults(fn=cmd_phase)

    p = sub.add_parser("approve", help="record the user's yes to one paid provider call")
    p.add_argument("--request", required=True, help='request file {"tool": ..., "input": {...}}')
    p.add_argument("--quote", required=True, help="the quote the user saw, word for word")
    p.add_argument("--words", required=True, help="the user's reply, word for word")
    p.add_argument("--session", required=True, help="${CLAUDE_SESSION_ID}")
    p.add_argument("--job", help="ledger job key or manifest deliverable this pays for")
    p.add_argument("--deliverable")
    p.add_argument("--again", metavar="REASON", help="this exact request was sent before: why it is sent again "
                                                      "(after looking up what happened to it)")
    p.set_defaults(fn=cmd_approve)

    p = sub.add_parser("approvals", help="list or revoke spending approvals")
    p.add_argument("action", choices=["list", "revoke"])
    p.add_argument("id", nargs="?")
    p.add_argument("--note")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_approvals)

    p = sub.add_parser("gate", help="would the guard let this call through? (spends nothing)")
    p.add_argument("action", choices=["check", "classify"])
    p.add_argument("--request", help="request file, for check")
    p.add_argument("--session", help="session id, for check")
    p.add_argument("--tool", help="tool name, for classify")
    p.add_argument("--mock-credits", nargs=2, metavar=("AVAILABLE", "REQUIRED"),
                   help="simulate an account balance and quote for gate check only")
    p.set_defaults(fn=cmd_gate)


def _plugin_version() -> str:
    from ..env import PLUGIN_DIR

    try:
        return json.loads((PLUGIN_DIR / ".claude-plugin" / "plugin.json").read_text())["version"]
    except (OSError, ValueError, KeyError):
        return "unknown"


def cmd_version(a):
    print(_plugin_version())


def cmd_doctor(a):
    from .. import env

    if a.setup:
        rc = env.setup(python=a.python)
        if rc:
            return rc
    return env.doctor(as_json=a.json)


@guard
def cmd_init(a):
    from .. import approvals, jsonio, manifest
    from ..config import EXAMPLE
    from ..workspace import Layout, pointer_file

    lay = Layout(Path(a.dir).expanduser())
    steps = []
    if lay.config.exists():
        steps.append(f"keep existing {lay.config.name}")
    else:
        steps.append(f"write {lay.config.name} from the example")
    for d in lay.human_dirs() + [lay.state, lay.extracted, lay.requests]:
        if not d.exists():
            steps.append(f"create {lay.rel(d)}/")
    if not lay.manifest.exists():
        steps.append("create .gradvault/manifest.json (phase: development)")
    if not lay.approvals.exists():
        steps.append("create .gradvault/approvals.json")
    for name in ("README.md", ".gitignore"):
        if not (lay.root / name).exists():
            steps.append(f"write {name}")
    if not a.no_activate:
        steps.append(f"set the active workspace ({pointer_file()})")
    for s in steps:
        print(("would " if a.dry_run else "") + s)
    if a.dry_run:
        return 0
    lay.root.mkdir(parents=True, exist_ok=True)
    if not lay.config.exists():
        shutil.copyfile(EXAMPLE, lay.config)
    for d in lay.human_dirs() + [lay.state, lay.extracted, lay.requests]:
        d.mkdir(parents=True, exist_ok=True)
    if not lay.manifest.exists():
        jsonio.write_json(lay.manifest, manifest.empty(jsonio.new_id("ws")))
    if not lay.approvals.exists():
        jsonio.write_json(lay.approvals, approvals.empty())
    if not (lay.root / "README.md").exists():
        jsonio.write_text(lay.root / "README.md", WORKSPACE_README)
    if not (lay.root / ".gitignore").exists():
        jsonio.write_text(lay.root / ".gitignore", GITIGNORE)
    if not a.no_activate:
        jsonio.write_text(pointer_file(), str(lay.root) + "\n")
    manifest.Workspace(lay.root).event("init", root=str(lay.root))
    print(f"workspace ready: {lay.root}")
    return 0


@guard
def cmd_use(a):
    from .. import jsonio
    from ..workspace import is_workspace, pointer_file

    root = Path(a.dir).expanduser().resolve()
    if not is_workspace(root):
        raise UserError(f"{root} is not a workspace (no gradvault.toml)")
    jsonio.write_text(pointer_file(), str(root) + "\n")
    print(f"active workspace: {root}")


@guard
def cmd_config(a):
    c = context(a)
    if a.action == "validate":
        print(f"OK: {c.layout.config}")
        return 0
    emit(c.cfg, a.json, text=json.dumps(c.cfg, indent=2, ensure_ascii=False))


@guard
def cmd_phase(a):
    from ..manifest import PHASE_ALLOWS, PHASES

    c = context(a, need_config=False)
    if a.action == "show":
        m = c.ws.load()
        cur = m["phase"]["current"]
        print(f"phase: {cur} -- {PHASE_ALLOWS[cur]}")
        nxt = PHASES[PHASES.index(cur) + 1] if cur != PHASES[-1] else None
        if nxt:
            print(f"next: {nxt} -- {PHASE_ALLOWS[nxt]} (needs the user's say-so)")
        last = m["phase"]["history"][-1]
        print(f"since {last['at']}: \"{last['note']}\"")
        return 0
    if not a.target:
        raise UserError("phase set needs a target phase")
    rec = c.ws.set_phase(a.target, a.note or "", a.session)
    print(f"phase: {rec['from']} -> {rec['phase']}")


@guard
def cmd_approve(a):
    from .. import approvals
    from ..gate import classify

    c = context(a)
    phase = c.ws.phase()
    if phase != "production":
        raise UserError(f"the workspace is in the {phase} phase; spending approvals are recorded only in production")
    req = read_request(a.request)
    if classify(req["tool"]) != "gated":
        raise UserError(f"{req['tool']} is {classify(req['tool'])}-class; only gated calls take approvals")
    from ..gate import check_photo_look, check_presenter
    check_photo_look(req["tool"].split("__")[-1], req["input"])
    check_presenter(req["tool"].split("__")[-1], req["input"], c.cfg["video"])
    data = approvals.load(c.layout)
    cap = int(c.cfg["spend"]["max_paid_calls_per_session"])
    pending = sum(1 for r in data["approvals"] if r["session"] == a.session and r["status"] == "active")
    if approvals.session_used(data, a.session) + pending >= cap:
        raise UserError(f"this session already has {cap} paid call(s) approved or spent "
                        f"(spend.max_paid_calls_per_session); the user can raise it in gradvault.toml")
    rec = approvals.add(c.layout, tool=req["tool"], tool_input=req["input"], quote=a.quote,
                        user_words=a.words, session=a.session, session_cap=cap,
                        job=a.job, deliverable=a.deliverable, again=a.again)
    c.ws.event("approval", id=rec["id"], tool=rec["tool"], request_sha256=rec["request_sha256"],
               job=a.job, session=a.session)
    print(f"{rec['id']} recorded: one {rec['tool']} call, request {rec['request_sha256'][:12]}…, "
          f"expires {rec['expires_at']}")
    print("Send the request file's `input` exactly; any change needs a new approval.")


@guard
def cmd_approvals(a):
    from .. import approvals

    c = context(a, need_config=False)
    if a.action == "revoke":
        if not a.id or not a.note:
            raise UserError("revoke needs an id and --note")
        rec = approvals.revoke(c.layout, a.id, a.note)
        c.ws.event("approval-revoked", id=rec["id"], note=a.note)
        print(f"{rec['id']} revoked")
        return 0
    data = approvals.load(c.layout)
    if a.json:
        emit(data, True)
        return 0
    if not data["approvals"]:
        print("no approvals recorded")
    for r in data["approvals"]:
        print(f"{r['id']}  {r['status']:<8} {r['tool']:<28} job={r.get('job') or '-':<12} "
              f"used {r['attempts_used']}/{r['attempts_allowed']}  {r['created']}  \"{r['user_words'][:40]}\"")


@guard
def cmd_gate(a):
    from .. import gate

    if a.action == "classify":
        if not a.tool:
            raise UserError("classify needs --tool")
        print(gate.classify(a.tool))
        return 0
    if not (a.request and a.session):
        raise UserError("check needs --request and --session")
    req = read_request(a.request)
    tool = req["tool"] if "__" in req["tool"] else f"mcp__heygen__{req['tool']}"
    if a.mock_credits:
        from decimal import Decimal, InvalidOperation

        try:
            balance, cost = map(Decimal, a.mock_credits)
        except InvalidOperation:
            raise UserError("Mock credits need two numeric values")
        if not (balance.is_finite() and cost.is_finite() and balance >= 0 and cost > 0):
            raise UserError("Mock credits need a nonnegative balance and positive finite cost")
        if balance < cost:
            raise UserError("DENY: insufficient simulated credits")
        print("Mock balance covers the quote. No account was queried.")
    d = gate.evaluate(tool, req["input"], a.session, cwd=None, spend=False, workspace=a.workspace)
    print(("PASS: " if d.allow else "DENY: ") + d.reason)
    return 0 if d.allow else 1
