"""social: list, new, scenes, check, build, start.

Folders to post from by hand: one for each social page, one for each topic,
one for each post. Everything is prepared here, nothing is posted."""
from __future__ import annotations

from pathlib import Path

from . import UserError, context, emit, guard


def register(sub):
    p = sub.add_parser("social", help="folders with everything for each social page: clips, swipe pictures, questions and texts; it prepares, "
                                      "it never posts")
    p.add_argument("action", choices=["list", "new", "scenes", "check", "build", "start"])
    p.add_argument("target", nargs="?", help="a finished video (id, file or name), or its plan (a JSON file)")
    p.add_argument("--pictures", action="store_true", help="build: only draw the pictures, for a look; the folders stay as they are")
    p.add_argument("--force", action="store_true", help="build: also replace files that were changed by hand (a copy of each is kept)")
    p.add_argument("--dry-run", action="store_true", help="new: say what would be written, write nothing")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_social)


@guard
def cmd_social(a):
    from .. import social, swipe, upright, visual
    from .. import visibility as vis
    from ..compose import ComposeError

    c = context(a)
    if not social.pages(c.cfg):
        raise UserError("no pages are named in [visibility.social.pages] of gradvault.toml, so there is nothing to make folders for")
    try:
        if a.action == "list":
            return _list(a, c)
        if a.action == "start":
            print(f"wrote {c.layout.rel(social.start_here(c.ws, c.cfg))}")
            return 0
        if not a.target:
            raise UserError(f"social {a.action} needs a finished video; `gv.py social list` shows them")
        return {"new": _new, "scenes": _scenes, "check": _check, "build": _build}[a.action](a, c)
    except (vis.VisibilityError, ComposeError, swipe.SwipeError, upright.UprightError, visual.VisualError) as e:
        raise UserError(str(e)) from None


def _list(a, c):
    from .. import social

    rows = social.rows(c.ws, c.cfg)
    if a.json:
        emit([{"id": it.key, "name": it.name, "state": s, "plan": str(social.plan_path(c.ws, it))} for it, s in rows], True)
        return 0
    for it, s in rows:
        print(f"{s:<9} {it.name}\n          id: {it.key}")
    print(f"{len(rows)} finished video{'s' if len(rows) != 1 else ''}, {sum(s == 'ready' for _, s in rows)} with folders in {c.layout.rel(social.folder(c.ws, c.cfg))}")
    return 0


def _new(a, c):
    from .. import jsonio, social
    from .. import visibility as vis

    it = vis.find(c.ws, c.cfg, a.target)
    if it.kind != "video":
        raise UserError(f"{it.name} is a {it.kind}; these folders are made for a wide video")
    path = social.plan_path(c.ws, it)
    if path.exists():
        raise UserError(f"{c.layout.rel(path)} is there already. Edit it, then `gv.py social check {c.layout.rel(path)}`")
    plan = social.skeleton(c.ws, c.cfg, it)
    if not a.dry_run:
        jsonio.write_json(path, plan)
    if a.json:
        emit({"path": str(path), "written": not a.dry_run, "plan": plan}, True)
        return 0
    print(f"{'dry run: would write' if a.dry_run else 'wrote'} {c.layout.rel(path)}: {it.name}")
    print(f"what is seen when:  gv.py social scenes \"{it.key}\"\nhow:                {social.GUIDE}\nthen:               gv.py social check {c.layout.rel(path)}")
    return 0


def _scenes(a, c):
    """What is said and shown when, and pictures with a ruler to choose views from."""
    from .. import social, upright
    from .. import visibility as vis
    from .. import visibility_rules as rules

    it = vis.find(c.ws, c.cfg, a.target)
    known, cues = social.scenes(c.ws, it), vis._cues(it.captions)
    said = rules.spoken(cues)
    if a.json:
        emit({"scenes": known, "said": said}, True)
        return 0
    marks = [(s["start"], f"== {rules.tenth(s['start'])}  {s['id']}, layout {s['layout']}" + (f", card: {s['card']['title']} [{' / '.join(s['card'].get('lines', []))}]" if s.get("card") else "")) for s in known]
    lines = [(x, f"   {rules.tenth(x)} to {rules.tenth(z, True)}  " + " ".join(q.text for q in cues if x - 0.01 <= q.start < z)) for x, z, _ in said]
    for _, text in sorted([*marks, *lines], key=lambda r: r[0]):
        print(text)
    at = [s["start"] + s["seconds"] * f for s in known for f in ((.5,) if s["seconds"] < 9 else (.3, .85))] or \
         [it.seconds * (i + .5) / 24 for i in range(24)]
    out = social.made_dir(c.ws, it)
    out.mkdir(parents=True, exist_ok=True)
    print(f"look at {upright.ruler(it.files[0], at, out / 'scenes.jpg')}: the figures along the edges are the numbers for a view")
    return 0


def _load(a, c):
    from .. import jsonio, social
    from .. import visibility as vis

    p = Path(a.target).expanduser()
    p = p if p.is_absolute() or p.is_file() else c.layout.root / p
    if p.suffix != ".json":
        p = social.plan_path(c.ws, vis.find(c.ws, c.cfg, a.target))
    plan = jsonio.read_json(p)
    if plan is None:
        raise UserError(f"{c.layout.rel(p)} is not there; `gv.py social new` writes it")
    if not isinstance(plan, dict) or not isinstance(plan.get("item"), str):
        raise UserError(f"{c.layout.rel(p)} does not say which video it belongs to (\"item\")")
    return plan, vis.find(c.ws, c.cfg, plan["item"])


def _check(a, c):
    from .. import social

    plan, it = _load(a, c)
    errors, warnings = social.check(c.ws, c.cfg, plan, it)
    if a.json:
        emit({"item": it.key, "errors": errors, "warnings": warnings}, True)
        return 1 if errors else 0
    for e in errors:
        print(f"ERROR {e}")
    for w in warnings:
        print(f"WARN  {w}")
    print(f"{len(errors)} error(s), {len(warnings)} warning(s)" if errors or warnings else "OK")
    return 1 if errors else 0


def _build(a, c):
    from .. import social

    plan, it = _load(a, c)
    r = social.build(c.ws, c.cfg, plan, it, force=a.force, pictures_only=a.pictures)
    if a.json:
        emit(r, True)
        return 0
    print(f"{'pictures drawn' if a.pictures else 'ready'}: {r['name']}" + (f", {len(r['files'])} files in {r['folder']}" if r["files"] else ""))
    for f in r.get("kept", []):
        print(f"  a copy of the file that was changed by hand: {f}")
    for w in r["warnings"]:
        print(f"WARN  {w}")
    print(f"look at it before you hand it over: {c.layout.root / r['look']}" + ("" if a.pictures else ", and at the clips beside it"))
    print("nothing was posted")
    return 0
