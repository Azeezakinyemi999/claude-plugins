"""lesson: new, validate, save, approve, request-changes, show, list, diff, render, stale."""
from __future__ import annotations

import re
from pathlib import Path

from . import UserError, context, emit, guard

LESSON_ID = re.compile(r"L-\d{2}-\d{2}$")


def register(sub):
    p = sub.add_parser("lesson", help="master lessons: draft, check, version, approve")
    p.add_argument("action", choices=["new", "validate", "save", "approve", "request-changes", "show", "list",
                                       "diff", "render", "stale"])
    p.add_argument("target", nargs="?", help="lesson id (L-01-01); save needs a lesson JSON file, validate takes either")
    p.add_argument("--version", type=int, help="default: the current version")
    p.add_argument("--against", type=int, help="diff: the other version")
    p.add_argument("--note", default="", help="save: what changed; approve/request-changes: the user's words")
    p.add_argument("--session", help="approve: ${CLAUDE_SESSION_ID}")
    p.add_argument("--out", help="new: where to write the draft (default lessons/<id>/draft.json)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_lesson)


def _read(path: str, hint: str = ""):
    from .. import jsonio

    data = jsonio.read_json(Path(path))
    if data is None:
        raise UserError(f"{path} not found{hint}")
    return data


def _to_validate(a, c, ls):
    """The lesson `validate` checks: a file, or for a lesson id its saved
    version (--version, else the current one), else its draft. For an id it
    says which one, as a draft can be newer than the saved version."""
    if Path(a.target).is_file():
        if a.version is not None:
            raise UserError("--version goes with a lesson id, not with a file")
        return _read(a.target)
    if not LESSON_ID.match(a.target):
        return _read(a.target, "; give a lesson id (L-01-01) or a lesson JSON file")
    draft = ls.lesson_dir(c.ws, a.target) / "draft.json"
    if a.version is None and a.target not in c.ws.load()["lessons"] and draft.is_file():
        print(f"checking {c.layout.rel(draft)} (no version saved yet)")
        return _read(str(draft))
    data, vrec = ls.load_version(c.ws, a.target, a.version)
    print(f"checking {vrec['path']} ({vrec['status']})"
          + (f"; to check the draft, name its file: {c.layout.rel(draft)}" if draft.is_file() else ""))
    return data


@guard
def cmd_lesson(a):
    from .. import jsonio, lesson as ls

    c = context(a)
    try:
        return _dispatch(a, c, ls, jsonio)
    except ls.LessonError as e:
        raise UserError(str(e)) from None


def _dispatch(a, c, ls, jsonio):
    if a.action == "list":
        m = c.ws.load()
        rows = []
        for lid, r in sorted(m["lessons"].items()):
            approved = [int(v) for v, x in r["versions"].items() if x["status"] == "approved"]
            stale = ls.staleness(c.ws, lid, max(approved)) if approved else []
            rows.append({"id": lid, "title": r.get("title", ""), "current": r["current_version"],
                         "current_status": r["versions"][str(r["current_version"])]["status"],
                         "approved": max(approved) if approved else None, "outdated": bool(stale)})
        if a.json:
            emit(rows, True)
        else:
            for r in rows:
                print(f"{r['id']}  v{r['current']} {r['current_status']:<17} approved: "
                      f"{('v' + str(r['approved'])) if r['approved'] else '-':<4} "
                      f"{'OUTDATED ' if r['outdated'] else ''}{r['title']}")
            print(f"{len(rows)} lesson(s)")
        return 0
    if not a.target:
        raise UserError(f"lesson {a.action} needs a lesson id or file")

    if a.action == "new":
        sk = ls.skeleton(c.ws, a.target, c.cfg)
        out = Path(a.out) if a.out else ls.lesson_dir(c.ws, a.target) / "draft.json"
        if out.exists():
            raise UserError(f"{out} exists; edit it, or pass --out")
        jsonio.write_json(out, sk)
        print(f"wrote {c.layout.rel(out)}: fill it from the sources (`gv.py sources text ID`), then "
              f"`gv.py lesson validate {c.layout.rel(out)}`")
        return 0
    if a.action in ("validate", "save"):
        if a.action == "validate":
            data = _to_validate(a, c, ls)
            errors, warnings, src = ls.check(c.ws, data)
            for e in errors:
                print(f"ERROR {e}")
            for w in warnings:
                print(f"WARN  {w}")
            print("OK" + (f" -- {len(src)} source(s) cited" if not errors else "") if not errors
                  else f"{len(errors)} error(s)")
            return 1 if errors else 0
        data = _read(a.target, "; save needs the lesson's JSON file, such as lessons/L-01-01/draft.json")
        res = ls.save(c.ws, data, a.note)
        for w in res["warnings"]:
            print(f"WARN  {w}")
        if not res["changed"]:
            print(f"unchanged: identical to {data['id']} v{res['version']}")
        else:
            print(f"saved {data['id']} v{res['version']} (draft): {res['path']} and lesson.md")
        return 0

    lid = a.target
    if a.action in ("approve", "request-changes"):
        if a.version is None:
            raise UserError(f"{a.action} needs --version (the version the user reviewed)")
        v = ls.decide(c.ws, lid, a.version, "approve" if a.action == "approve" else "request-changes",
                      a.note, a.session)
        print(f"{lid} v{a.version} {v['status']}")
        return 0
    if a.action == "show":
        data, vrec = ls.load_version(c.ws, lid, a.version)
        emit({"record": vrec, "lesson": data} if a.json
             else ls.render_md({**data, "status": vrec["status"]}), a.json)
        return 0
    if a.action == "render":
        data, vrec = ls.load_version(c.ws, lid, a.version)
        path = c.layout.abs(vrec["path"]).with_name("lesson.md")
        jsonio.write_text(path, ls.render_md({**data, "status": vrec["status"]}))
        print(f"wrote {c.layout.rel(path)}")
        return 0
    if a.action == "diff":
        if a.version is None or a.against is None:
            raise UserError("diff needs --version A --against B")
        print(ls.diff(c.ws, lid, a.version, a.against) or "no differences")
        return 0
    if a.action == "stale":
        reasons = ls.staleness(c.ws, lid, a.version)
        print("\n".join(f"- {r}" for r in reasons) if reasons else "up to date")
        return 1 if reasons else 0
