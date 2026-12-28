"""qa: run (automated checks plus the human-review checklist), record."""
from __future__ import annotations

from . import UserError, context, emit, guard


def register(sub):
    p = sub.add_parser("qa", help="quality audit: automated checks and the human-review checklist, kept apart")
    p.add_argument("action", choices=["run", "record"])
    p.add_argument("target", nargs="*", help="run: lesson ids (default every lesson); record: the check id")
    p.add_argument("--module", help="run: every lesson of this module")
    p.add_argument("--write", action="store_true", help="run: save the report under reports/qa/")
    p.add_argument("--decision", choices=["pass", "fail"], help="record: the user's decision")
    p.add_argument("--note", default="", help="record: the user's own words")
    p.add_argument("--session", help="record: ${CLAUDE_SESSION_ID}")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_qa)


@guard
def cmd_qa(a):
    from .. import qa

    c = context(a)
    if a.action == "record":
        if len(a.target) != 1 or not a.decision:
            raise UserError("qa record CHECK_ID --decision pass|fail --note \"<the user's words>\"")
        r = qa.record(c.ws, c.cfg, a.target[0], a.decision, a.note, a.session)
        emit(r, a.json, f"recorded {r['id']}: {r['decision']} (\"{r['note']}\")")
        return 0
    res = qa.run(c.ws, c.cfg, a.target or None, a.module, write=a.write)
    if a.json:
        emit(res, True)
    else:
        sa, sh = res["automated"]["summary"], res["human"]["summary"]
        print(f"automated checks: {sa['pass']} pass, {sa['warn']} warn, {sa['fail']} fail")
        for r in res["automated"]["results"]:
            if r["status"] != "pass":
                print(f"  {r['status'].upper():4}  {r['check']}: {r['subject']}")
                for d in r["detail"][:3]:
                    print(f"          {d}")
        print(f"human review: {sh['done']} done, {sh['pending']} pending, {sh['outdated']} outdated, "
              f"{sh['failed']} failed (scripts never mark these done)")
        for i in res["human"]["items"]:
            if i["state"] != "done":
                print(f"  {i['state']:8}  {i['id']}: {i['question']}")
                if i["record"]:
                    print(f"            record: {i['record']}")
        if res.get("report"):
            print(f"report: {res['report']}")
    return 1 if res["automated"]["summary"]["fail"] else 0
