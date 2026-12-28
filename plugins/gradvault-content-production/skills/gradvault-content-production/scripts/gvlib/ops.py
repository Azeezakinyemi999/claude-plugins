"""Operations across many lessons: what is outdated (`stale`), rebuilding
what needs no human decision (`update`), a whole module (`module`), many
lessons at once (`batch`) and a workspace recovery report (`recover`).

None of these spends money or asks HeyGen for anything. A paid step (a
render, a dub) is only ever listed with the command that prepares its
quote; the user's yes comes separately, one quote at a time.

Every builder skips files whose inputs have not changed, so a batch or
module run that stopped half-way is resumed by running it again: finished
files are skipped, and the rest are built.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from . import deliverables as dl
from . import jsonio
from . import lesson as ls
from .manifest import Workspace

# The temporary files jsonio's atomic writes leave behind after a crash:
# .<name>.<8 random characters>.tmp, only in folders the skill itself writes.
TRANSIENT = re.compile(r"^\..+\.[a-z0-9_]{8}\.tmp$")
MAX_UPDATE_PASSES = 5


# ---------------------------------------------------------------- helpers

def lesson_lang(m: Dict[str, Any], lid: str) -> str:
    return (m["lessons"].get(lid) or {}).get("language") or "en"


def _lang_arg(m: Dict[str, Any], rec: Dict[str, Any]) -> Optional[str]:
    lid = rec.get("lesson_id") or ((rec.get("lessons") or [{}])[0]).get("id")
    lang = rec.get("language")
    return lang if lid and lang and lang != lesson_lang(m, lid) else None


def _err(e: Exception) -> str:
    return str(e.args[0]) if e.args else str(e)


def rebuild(ws: Workspace, cfg: Dict[str, Any], rec: Dict[str, Any], dry_run: bool = False
            ) -> List[Dict[str, Any]]:
    """Run the builder that made deliverable `rec`, for that one file. Raises
    the builder's own refusal when an input still needs a human decision."""
    from . import assessbuild, documents, slides, video

    m = ws.load()
    lid, fam, kind, fmt = rec.get("lesson_id"), rec["family"], rec["kind"], rec["format"]
    lang = _lang_arg(m, rec)
    if fam == "documents" and kind == "handbook":
        hb_lang = rec.get("language")
        return documents.build_handbook(ws, cfg, rec["module"], formats=[fmt], dry_run=dry_run,
                                        lang=hb_lang if hb_lang != cfg["languages"]["default"] else None)
    if fam == "documents":
        return documents.build_lesson(ws, cfg, lid, kinds=[kind], formats=[fmt], lang=lang, dry_run=dry_run)
    if fam == "slides":
        return slides.build(ws, cfg, lid, formats=[fmt], lang=lang, dry_run=dry_run)
    if fam == "assessments":
        return assessbuild.build(ws, cfg, lid, kinds=[kind], formats=[fmt], lang=lang, dry_run=dry_run)
    if fam == "captions":
        return video.subtitles(ws, cfg, lid, rec["language"], dry_run=dry_run)[:1]
    if fam == "video" and kind == "video-subtitled":
        return video.subtitles(ws, cfg, lid, rec["language"], burn=True, dry_run=dry_run)
    if fam == "video":
        r = dict(video.compose_lesson(ws, cfg, lid, final=True, dry_run=dry_run, lang=lang))
        r.setdefault("id", rec["id"])
        r.setdefault("path", rec["path"])
        if r.get("action") == "would-compose":
            r["action"] = "would-build"
        return [r]
    raise ValueError(f"no builder for {fam}/{kind}")


# ---------------------------------------------------------------- stale

