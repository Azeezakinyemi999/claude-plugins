"""docs build; deliverables list|stale|show|review; preview."""
from __future__ import annotations

import re
from pathlib import Path

from . import UserError, context, emit, guard


def _csv(v):
    return [x.strip() for x in v.split(",") if x.strip()] if v else None


def register(sub):
    p = sub.add_parser("docs", help="Word and PDF documents from approved master lessons")
    p.add_argument("action", choices=["build"])
    p.add_argument("lesson", nargs="?", help="lesson id (L-01-01); or use --module for a handbook")
    p.add_argument("--module", help="build the module handbook (M-01)")
    p.add_argument("--kinds", help="comma list: guide,checklist,worksheet,faq,reference,template "
                                   "(default: documents.kinds in gradvault.toml)")
    p.add_argument("--formats", help="comma list: docx,pdf (default both)")
    p.add_argument("--lang", help="language (default: the lesson's)")
    p.add_argument("--force", action="store_true", help="rebuild even if unchanged; keeps a copy of a hand-edited file")
    p.add_argument("--dry-run", action="store_true", help="say what would be built, write nothing")
    p.add_argument("--preview", action="store_true", help="also write page images to reports/previews/")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_docs)

    p = sub.add_parser("deliverables", help="every built deliverable: state, QA, review, where it is posted")
    p.add_argument("action", choices=["list", "stale", "show", "review", "published", "withdrawn"])
    p.add_argument("id", nargs="?", help="deliverable id (show, review, published, withdrawn)")
    p.add_argument("--lesson", help="list: only this lesson's")
    p.add_argument("--decision", choices=["approved", "changes-requested"], help="review: the user's decision")
    p.add_argument("--where", help="published/withdrawn: where the user posted it or took it down (they do it "
                                   "by hand; this only records it)")
    p.add_argument("--url", help="published: the public page address (optional)")
    p.add_argument("--note", default="", help="review, published, withdrawn: the user's own words")
    p.add_argument("--accept-failed-checks", metavar="REASON",
                   help="review: sign off a file whose automated checks failed, with the user's reason")
    p.add_argument("--session", help="${CLAUDE_SESSION_ID}")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_deliverables)

    p = sub.add_parser("preview", help="page images and a contact sheet of a DOCX, PPTX or PDF")
    p.add_argument("target", help="a deliverable id or a file path")
    p.add_argument("--out", help="folder (default reports/previews/<name>/)")
    p.add_argument("--dpi", type=int, default=60)
    p.add_argument("--cols", type=int, default=4)
    p.set_defaults(fn=cmd_preview)


def _preview(c, path: Path, out=None, dpi=60, cols=4):
    from .. import preview as pv

    lang = path.parent.name if re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})*", path.parent.name) else ""
    name = f"{path.stem}-{lang + '-' if lang else ''}{path.suffix.lstrip('.')}"
    out = Path(out) if out else c.layout.reports / "previews" / name
    try:
        r = pv.preview(path, out, dpi=dpi, cols=cols)
    except pv.PreviewError as e:
        raise UserError(str(e)) from None
    return r


def print_results(res):
    for r in res:
        line = f"{r['action']:<14} {r['kind']:<10} {r.get('format', ''):<5} {r.get('path', '')}"
        if r["action"] == "built":
            pages = f", {r['pages']} page{'s' if r['pages'] != 1 else ''}" if r.get("pages") else ""
            line += f"  [{r['engine']}{pages}; QA {r['qa']}]"
        elif r.get("reason"):
            line += f"  ({r['reason']})"
        print(line.rstrip())
        for p in r.get("problems", []):
            print(f"    QA FAIL: {p}")
        for w in r.get("warnings", []):
            print(f"    WARN: {w}")
        if r.get("kept_edited_copy"):
            print(f"    kept the hand-edited copy: {r['kept_edited_copy']}")
        if r.get("preview"):
            print(f"    preview: {r['preview']}")


