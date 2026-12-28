"""assess: new, validate, save, approve, request-changes, show, list, build."""
from __future__ import annotations

from pathlib import Path

from . import UserError, context, emit, guard


def register(sub):
    p = sub.add_parser("assess", help="assessments from approved lessons: draft, check, approve, build")
    p.add_argument("action", choices=["new", "validate", "save", "approve", "request-changes", "show", "list",
                                       "build"])
    p.add_argument("target", nargs="?", help="lesson id (L-01-01), or an assessment JSON file for validate/save")
    p.add_argument("--version", type=int, help="approve/request-changes/show: the assessment version")
    p.add_argument("--note", default="", help="save: what changed; approve/request-changes: the user's words")
    p.add_argument("--session", help="approve: ${CLAUDE_SESSION_ID}")
    p.add_argument("--out", help="new: where to write the draft (default lessons/<id>/assessments/draft.json)")
    p.add_argument("--kinds", help="build: comma list of quiz,answer-key,item-bank (default all)")
    p.add_argument("--formats", help="build: comma list of docx,pdf,csv")
    p.add_argument("--lang", help="build: language (default the lesson's; another needs approved translations)")
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--preview", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_assess)


@guard
def cmd_assess(a):
    from .. import assess as asmt
    from .. import jsonio

    c = context(a)
    try:
        return _dispatch(a, c, asmt, jsonio)
    except asmt.AssessError as e:
        raise UserError(str(e)) from None


def _dispatch(a, c, asmt, jsonio):
    if a.action == "list":
        rows = asmt.STORE.rows(c.ws)
        if a.json:
            emit(rows, True)
        else:
            for r in rows:
                print(f"{r['lesson']}  v{r['current']} {r['status']:<17} approved: "
                      f"{('v' + str(r['approved'])) if r['approved'] else '-':<4} {'OUTDATED' if r['outdated'] else ''}")
            print(f"{len(rows)} assessment(s)")
        return 0
    if not a.target:
        raise UserError(f"assess {a.action} needs a lesson id or file")
    if a.action == "new":
        sk = asmt.skeleton(c.ws, a.target)
        out = Path(a.out) if a.out else asmt.adir(c.ws, a.target) / "draft.json"
        if out.exists():
            raise UserError(f"{out} exists; edit it, or pass --out")
        jsonio.write_json(out, sk)
        print(f"wrote {c.layout.rel(out)} for {a.target} v{sk['lesson_version']}: add items "
              f"(see workflows/assessments.md), then `gv.py assess validate {c.layout.rel(out)}`")
        return 0
    if a.action in ("validate", "save"):
        data = jsonio.read_json(Path(a.target))
        if data is None:
            raise UserError(f"{a.target} not found")
        if a.action == "validate":
            errors, warnings = asmt.check(c.ws, data, c.cfg)
            for e in errors:
                print(f"ERROR {e}")
            for w in warnings:
                print(f"WARN  {w}")
            print("OK" if not errors else f"{len(errors)} error(s)")
            return 1 if errors else 0
        res = asmt.save(c.ws, data, c.cfg, a.note)
        for w in res["warnings"]:
            print(f"WARN  {w}")
        print(f"unchanged: identical to v{res['version']}" if not res["changed"]
              else f"saved the {data['lesson_id']} assessment v{res['version']} (draft): {res['path']}")
        return 0
    lid = a.target
    if a.action in ("approve", "request-changes"):
        if a.version is None:
            raise UserError(f"{a.action} needs --version (the version the user reviewed)")
        v = asmt.decide(c.ws, c.cfg, lid, a.version, "approve" if a.action == "approve" else "request-changes",
                        a.note, a.session)
        print(f"{lid} assessment v{a.version} {v['status']}")
        return 0
    if a.action == "show":
        data, vrec = asmt.load(c.ws, lid, a.version)
        emit({"record": vrec, "assessment": data}, True)
        return 0
    # build
    from .. import assessbuild
    from ..documents import DocError
    from .documents import _csv, _preview, print_results

    try:
        res = assessbuild.build(c.ws, c.cfg, lid, _csv(a.kinds), _csv(a.formats), a.force, a.dry_run, a.lang)
    except DocError as e:
        raise UserError(str(e)) from None
    if a.preview and not a.dry_run:
        for r in res:
            if r["action"] in ("built", "skip") and r["format"] in ("docx", "pdf"):
                r["preview"] = c.layout.rel(_preview(c, c.layout.abs(r["path"]))["sheet"])
    if a.json:
        emit(res, True)
    else:
        print_results(res)
    if not a.dry_run:
        from .visibility import tell

        tell(a, c, [r.get("id") for r in res])
    return 1 if any(r["action"] == "refuse" or r.get("problems") for r in res) else 0
