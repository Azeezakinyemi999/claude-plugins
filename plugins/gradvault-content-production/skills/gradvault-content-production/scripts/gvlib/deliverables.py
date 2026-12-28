"""Deliverable records in the manifest: what was built, from what, and
whether it is still current.

Every deliverable (document, deck, quiz, storyboard, composed video) has one
record under `deliverables`, keyed by a stable id such as
`D-L-01-01-guide-en-docx`. A record names the approved lesson versions it
was built from, a hash of every input (`inputs_sha256`), the file's own hash,
automated QA results and the user's review. Rebuilding with the same inputs
is skipped; a file changed by hand is never overwritten silently.

States (computed, not stored):
  current   built from the latest approved lessons, file intact
  outdated  a lesson was re-approved, its sources changed, or settings changed
  modified  the file (or the caption file beside a video) was edited after
            it was built
  missing   the file (or its caption file) is gone

A file whose last build failed its automated checks stays failed until its
inputs change: a resumed batch reports it as failed, never as done, and the
user cannot sign it off without saying why the failure is acceptable.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from . import jsonio
from .manifest import Workspace


def deliverable_id(scope: str, kind: str, lang: str, fmt: str) -> str:
    return f"D-{scope}-{kind}-{lang}-{fmt}"


def approved_version(m: Dict[str, Any], lid: str, lang: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The latest approved version record of a lesson in `lang` (default: the
    lesson's own language), or None."""
    rec = m["lessons"].get(lid)
    if not rec:
        return None
    if lang and lang != rec.get("language"):
        from .translation import approved_record

        return approved_record(m, "lesson", lid, lang)
    ok = [v for v in rec["versions"].values() if v["status"] == "approved"]
    return max(ok, key=lambda v: v["version"]) if ok else None


def lesson_language(m: Dict[str, Any], lid: str) -> Optional[str]:
    rec = m["lessons"].get(lid) or {}
    return rec.get("language")


# Settings that change no finished file. video.presenter only says how a new storyboard starts: each one then records its
# own choice. brand.ai_disclosure stands in the texts for an upload, not in the files.
NOT_IN_OUTPUT = {"video": {"presenter"}, "brand": {"ai_disclosure"}}
EARLIER = {"video": {"presenter"}}          # how records made up to 2026-12-27 were counted; they stay valid


def config_sha(cfg: Dict[str, Any], *sections: str, leave: Dict[str, Any] = NOT_IN_OUTPUT) -> str:
    return jsonio.sha256_json({s: ({k: v for k, v in cfg[s].items() if k not in leave[s]}
                                   if s in leave and cfg.get(s) else cfg.get(s)) for s in sections})


def same_config(cfg: Dict[str, Any], sha: Optional[str], *sections: str) -> bool:
    """Are the settings still the ones this hash was made from?"""
    return sha in (config_sha(cfg, *sections), config_sha(cfg, *sections, leave=EARLIER))


def plan(ws: Workspace, did: str, inputs_sha: str, path: Path, force: bool) -> Tuple[str, str]:
    """('build'|'skip'|'refuse', reason)."""
    m = ws.load()
    rec = m["deliverables"].get(did)
    if rec is None:
        return "build", "new"
    old = ws.layout.abs(rec["path"])
    edited = old.exists() and jsonio.sha256_file(old) != rec["sha256"]
    same_place = old.resolve() == Path(path).resolve()
    if edited and same_place and not force:
        return "refuse", (f"{rec['path']} was edited after it was built; rebuilding would replace those edits. "
                          "Keep them in the master lesson instead, or pass --force (the edited file is kept "
                          "beside it as *.edited-<time>.*)")
    side = sidecar_problem(ws, rec)
    if side == "edited" and same_place and not force:
        return "refuse", (f"{rec['sidecar']['path']} (the captions beside the video) was edited after it was "
                          "built; rebuilding would replace those edits. Put caption fixes into the storyboard or "
                          "the render's captions instead, or pass --force (the edited file is kept beside it)")
    if rec.get("inputs_sha256") == inputs_sha and old.exists() and not edited and side is None and not force:
        return "skip", "unchanged"
    return "build", "inputs changed" if rec.get("inputs_sha256") != inputs_sha else "rebuild requested"


def sidecar_problem(ws: Workspace, rec: Dict[str, Any]) -> Optional[str]:
    """None, 'missing' or 'edited' for the caption file a video final
    carries beside it."""
    sc = rec.get("sidecar")
    if not sc:
        return None
    p = ws.layout.abs(sc["path"])
    if not p.exists():
        return "missing"
    return "edited" if jsonio.sha256_file(p) != sc["sha256"] else None