@guard
def cmd_docs(a):
    from .. import documents as docs

    c = context(a)
    if bool(a.lesson) == bool(a.module):
        raise UserError("give a lesson id or --module, not both")
    formats = _csv(a.formats)
    for f in formats or []:
        if f not in docs.FORMATS:
            raise UserError(f"unknown format {f!r}; docx or pdf")
    try:
        if a.module:
            if a.kinds and _csv(a.kinds) != ["handbook"]:
                raise UserError("--module builds the handbook only")
            res = docs.build_handbook(c.ws, c.cfg, a.module, formats, a.lang, a.force, a.dry_run)
        else:
            res = docs.build_lesson(c.ws, c.cfg, a.lesson, _csv(a.kinds), formats, a.lang, a.force, a.dry_run)
    except docs.DocError as e:
        raise UserError(str(e)) from None
    if a.preview and not a.dry_run:
        for r in res:
            if r["action"] in ("built", "skip") and r.get("path"):
                pv = _preview(c, c.layout.abs(r["path"]))
                r["preview"] = c.layout.rel(pv["sheet"])
    if a.json:
        emit(res, True)
    else:
        print_results(res)
    if not a.dry_run:
        from .visibility import tell

        tell(a, c, [r.get("id") for r in res])
    bad = [r for r in res if r["action"] == "refuse" or r.get("problems")
           or (r["action"] == "not-applicable" and r.get("explicit"))]
    return 1 if bad else 0


@guard
def cmd_deliverables(a):
    from .. import deliverables as dl

    c = context(a)
    m = c.ws.load()
    if a.action in ("list", "stale"):
        rows = []
        for did, rec in sorted(m["deliverables"].items()):
            if a.lesson and a.lesson not in [l["id"] for l in rec.get("lessons", [])]:
                continue
            st, why = dl.state(c.ws, rec, m, c.cfg)
            if a.action == "stale" and st == "current":
                continue
            hr = rec.get("human_review") or {}
            pub = dl.publication_state(rec)
            rows.append({"id": did, "state": st, "reasons": why, "path": rec["path"],
                         "qa": (rec.get("qa") or {}).get("automated", "-"),
                         "review": hr.get("decision", "pending") if hr.get("sha256") == rec["sha256"] else "pending",
                         "publication": pub})
        if a.json:
            emit(rows, True)
        else:
            for r in rows:
                posted = ", ".join(e["where"] + ("" if e["current"] else " (earlier build)")
                                   for e in r["publication"]["where"]) or "-"
                print(f"{r['state']:<9} QA {r['qa']:<5} review {r['review']:<17} posted {posted:<12} "
                      f"{r['id']}  {r['path']}")
                for w in r["reasons"]:
                    print(f"    - {w}")
            print(f"{len(rows)} deliverable(s)" + (" need attention" if a.action == "stale" else ""))
        return 1 if (a.action == "stale" and rows) else 0
    if not a.id:
        raise UserError(f"deliverables {a.action} needs an id")
    if a.action == "show":
        rec = m["deliverables"].get(a.id)
        if rec is None:
            raise UserError(f"no deliverable {a.id}")
        st, why = dl.state(c.ws, rec, m, c.cfg)
        emit({**rec, "state": st, "state_reasons": why}, True)
        return 0
    if a.action in ("published", "withdrawn"):
        rec = dl.record_publication(c.ws, a.id, a.action, a.where or "", a.note, a.url, a.session)
        pub = dl.publication_state(rec)
        print(f"{a.id}: {pub['status']}" + (f" ({', '.join(e['where'] for e in pub['where'])})" if pub["where"] else ""))
        return 0
    if not a.decision:
        raise UserError("review needs --decision approved|changes-requested and --note with the user's words")
    try:
        rec = dl.review(c.ws, a.id, a.decision, a.note, a.session, a.accept_failed_checks)
    except ValueError as e:
        raise UserError(str(e)) from None
    print(f"{a.id}: {rec['human_review']['decision']}")
    return 0


@guard
def cmd_preview(a):
    c = None
    path = Path(a.target)
    if not path.exists():
        c = context(a)
        rec = c.ws.load()["deliverables"].get(a.target)
        if rec is None:
            raise UserError(f"{a.target} is neither a file nor a deliverable id")
        path = c.layout.abs(rec["path"])
    else:
        try:
            c = context(a)
        except UserError:
            c = None
    if c is None:
        from ..preview import PreviewError, preview

        out = Path(a.out) if a.out else path.parent / f"{path.stem}-{path.suffix.lstrip('.')}-preview"
        try:
            r = preview(path, out, dpi=a.dpi, cols=a.cols)
        except PreviewError as e:
            raise UserError(str(e)) from None
    else:
        r = _preview(c, path, a.out, a.dpi, a.cols)
    print(f"{r['pages']} page(s); sheet: {r['sheet']}" + ("; first pages only" if r["truncated"] else ""))
    return 0
