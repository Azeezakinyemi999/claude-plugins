"""visibility: due, list, new, stills, check, build, show, skip.

What makes people find a finished video, picture or set of documents:
prepared here, never published."""
from __future__ import annotations

from pathlib import Path

from . import UserError, context, emit, guard, say

STATES = {"due": "no pack yet", "outdated": "pack is out of date", "ready": "pack is ready", "skipped": "not wanted",
          "earlier": "has its texts from before", "unreadable": "can't be read"}


def register(sub):
    p = sub.add_parser("visibility", help="title, picture, texts and posts for every finished video, picture or set of "
                                          "documents; it prepares, it never publishes")
    p.add_argument("action", choices=["due", "list", "new", "stills", "check", "build", "show", "skip"])
    p.add_argument("target", nargs="?", help="new, stills, show, skip: an item's id, file or name; check, build: the pack (a JSON "
                                             "file) or its item")
    p.add_argument("--from", dest="clip", metavar="CLIP", help="stills: another clip of the presenter")
    p.add_argument("--note", default="", help="skip: the user's own words")
    p.add_argument("--missing", action="store_true", help="build: write only what is not there yet, leave every other file alone")
    p.add_argument("--force", action="store_true", help="build: also replace files that were changed by hand or made elsewhere "
                                                       "(a copy of each is kept)")
    p.add_argument("--dry-run", action="store_true", help="new, build: say what would be written, write nothing")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_visibility)


def _row(it):
    return {"id": it.key, "kind": it.kind, "name": it.name, "state": it.state, "why": it.why, "finished": it.finished,
            "language": it.language, "files": [str(p) for p in it.files], "pack": it.record.get("pack")}


@guard
def cmd_visibility(a):
    from .. import visibility as vis
    from ..compose import ComposeError

    c = context(a)
    try:
        if a.action in ("due", "list"):
            rows = vis.items(c.ws, c.cfg)
            if a.action == "due":
                rows = [it for it in rows if it.state in ("due", "outdated")]
            if a.json:
                emit([_row(it) for it in rows], True)
                return 0
            for it in rows:
                print(f"{it.state:<10} {it.kind:<9} {it.name}\n           id: {it.key}" + (f"\n           {it.why}" if it.why else "")
                      + (f"\n           next: {vis.step(c.ws, it)}" if it.state in ("due", "outdated") else ""))
            n = len(rows)
            print(f"{n} finished item{'s' if n != 1 else ''}" + (" without a pack" if a.action == "due" else ""))
            return 0
        if not a.target:
            raise UserError(f"visibility {a.action} needs an item; `gv.py visibility list` shows them")
        return {"new": _new, "stills": _stills, "check": _check, "build": _build, "show": _show, "skip": _skip}[a.action](a, c)
    except (vis.VisibilityError, ComposeError) as e:
        raise UserError(str(e)) from None


def _new(a, c):
    from .. import jsonio
    from .. import visibility as vis

    it = vis.find(c.ws, c.cfg, a.target)
    path = vis.pack_path(c.ws, it)
    if path.exists():
        raise UserError(f"{c.layout.rel(path)} is there already ({it.name}: {STATES[it.state]}). Edit it, then "
                        f"`gv.py visibility check {c.layout.rel(path)}`")
    pack = vis.skeleton(c.ws, c.cfg, it)
    if not a.dry_run:
        jsonio.write_json(path, pack)
    if a.json:
        emit({"path": str(path), "written": not a.dry_run, "pack": pack}, True)
        return 0
    print(f"{'dry run: would write' if a.dry_run else 'wrote'} {c.layout.rel(path)}: {it.name} ({it.kind})")
    if it.captions:
        print(f"what is said:   {c.layout.rel(it.captions)}")
    if it.lesson:
        print(f"the lesson:     gv.py lesson show {it.lesson[0]}")
    if it.kind == "picture" or it.kind == "downloads":
        print("look at:        " + ", ".join(c.layout.rel(p) for p in it.files[:12]))
    if it.clip:
        print(f"the presenter:  gv.py visibility stills \"{it.key}\"")
    print(f"how:            {vis.GUIDE}\nthen:           gv.py visibility check {c.layout.rel(path)}")
    return 0


def _stills(a, c):
    from .. import visibility as vis
    from .. import visual
    from ..compose import probe

    it = vis.find(c.ws, c.cfg, a.target)
    clip = Path(a.clip).expanduser() if a.clip else it.clip
    if clip is None:
        raise UserError(f"no clip of the presenter alone is known for {it.name}; name one with --from")
    clip = clip if clip.is_absolute() or clip.exists() else c.layout.root / clip
    if not clip.is_file():
        raise UserError(f"{clip} is not there")
    try:
        r = visual.stills(clip, c.layout.reports / "visibility" / it.slug / "stills", probe(clip)["duration"])
    except visual.VisualError as e:
        raise UserError(str(e)) from None
    best = [x["at"] for x in r["rows"][:6]]
    if a.json:
        emit({"sheet": str(r["sheet"]), "best": best, "ranked": r["faces"], "clip": str(clip)}, True)
        return 0
    print(f"look at {r['sheet']}: each still has its second in the corner" + ("; open eyes and a sharp face come first" if r["faces"] else ""))
    print("in the pack: \"person\": {\"at\": " + f"{best[0]:g}" + (f", \"from\": \"{c.layout.rel(clip)}\"" if clip != it.clip else "") + "}")
    return 0