def keep_edited(ws: Workspace, path: Path) -> Optional[Path]:
    """Before overwriting a hand-edited file, keep a copy beside it. The
    name is never reused, so an earlier kept copy is never replaced."""
    if not path.exists():
        return None
    stamp = jsonio.now().replace(":", "").replace("-", "")[:15]
    dst = path.with_name(f"{path.stem}.edited-{stamp}{path.suffix}")
    n = 2
    while dst.exists():
        dst = path.with_name(f"{path.stem}.edited-{stamp}-{n}{path.suffix}")
        n += 1
    shutil.copy2(path, dst)
    return dst


def record(ws: Workspace, rec: Dict[str, Any]) -> Dict[str, Any]:
    path = ws.layout.abs(rec["path"])
    rec = dict(rec, sha256=jsonio.sha256_file(path), bytes=path.stat().st_size, built=jsonio.now())
    rec.setdefault("human_review", None)
    with ws.transaction() as m:
        prev = m["deliverables"].get(rec["id"])
        history = list(prev.get("history", [])) if prev else []
        if prev:
            history.append({k: prev.get(k) for k in ("path", "sha256", "built", "lessons", "inputs_sha256",
                                                     "human_review")})
            if prev.get("human_review") and prev.get("inputs_sha256") == rec.get("inputs_sha256"):
                rec["human_review"] = prev["human_review"]   # same content, review still applies
            if prev.get("publications"):
                rec["publications"] = prev["publications"]     # each entry names the file hash it posted
        rec["history"] = history[-20:]
        m["deliverables"][rec["id"]] = rec
    ws.event("deliverable-built", id=rec["id"], path=rec["path"], lessons=rec.get("lessons"))
    return rec


def _derived_stores():
    """Lesson-bound files a deliverable can be built from (record field, store)."""
    from . import assess, storyboard

    return [("assessment", assess.STORE), ("storyboard", storyboard.STORE)]


def state(ws: Workspace, rec: Dict[str, Any], m: Optional[Dict[str, Any]] = None, cfg: Optional[Dict[str, Any]] = None,
          sha: Callable[[Path], str] = jsonio.sha256_file) -> Tuple[str, List[str]]:
    """`sha`: how a file is hashed; a caller that asks often passes one that
    remembers (visibility._Seen)."""
    from .lesson import staleness

    m = m or ws.load()
    path = ws.layout.abs(rec["path"])
    if not path.exists():
        return "missing", [f"{rec['path']} is gone"]
    if sha(path) != rec["sha256"]:
        return "modified", [f"{rec['path']} was edited after it was built"]
    side = sidecar_problem(ws, rec)
    if side == "missing":
        return "missing", [f"its captions file {rec['sidecar']['path']} is gone"]
    if side == "edited":
        return "modified", [f"its captions file {rec['sidecar']['path']} was edited after it was built"]
    reasons: List[str] = []
    for l in rec.get("lessons", []):
        lang = l.get("language") if l.get("language") != lesson_language(m, l["id"]) else None
        latest = approved_version(m, l["id"], lang)
        if latest is None:
            reasons.append(f"{l['id']} has no approved version now")
            continue
        if latest["version"] != l["version"] or latest.get("revision", 0) != l.get("revision", 0):
            reasons.append(f"{l['id']} v{latest['version']} has been approved since (built from v{l['version']})")
        reasons += [f"{l['id']}: {r}" for r in staleness(ws, l["id"], l["version"])]
    if rec.get("translations"):
        from .translation import deliverable_reasons

        for t in rec["translations"]:
            reasons += deliverable_reasons(ws, t, m)
    for field, store in _derived_stores():
        a = rec.get(field)
        if not a:
            continue
        latest = store.approved_version(m, a["lesson_id"])
        if latest is None:
            reasons.append(f"the {a['lesson_id']} {store.noun} has no approved version now")
        elif latest != a["version"]:
            reasons.append(f"{store.noun} v{latest} has been approved since (built from v{a['version']})")
        else:
            reasons += [f"{store.noun}: {r}" for r in store.staleness(ws, a["lesson_id"], a["version"])]
    for name, f in rec.get("input_files", {}).items():
        fp = ws.layout.abs(f["path"])
        if not fp.exists() or sha(fp) != f["sha256"]:
            reasons.append(f"its {name} ({f['path']}) changed or is gone")
    mod = rec.get("module")
    if mod and rec.get("kind") == "handbook":
        from .curriculum import index, load_current

        included = {l["id"] for l in rec.get("lessons", [])}
        c = load_current(ws)
        if c:
            in_mod = [lid for lid, x in index(c)["lessons"].items() if x["module"] == mod]
            dlang = rec.get("language")
            new = [lid for lid in in_mod if lid not in included and approved_version(
                m, lid, dlang if dlang != lesson_language(m, lid) else None)]
            if new:
                reasons.append(f"newly approved lesson(s) not in it: {', '.join(new)}")
    if cfg is not None and rec.get("config_sha256") and rec.get("config_sections"):
        if not same_config(cfg, rec["config_sha256"], *rec["config_sections"]):
            reasons.append("brand or output settings changed since it was built")
    return ("outdated", reasons) if reasons else ("current", [])


