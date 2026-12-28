"""logo: check which logo is set and where it goes; put it on a video that is
already finished. Documents, slides and new videos get it by themselves."""
from __future__ import annotations

from . import UserError, context, emit, guard


def register(sub):
    p = sub.add_parser("logo", help="the brand logo: what is set, and the small logo on a finished video")
    p.add_argument("action", choices=["check", "video"])
    p.add_argument("file", nargs="?", help="video: the finished video (it is never changed)")
    p.add_argument("--out", help="video: the new file to write; it must not exist yet")
    p.add_argument("--corner", choices=["top-right", "top-left"], help="video: instead of watermark.video_corner")
    p.add_argument("--down", type=int, default=0, metavar="PIXELS",
                   help="video: move the logo down, below a label that sits in the corner")
    p.add_argument("--hide", action="append", default=[], metavar="FROM-TO",
                   help="video: seconds without the logo, for example 74-82; repeat for more")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_logo)


@guard
def cmd_logo(a):
    from .. import watermark as wm
    from ..compose import ComposeError

    c = context(a)
    try:
        if a.action == "check":
            return _check(a, c)
        if not a.file or not a.out:
            raise UserError("logo video needs the finished video and --out with a new file")
        res = wm.stamp(a.file, a.out, c.cfg, corner=a.corner, down=a.down, hide=wm.spans(a.hide), dry_run=a.dry_run)
        if a.json:
            emit(res, True)
        elif res["action"] == "would-stamp":
            print(f"dry run: the logo at {res['at']} in {res['source']}, saved as {res['path']}")
        else:
            print(f"logo added: {res['path']}  [{res['seconds']:.1f} s, {res['bytes'] / 1e6:.0f} MB; the sound is the same, "
                  f"the picture outside the logo too ({res['likeness_db']} dB)]")
        if not a.dry_run:
            from .visibility import tell

            tell(a, c, [c.layout.rel(res["path"])])
        return 0
    except (wm.LogoError, ComposeError) as e:
        raise UserError(str(e)) from None


def _check(a, c):
    from .. import watermark as wm

    p = wm.logo_file(c.cfg)
    w = c.cfg["watermark"]
    if p is None:
        res = {"logo": None}
        emit(res, a.json, "no logo is set. Put its PNG (with a clear background) in the workspace's assets/ folder and "
                          "name it in gradvault.toml: [brand] logo = \"assets/<name>.png\"")
        return 0
    width, height, _ = wm.png_info(p)
    res = {"logo": str(p), "size": [width, height], "drawn": list(wm.drawing(c.cfg).size), "says": wm.label(c.cfg),
           **{k: w[k] for k in ("documents", "slides", "videos", "not_on", "strength", "video_corner")}}
    on = [k for k in ("documents", "slides", "videos") if w[k]]
    emit(res, a.json, f"logo: {p} ({width} x {height}), \"{res['says']}\"\n"
                      f"on: {', '.join(on) or 'nothing'}; not on: {', '.join(w['not_on']) or '-'}\n"
                      f"pale at {w['strength']} behind pages and slides; {w['video_corner']} in videos")
    return 0