def stale(ws: Workspace, cfg: Dict[str, Any], lessons: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Everything outdated, each with its reasons and the next step. `auto`
    means `gv.py update` can rebuild it without a human decision."""
    from . import assess, storyboard
    from . import translation as tr

    m = ws.load()
    want = set(lessons or [])
    keep = (lambda lid: not want or lid in want)
    out: List[Dict[str, Any]] = []
    for lid, r in sorted(m["lessons"].items()):
        if not keep(lid):
            continue
        approved = [int(v) for v, x in r["versions"].items() if x["status"] == "approved"]
        if approved:
            reasons = ls.staleness(ws, lid, max(approved))
            if reasons:
                out.append({"what": "lesson", "id": lid, "lesson": lid, "language": r.get("language"),
                            "reasons": reasons, "auto": False,
                            "next": f"revise the lesson against its changed sources, then your approval "
                                    f"(`gv.py lesson new {lid}`, workflows/lessons.md)"})
    for store, cmd in ((assess.STORE, "assess"), (storyboard.STORE, "storyboard")):
        for lid in sorted(m.get(store.key, {})):
            if not keep(lid):
                continue
            v = store.approved_version(m, lid)
            if v is None:
                continue
            reasons = store.staleness(ws, lid, v)
            if reasons:
                out.append({"what": store.noun, "id": f"{lid} {store.noun} v{v}", "lesson": lid, "language": None,
                            "reasons": reasons, "auto": False,
                            "next": f"revise it against the approved lesson, then your approval "
                                    f"(`gv.py {cmd} new {lid}`)"})
    for row in tr.rows(ws, cfg):
        if row["outdated"] and keep(row["lesson"]):
            what = "labels" if row["kind"] == "labels" else f"{row['kind']} translation"
            out.append({"what": what, "id": f"{row['lesson']} {row['kind']} {row['language']}",
                        "lesson": row["lesson"], "language": row["language"], "reasons": row["outdated"],
                        "auto": False,
                        "next": "translate the changed parts again, then a fluent reviewer's approval "
                                "(workflows/translation.md)"})
    will_rebuild: List[str] = []
    for did, rec in sorted(m["deliverables"].items(), key=lambda kv: (_rank(kv[1]), kv[0])):
        lid = rec.get("lesson_id")
        if lid and not keep(lid):
            continue
        if not lid and want and not (set(l["id"] for l in rec.get("lessons", [])) & want):
            continue
        st, reasons = dl.state(ws, rec, m, cfg)
        if st == "current":
            continue
        posted = [e["where"] for e in dl.publication_state(rec)["where"]]
        if posted:   # the user replaces a posted copy by hand; the skill never publishes
            reasons = list(reasons) + [f"you posted it ({', '.join(posted)}): the posted copy is now outdated too"]
        item = {"what": "file", "id": did, "lesson": lid, "language": rec.get("language"), "state": st,
                "path": rec["path"], "reasons": reasons}
        if st == "modified":
            item.update(auto=False, next="edited by hand after it was built: move the change into the master "
                                         "lesson, or rebuild with --force (the edited copy is kept beside it)")
        else:
            try:
                res = rebuild(ws, cfg, rec, dry_run=True)
                bad = [x for x in res if x.get("action") == "refuse"]
                if bad:
                    item.update(auto=False, next=bad[0].get("reason", "refused"))
                else:
                    item.update(auto=True, next="gv.py update")
            except Exception as e:  # the builder's refusal names what is missing
                msg = _err(e)
                first = [d for d in will_rebuild if d in msg]
                if first:   # blocked only by a file update rebuilds earlier in the same run
                    item.update(auto=True, next=f"gv.py update (after {', '.join(first)})")
                else:
                    item.update(auto=False, next=f"blocked: {msg}")
        if item.get("auto"):
            will_rebuild.append(did)
        out.append(item)
    return out


def _rank(rec: Dict[str, Any]) -> int:
    """Build order: documents, decks and assessments before the videos that
    show them, finals before the captions and subtitled copies made from them."""
    if rec["family"] == "video":
        return 2 if rec["kind"] == "video-subtitled" else 1
    return 2 if rec["family"] == "captions" else 0


# ---------------------------------------------------------------- update

def _selector(m: Dict[str, Any], cfg: Dict[str, Any], only: Optional[List[str]]):
    """`--only` terms: ids, languages, formats, and kinds or families. Terms
    of one sort are alternatives; sorts combine, so `slides,fr` means the
    French decks and `guide,checklist,pdf` the PDFs of either."""
    if not only:
        return lambda x: True
    recs = m["deliverables"]
    langs = set(cfg["languages"]["enabled"]) | {cfg["languages"]["default"]} | \
        {r.get("language") for r in recs.values() if r.get("language")}
    fmts = {r["format"] for r in recs.values()} | {"docx", "pdf", "pptx", "csv", "mp4", "srt"}
    whats = {r["kind"] for r in recs.values()} | {r["family"] for r in recs.values()} | _known_kinds()
    dims: Dict[str, set] = {"id": set(), "language": set(), "format": set(), "what": set()}
    for t in only:
        if t in recs:
            dims["id"].add(t)
        elif t in langs:
            dims["language"].add(t)
        elif t in fmts:
            dims["format"].add(t)
        elif t in whats:
            dims["what"].add(t)
        else:
            raise ValueError(f"--only {t!r} is not a deliverable id, language ({', '.join(sorted(langs))}), "
                             f"format ({', '.join(sorted(fmts))}) or kind ({', '.join(sorted(whats))})")

    def ok(x):
        rec = recs[x["id"]]
        have = {"id": {x["id"]}, "language": {rec.get("language") or ""}, "format": {rec["format"]},
                "what": {rec["kind"], rec["family"]}}
        return all(not want or want & have[d] for d, want in dims.items())
    return ok


def _known_kinds() -> set:
    from . import assessbuild, docbuild

    return set(docbuild.ALL_KINDS) | set(assessbuild.KINDS) | {
        "slides", "video", "video-subtitled", "captions", "documents", "assessments"}


def update(ws: Workspace, cfg: Dict[str, Any], lessons: Optional[List[str]] = None,
           only: Optional[List[str]] = None, dry_run: bool = False, max_files: Optional[int] = None,
           force: bool = False) -> Dict[str, Any]:
    """Rebuild outdated or missing files whose inputs are approved and
    current. `only` selects deliverable ids, kinds (guide, slides, quiz,
    video ...), families or languages. Nothing that needs a decision is
    done; it is listed instead."""
    done: List[Dict[str, Any]] = []
    failed: List[Dict[str, Any]] = []
    waiting: List[Dict[str, Any]] = []
    tried: set = set()
    everything: List[Dict[str, Any]] = []
    # A rebuilt file can make the files made from it outdated (a final video,
    # then its captions), so passes repeat until one rebuilds nothing new.
    for _ in range(1 if dry_run else MAX_UPDATE_PASSES):
        everything = stale(ws, cfg, lessons)
        selected = _selector(ws.load(), cfg, only)
        waiting, progressed = [], False
        for x in [x for x in everything if x["what"] == "file" and selected(x) and x["id"] not in tried]:
            if max_files is not None and len(done) >= max_files:
                waiting.append({**x, "next": f"not reached (--max {max_files}); run update again"})
                continue
            forced = force and x.get("state") == "modified"
            if not x["auto"] and not forced:
                waiting.append(x)
                continue
            rec = ws.load()["deliverables"][x["id"]]
            if dry_run and x["next"] != "gv.py update":
                done.append({**x, "results": [{"id": x["id"], "action": "would-build", "path": rec["path"],
                                               "reason": x["next"]}]})
                continue
            try:
                res = _force(ws, cfg, rec, dry_run) if forced else rebuild(ws, cfg, rec, dry_run=dry_run)
            except Exception as e:  # a refusal: something upstream still needs a decision
                waiting.append({**x, "auto": False, "next": f"blocked: {_err(e)}"})
                continue
            rows = [{k: r.get(k) for k in ("id", "action", "path", "qa", "reason")} for r in res]
            own = [r for r in rows if r.get("id") == x["id"]] or rows   # a builder may touch a sibling file too
            if any(r.get("action") == "refuse" for r in own):
                waiting.append({**x, "auto": False, "next": next(r.get("reason") for r in own
                                                                 if r.get("action") == "refuse")})
                continue
            tried.add(x["id"])
            progressed = True
            bad = [r for r in own if r.get("qa") == "fail"]
            (failed if bad else done).append({**x, "results": own, **({"error": "; ".join(
                f"{r['id']}: automated QA failed" for r in bad)} if bad else {})})
        if not progressed:
            break
    ws.event("update", dry_run=dry_run, rebuilt=len(done), waiting=len(waiting), failed=len(failed))
    return {"rebuilt" if not dry_run else "would_rebuild": done, "waiting": waiting, "failed": failed,
            "other_outdated": [x for x in everything if x["what"] != "file"], "dry_run": dry_run}


def _force(ws, cfg, rec, dry_run):
    from . import assessbuild, documents, slides

    m = ws.load()
    lid, fam, kind, fmt = rec.get("lesson_id"), rec["family"], rec["kind"], rec["format"]
    lang = _lang_arg(m, rec)
    if fam == "documents" and kind != "handbook":
        return documents.build_lesson(ws, cfg, lid, kinds=[kind], formats=[fmt], lang=lang, force=True,
                                      dry_run=dry_run)
    if fam == "slides":
        return slides.build(ws, cfg, lid, formats=[fmt], lang=lang, force=True, dry_run=dry_run)
    if fam == "assessments":
        return assessbuild.build(ws, cfg, lid, kinds=[kind], formats=[fmt], lang=lang, force=True, dry_run=dry_run)
    raise ValueError(f"--force rebuilds of {fam}/{kind} are done with its own command")


# ---------------------------------------------------------------- module and batch

PARTS = ("docs", "slides", "assess")


def produce_lesson(ws: Workspace, cfg: Dict[str, Any], lid: str, lang: Optional[str] = None,
                   parts=PARTS, dry_run: bool = False) -> Dict[str, Any]:
    """Every free deliverable of one lesson: documents, slides and (when an
    assessment is approved) quiz, key and item bank. Video is reported, not
    requested."""
    from . import assess, assessbuild, documents, slides, storyboard
    from . import translation as tr

    m = ws.load()
    row: Dict[str, Any] = {"lesson": lid, "language": lang or lesson_lang(m, lid), "parts": {}, "needs": []}
    if lang and lang == lesson_lang(m, lid):
        lang = None
    try:
        documents.ready_lesson(ws, lid, lang, "building")
    except Exception as e:
        row["needs"].append(_err(e))
        row["status"] = "waiting"
        return row
    builders: Dict[str, Callable[[], List[Dict[str, Any]]]] = {
        "docs": lambda: documents.build_lesson(ws, cfg, lid, lang=lang, dry_run=dry_run),
        "slides": lambda: slides.build(ws, cfg, lid, lang=lang, dry_run=dry_run),
        "assess": lambda: assessbuild.build(ws, cfg, lid, lang=lang, dry_run=dry_run),
    }
    for part in parts:
        if part == "assess" and assess.STORE.approved_version(m, lid) is None:
            row["parts"][part] = {"status": "waiting", "detail": "no approved assessment yet"}
            row["needs"].append(f"an approved assessment (`gv.py assess new {lid}`)")
            continue
        try:
            res = builders[part]()
            acts = [r.get("action") for r in res]
            fails = [r for r in res if (r.get("qa") or "") == "fail" or r.get("action") == "refuse"]
            row["parts"][part] = {"status": "failed" if fails else "ok",
                                  ("would_build" if dry_run else "built"): acts.count("built") + acts.count("would-build"),
                                  "unchanged": acts.count("skip"),
                                  "files": [r.get("path") for r in res if r.get("path")]}
            if fails:
                row["parts"][part]["detail"] = "; ".join(f"{r.get('id')}: {r.get('reason') or 'QA fail'}"
                                                          for r in fails)
        except Exception as e:
            row["parts"][part] = {"status": "waiting", "detail": _err(e)}
            row["needs"].append(_err(e))
    sv = storyboard.STORE.approved_version(m, lid)
    vkey = f"{sv}-{lang}" if lang else str(sv)
    vrec = (m.get("videos", {}).get(lid) or {}).get(vkey)
    if sv is None:
        row["video"] = "no approved storyboard"
    elif not vrec:
        row["video"] = (f"storyboard v{sv} approved; render not requested (`gv.py video request {lid}"
                        f"{' --lang ' + lang if lang else ''}`, then the user's yes to its quote)")
    else:
        did = f"D-{lid}-video-{lang or lesson_lang(m, lid)}-mp4"
        row["video"] = ("final video built" if did in m["deliverables"]
                        else f"render job {vrec.get('key')} registered; see `gv.py video status {lid}`")
    if lang:
        for kind in ("lesson", "assessment", "storyboard"):
            pend = tr.latest(tr.records(m, kind, lid, lang))
            if pend and pend["status"] == "draft":
                row["needs"].append(f"fluent review of the {lang} {kind} translation r{pend['revision']}")
    statuses = [p["status"] for p in row["parts"].values()]
    row["status"] = "failed" if "failed" in statuses else ("partial" if "waiting" in statuses else "ok")
    return row


def module(ws: Workspace, cfg: Dict[str, Any], mid: str, lang: Optional[str] = None, parts=PARTS,
           dry_run: bool = False) -> Dict[str, Any]:
    from . import documents
    from .curriculum import index, load_current

    cur = load_current(ws)
    if not cur:
        raise ValueError("no approved curriculum yet (workflows/onboarding.md)")
    idx = index(cur)
    lids = [lid for lid, x in sorted(idx["lessons"].items(), key=lambda kv: kv[1]["order"]) if x["module"] == mid]
    if not lids:
        raise ValueError(f"module {mid} has no lessons in the approved curriculum")
    rows = [produce_lesson(ws, cfg, lid, lang, parts, dry_run) for lid in lids]
    hb: Dict[str, Any]
    try:
        res = documents.build_handbook(ws, cfg, mid, lang=lang if lang != cfg["languages"]["default"] else None,
                                       dry_run=dry_run)
        hb = {"status": "ok", "files": [r.get("path") for r in res if r.get("path")],
              "actions": [r.get("action") for r in res]}
    except Exception as e:
        hb = {"status": "waiting", "detail": _err(e)}
    ws.event("module", module=mid, language=lang, dry_run=dry_run,
             lessons={r["lesson"]: r["status"] for r in rows})
    return {"module": mid, "language": lang or cfg["languages"]["default"], "lessons": rows, "handbook": hb,
            "dry_run": dry_run}


def batch(ws: Workspace, cfg: Dict[str, Any], lessons: Optional[List[str]] = None, ready: bool = False,
          lang: Optional[str] = None, parts=PARTS, max_lessons: Optional[int] = None,
          dry_run: bool = False) -> Dict[str, Any]:
    """Produce many lessons, one after another. A failure in one lesson is
    recorded and the batch goes on; running it again resumes (built files
    are skipped as unchanged)."""
    from .curriculum import index, load_current

    m = ws.load()
    if lessons:
        lids = list(lessons)
    elif ready:
        cur = load_current(ws)
        order = {lid: x["order"] for lid, x in index(cur)["lessons"].items()} if cur else {}
        lids = sorted((lid for lid, r in m["lessons"].items()
                       if any(x["status"] == "approved" for x in r["versions"].values())),
                      key=lambda l: (order.get(l, 10 ** 6), l))
    else:
        raise ValueError("name lessons (--lessons L-01-01,L-01-02) or pass --ready for every approved lesson")
    unknown = [l for l in lids if l not in m["lessons"]]
    if unknown:
        raise ValueError(f"unknown lesson(s): {', '.join(unknown)}")
    rows, skipped = [], []
    for lid in lids:
        if max_lessons is not None and len(rows) >= max_lessons:
            skipped.append(lid)
            continue
        try:
            rows.append(produce_lesson(ws, cfg, lid, lang, parts, dry_run))
        except Exception as e:  # keep going; the next run resumes
            rows.append({"lesson": lid, "status": "failed", "parts": {}, "needs": [_err(e)]})
    ws.event("batch", language=lang, dry_run=dry_run, lessons={r["lesson"]: r["status"] for r in rows},
             not_reached=skipped)
    return {"lessons": rows, "not_reached": skipped, "dry_run": dry_run}


# ---------------------------------------------------------------- recover

def _jobs(run: Path) -> Dict[str, Any]:
    d = jsonio.read_json(run / "jobs.json") or {}
    return d.get("jobs", {})


def _recorded_paths(node: Any):
    """Every `path` string recorded anywhere in the manifest."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "path" and isinstance(v, str):
                yield v
            else:
                yield from _recorded_paths(v)
    elif isinstance(node, list):
        for v in node:
            yield from _recorded_paths(v)


def recover(ws: Workspace, cfg: Dict[str, Any], clean_temp: bool = False, min_age_s: float = 600.0
            ) -> Dict[str, Any]:
    """What an interruption may have left behind, and what to do about each.
    Changes nothing, except removing leftover temporary files with
    `clean_temp`: only the skill's own `.name.XXXXXXXX.tmp` files, older
    than ten minutes, in the folders it writes (never sources/, assets/,
    recordings/ or videos/)."""
    from . import approvals
    from .manifest import invariants

    out: Dict[str, Any] = {"manifest": [], "temp_files": [], "jobs": [], "files": [], "versions": [],
                           "approvals": []}
    m = ws.load()
    out["manifest"] = invariants(m)
    now = time.time()
    L = ws.layout
    machine = [L.state, L.curriculum, L.lessons, L.deliverables, L.glossary, L.reports]
    for p in sorted(x for d in machine if d.is_dir() for x in d.rglob("*.tmp")):
        if not TRANSIENT.match(p.name):
            continue
        age = now - p.stat().st_mtime
        row = {"path": ws.layout.rel(p), "age_s": round(age)}
        if clean_temp and age >= min_age_s:
            p.unlink()
            row["removed"] = True
        out["temp_files"].append(row)
    for lid, by in sorted(m.get("videos", {}).items()):
        for k, rec in sorted(by.items()):
            if not rec.get("key") or not rec.get("run"):
                continue
            job = _jobs(ws.layout.abs(rec["run"])).get(rec["key"]) or {}
            st = job.get("status")
            nxt = {
                "submitting": "the call may or may not have reached HeyGen: reconcile with lookup_videos "
                              f"(title {rec['key']}) before anything else; never resubmit to check",
                "unknown": f"reconcile with lookup_videos (title {rec['key']}); resubmit only with a new yes",
                "submitted": "poll get_video for its video id (status checks never resubmit)",
                "processing": "poll get_video for its video id (status checks never resubmit)",
                "completed": "download the video and captions now (signed links expire), then mark it downloaded",
                "failed": "a new render needs a new yes from the user",
                "approved": "approved in an earlier session: a render needs a fresh yes in this session",
            }.get(st)
            if nxt:
                out["jobs"].append({"lesson": lid, "video": k, "key": rec["key"], "status": st,
                                    "video_id": job.get("video_id"), "next": nxt})
    for did, rec in sorted(m["deliverables"].items()):
        p = ws.layout.abs(rec["path"])
        if not p.exists():
            out["files"].append({"id": did, "path": rec["path"], "problem": "missing",
                                 "next": "gv.py update rebuilds it"})
        elif jsonio.sha256_file(p) != rec["sha256"]:
            out["files"].append({"id": did, "path": rec["path"], "problem": "edited after it was built",
                                 "next": "keep it (and move the change into the lesson) or rebuild with --force"})
    for lid, r in sorted(m["lessons"].items()):
        for v, x in sorted(r["versions"].items()):
            p = ws.layout.abs(x["path"]) if x.get("path") else None
            if p is None:
                continue
            if not p.exists():
                out["versions"].append({"what": f"lesson {lid} v{v}", "path": x["path"], "problem": "missing"})
                continue
            data = jsonio.read_json(p)
            if data is None or ls.content_sha(data) != x["sha256"]:
                out["versions"].append({"what": f"lesson {lid} v{v}", "path": x["path"],
                                        "problem": "changed since it was saved; save the change as a new version"})
    from . import translation as tr

    for kind, by_lesson in (m.get("translations") or {}).items():
        if kind == "labels":
            continue
        for lid, by_lang in by_lesson.items():
            for lang, node in by_lang.items():
                for key, x in node["versions"].items():
                    data = jsonio.read_json(ws.layout.abs(x["path"]))
                    if data is None or tr.content_sha(data) != x["sha256"]:
                        out["versions"].append({"what": f"{kind} translation {lid} {lang} {key}", "path": x["path"],
                                                "problem": "missing or changed since it was saved"})
    recorded = set(_recorded_paths(m))
    if L.lessons.is_dir():
        for p in sorted(L.lessons.rglob("*.json")):
            parts = p.relative_to(L.lessons).parts
            versioned = any(re.fullmatch(r"v\d+", x) for x in parts[:-1]) or re.fullmatch(r"r\d+\.json", p.name)
            if versioned and L.rel(p) not in recorded:
                out["versions"].append({
                    "what": "unrecorded version file", "path": L.rel(p),
                    "problem": "on disk but not in the manifest (a save interrupted before it was recorded)",
                    "next": "run the same save again: the same content is taken up as that version; if the "
                            "file is not from an interrupted save, move it out of the workspace"})
    for a in approvals.active(ws.layout):
        out["approvals"].append({k: a.get(k) for k in ("id", "tool", "job", "session", "expires_at", "quote")})
    out["ok"] = not any(out[k] for k in ("manifest", "jobs", "files", "versions")) and \
        not any(not t.get("removed") for t in out["temp_files"])
    return out