def _load(a, c):
    """(pack, item) from a pack's file, or from its item."""
    from .. import jsonio
    from .. import visibility as vis

    p = Path(a.target).expanduser()
    p = p if p.is_absolute() or p.is_file() else c.layout.root / p
    if p.suffix != ".json":
        it = vis.find(c.ws, c.cfg, a.target)
        p = vis.pack_path(c.ws, it)
    pack = jsonio.read_json(p)
    if pack is None:
        raise UserError(f"{c.layout.rel(p)} is not there; `gv.py visibility new` writes it")
    if not isinstance(pack, dict) or not isinstance(pack.get("item"), str):
        raise UserError(f"{c.layout.rel(p)} does not say which item it belongs to (\"item\")")
    return pack, vis.find(c.ws, c.cfg, pack["item"])


def _check(a, c):
    from .. import visibility as vis
    from .. import visibility_rules as rules

    pack, it = _load(a, c)
    errors, warnings = rules.check(pack, c.cfg, vis.facts(c.ws, c.cfg, it))
    if a.json:
        emit({"item": it.key, "errors": errors, "warnings": warnings}, True)
        return 1 if errors else 0
    for e in errors:
        print(f"ERROR {e}")
    for w in warnings:
        print(f"WARN  {w}")
    print(f"{len(errors)} error(s), {len(warnings)} warning(s)" if errors or warnings else "OK")
    if not errors:
        print(f"next: gv.py visibility build \"{it.key}\"")
    return 1 if errors else 0


def _build(a, c):
    from .. import visibility as vis
    from .. import visual

    pack, it = _load(a, c)
    if a.missing and a.force:
        raise UserError("--missing leaves the other files alone, --force replaces them: use one of them")
    try:
        r = vis.build(c.ws, c.cfg, pack, it, dry_run=a.dry_run, force=a.force, missing=a.missing)
    except visual.VisualError as e:
        raise UserError(str(e)) from None
    if a.json:
        emit(r, True)
        return 0
    print(("dry run: would write" if a.dry_run else "ready") + f": {r['name']}")
    for f in r["files"].values():
        print(f"  {f}")
    for f in r.get("in_the_way", []):
        print(f"  in the way: {f} (made by hand or elsewhere; --missing leaves it, --force replaces it and keeps a copy)")
    for f in r.get("left_alone", []):
        print(f"  left as it is: {f}")
    for f in r["kept"]:
        print(f"  a copy of the earlier file: {f}")
    for w in r["warnings"]:
        print(f"WARN  {w}")
    if r["open_points"]:
        print("open points, for the user to decide or to give:\n" + "\n".join(f"  - {x}" for x in r["open_points"]))
    if r.get("look"):
        print(f"look at it before you hand it over: {c.layout.root / r['look']}")
    print("nothing was published or uploaded")
    if not a.dry_run:
        _then(c, it)
    return 0


def _then(c, it) -> None:
    """The step after a wide video's pack, or nothing. Whatever goes wrong
    here must not spoil the pack."""
    from .. import social

    try:
        text = social.step(c.ws, c.cfg, it)
    except Exception as e:  # noqa: BLE001
        text = f"WARN  the folders for the social pages could not be looked at ({type(e).__name__}: {e}); run `gv.py social list`"
    if text:
        print("\n" + text)


def _show(a, c):
    from .. import visibility as vis

    it = vis.find(c.ws, c.cfg, a.target)
    row = {**_row(it), "record": it.record}
    if a.json:
        emit(row, True)
        return 0
    print(f"{it.name} ({it.kind}, {it.language}): {STATES[it.state]}" + (f"; {it.why}" if it.why else ""))
    for f in [*map(c.layout.rel, it.files), *it.record.get("files", {})]:
        print(f"  {f}")
    return 0


def _skip(a, c):
    from .. import visibility as vis

    it = vis.find(c.ws, c.cfg, a.target)
    r = vis.skip(c.ws, c.cfg, it, a.note)
    say(a, f"{it.name}: no pack, as you said (\"{r['note']}\")")
    if a.json:
        emit(r, True)
    return 0


def tell(a, c, ids=None) -> None:
    """For the commands that finish something: the next step, or nothing.
    Whatever goes wrong here must not spoil what was finished."""
    from .. import visibility as vis

    try:
        text = vis.notice(c.ws, c.cfg, ids)
    except Exception as e:  # noqa: BLE001
        text = f"WARN  the list of finished items could not be read ({type(e).__name__}: {e}); run `gv.py visibility due`"
    if text:
        say(a, "\n" + text)
