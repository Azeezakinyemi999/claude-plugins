"""slides build."""
from __future__ import annotations

from . import UserError, context, emit, guard


def register(sub):
    p = sub.add_parser("slides", help="editable PowerPoint decks from approved master lessons")
    p.add_argument("action", choices=["build"])
    p.add_argument("lesson", help="lesson id (L-01-01)")
    p.add_argument("--formats", help="comma list: pptx,pdf (default pptx; pdf needs LibreOffice)")
    p.add_argument("--lang", help="language (default: the lesson's)")
    p.add_argument("--force", action="store_true", help="rebuild even if unchanged; keeps a copy of a hand-edited file")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--preview", action="store_true", help="also write slide images to reports/previews/")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_slides)


@guard
def cmd_slides(a):
    from .. import slides
    from ..documents import DocError
    from .documents import _csv, _preview, print_results

    c = context(a)
    try:
        res = slides.build(c.ws, c.cfg, a.lesson, _csv(a.formats), a.lang, a.force, a.dry_run)
    except DocError as e:
        raise UserError(str(e)) from None
    if a.preview and not a.dry_run:
        for r in res:
            if r["action"] in ("built", "skip"):
                r["preview"] = c.layout.rel(_preview(c, c.layout.abs(r["path"]))["sheet"])
    if a.json:
        emit(res, True)
    else:
        print_results(res)
    if not a.dry_run:
        from .visibility import tell

        tell(a, c, [r.get("id") for r in res])
    return 1 if any(r["action"] == "refuse" or r.get("problems") for r in res) else 0