def review(ws: Workspace, did: str, decision: str, note: str, session: Optional[str],
           accept_failed_checks: Optional[str] = None) -> Dict[str, Any]:
    """Record the user's own review of one built file. Signing off a file
    whose automated checks failed needs the user's reason in
    `accept_failed_checks` (kept in the record): the human check never
    silently overrides the automated one."""
    if decision not in ("approved", "changes-requested"):
        raise ValueError("decision must be approved or changes-requested")
    if not note.strip():
        raise ValueError("a review needs --note with the user's own words")
    with ws.transaction() as m:
        rec = m["deliverables"].get(did)
        if rec is None:
            raise KeyError(did)
        path = ws.layout.abs(rec["path"])
        if not path.exists() or jsonio.sha256_file(path) != rec["sha256"]:
            raise ValueError(f"{rec['path']} is missing or was edited after it was built; rebuild it first")
        if sidecar_problem(ws, rec):
            raise ValueError(f"its captions file {rec['sidecar']['path']} is missing or was edited after it was "
                             "built; rebuild the video first")
        qa = rec.get("qa") or {}
        if decision == "approved" and qa.get("automated") == "fail":
            if not (accept_failed_checks or "").strip():
                raise ValueError(f"{did} failed its automated checks ({'; '.join(map(str, qa.get('problems', [])[:3]))}"
                                 f"{' ...' if len(qa.get('problems', [])) > 3 else ''}). Fix the lesson and "
                                 "rebuild, or, if the user judges a failure wrong, record their reason with "
                                 "--accept-failed-checks \"<their words>\"")
        rec["human_review"] = {"decision": decision, "note": note.strip(), "at": jsonio.now(), "session": session,
                               "sha256": rec["sha256"],
                               **({"accepted_failed_checks": accept_failed_checks.strip()}
                                  if decision == "approved" and qa.get("automated") == "fail" else {})}
    ws.event("deliverable-review", id=did, decision=decision)
    return rec


def publication_state(rec: Dict[str, Any]) -> Dict[str, Any]:
    """Where the user says a file is posted. `current` is False when the
    posted copy is an earlier build than the file on disk."""
    live: Dict[str, Dict[str, Any]] = {}
    for e in rec.get("publications") or []:
        if e["status"] == "published":
            live[e["where"].lower()] = e
        else:
            live.pop(e["where"].lower(), None)
    return {"status": "published" if live else "not published",
            "where": [dict(e, current=e["sha256"] == rec.get("sha256")) for e in live.values()]}


def record_publication(ws: Workspace, did: str, status: str, where: str, note: str, url: Optional[str] = None,
                       session: Optional[str] = None) -> Dict[str, Any]:
    """Record what the user did by hand: posted a file somewhere, or took it
    down. Nothing is published by this skill; this is bookkeeping."""
    if status not in ("published", "withdrawn"):
        raise ValueError("status must be published or withdrawn")
    if not (where or "").strip():
        raise ValueError("say where with --where (for example \"YouTube\" or \"course site\")")
    if not (note or "").strip():
        raise ValueError("a publication record needs --note with the user's own words")
    if url and ("?" in url or "token" in url.lower() or "signature" in url.lower()):
        raise ValueError("give the public page address, not a signed or private link")
    with ws.transaction() as m:
        rec = m["deliverables"].get(did)
        if rec is None:
            raise KeyError(did)
        if status == "published":
            path = ws.layout.abs(rec["path"])
            if not path.exists() or jsonio.sha256_file(path) != rec["sha256"]:
                raise ValueError(f"{rec['path']} is missing or was edited after it was built; record the copy "
                                 "that was posted only after rebuilding and reviewing it")
            hr = rec.get("human_review") or {}
            if hr.get("decision") != "approved" or hr.get("sha256") != rec["sha256"]:
                raise ValueError(f"{did} has no sign-off from the user for this exact file; record their review "
                                 "first (gv.py deliverables review ...)")
        elif publication_state(rec)["status"] == "not published":
            raise ValueError(f"{did} is not recorded as published anywhere")
        e = {"status": status, "where": where.strip(), "url": url or None, "note": note.strip(),
             "at": jsonio.now(), "session": session, "sha256": rec["sha256"]}
        rec["publications"] = (list(rec.get("publications") or []) + [e])[-50:]
    ws.event("deliverable-publication", id=did, status=status, where=where.strip())
    return rec


def build_one(ws: Workspace, cfg: Dict[str, Any], *, family: str, builder_version: int, did: str, kind: str,
              fmt: str, lang: str, out: Path, meta: Dict[str, Any], blocks: List[Dict[str, Any]],
              lessons: List[Dict[str, Any]], scope: Dict[str, Any], force: bool, dry_run: bool,
              config_sections: Iterable[str], extra_inputs: Dict[str, Any],
              writer: Callable[[Path], Dict[str, Any]], extra_record: Optional[Dict[str, Any]] = None,
              check: Optional[Callable[[str], List[str]]] = None) -> Dict[str, Any]:
    """Plan, write, check and record one deliverable file.

    `writer(path)` writes the file and returns {"engine", "warnings", "text",
    "pages", "problems"?}: `text` is what was read back out of the file, and
    `problems` any family-specific check failures (e.g. slide overflow)."""
    from . import docqa
    from .lesson import content_sha

    config_sections = list(config_sections)
    extra_record = dict(extra_record or {})
    localized = [l for l in lessons if l.get("revision") and l.get("translated_from")]
    if localized:
        from .translation import labels_path

        trs = list(extra_record.get("translations", []))
        for l in localized:
            e = {"kind": "lesson", "lesson_id": l["id"], "language": l["language"], "version": l["version"],
                 "revision": l["revision"]}
            if e not in trs:
                trs.append(e)
        extra_record["translations"] = trs
        lp = labels_path(ws, lang)
        if lp.is_file() and family not in ("video", "captions"):
            extra_record["input_files"] = {**extra_record.get("input_files", {}),
                                           f"{lang} labels": {"path": ws.layout.rel(lp),
                                                              "sha256": jsonio.sha256_file(lp)}}
    # Every file the deliverable is made from counts, so a changed input
    # (labels, captions, a recording) both marks it outdated and rebuilds it.
    input_files = {name: f["sha256"] for name, f in sorted((extra_record.get("input_files") or {}).items())}
    inputs = jsonio.sha256_json({
        "family": family, "builder": builder_version, "kind": kind, "format": fmt, "language": lang,
        "lessons": [(l["id"], l["version"], content_sha(l)) for l in lessons],
        "translations": extra_record.get("translations"),
        "config": config_sha(cfg, *config_sections), **extra_inputs,
        **({"input_files": input_files} if input_files else {})})
    action, reason = plan(ws, did, inputs, out, force)
    res: Dict[str, Any] = {"id": did, "kind": kind, "format": fmt, "path": ws.layout.rel(out), "action": action,
                           "reason": reason}
    old = ws.load()["deliverables"].get(did)
    if action == "skip" and old and (old.get("qa") or {}).get("automated") == "fail":
        # Unchanged inputs give the same failure: report it, never "done".
        res.update(qa="fail", problems=list(old["qa"].get("problems", [])),
                   reason="unchanged since a build that failed its automated checks")
    if action != "build" or dry_run:
        if dry_run and action == "build":
            res["action"] = "would-build"
        return res
    if old and force and ws.layout.abs(old["path"]).resolve() == out.resolve() and out.exists() \
            and jsonio.sha256_file(out) != old["sha256"]:
        res["kept_edited_copy"] = ws.layout.rel(keep_edited(ws, out))
    if old and force and sidecar_problem(ws, old) == "edited":
        res["kept_edited_captions"] = ws.layout.rel(keep_edited(ws, ws.layout.abs(old["sidecar"]["path"])))
    w = writer(out)
    problems = list(w.get("problems", [])) + (check(w["text"]) if check else docqa.check(w["text"], {**meta, "language": lang},
                                                                                         blocks, lessons))
    rec = {
        "id": did, "family": family, "kind": kind, "format": fmt, "language": lang,
        "lesson_id": scope.get("lesson_id"), "module": scope.get("module"),
        "lessons": [{"id": l["id"], "version": l["version"], "sha256": content_sha(l), "language": l["language"],
                     **({"revision": l["revision"]} if l.get("revision") else {})} for l in lessons],
        "synthetic": meta["synthetic"], "path": ws.layout.rel(out), "inputs_sha256": inputs,
        "config_sha256": config_sha(cfg, *config_sections), "config_sections": config_sections,
        "engine": w["engine"], "pages": w.get("pages"), "builder_version": builder_version,
        "qa": {"automated": "fail" if problems else "pass", "problems": problems,
               "warnings": list(w.get("warnings", [])), "at": jsonio.now()},
        "status": "built", **extra_record,
    }
    record(ws, rec)
    res.update(action="built", engine=w["engine"], pages=w.get("pages"), warnings=w.get("warnings", []),
               qa=rec["qa"]["automated"], problems=problems)
    return res
