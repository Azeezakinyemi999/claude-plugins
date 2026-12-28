"""Quality-control audit: automated checks and the human-review checklist,
kept apart.

- `automated()` runs checks a script can decide: schema and structure,
  sourcing, alignment, staleness, file integrity (hash, re-open, page and
  slide counts, fonts embedded, media streams), ledger consistency and
  translation state. Each result is pass, warn or fail.
- `human()` lists what only a person can judge: accuracy and stance,
  time-sensitive facts, contradictions, assessment quality, translation
  fluency, visual quality, brand feel, pronunciation and final sign-off.
  A script never marks these as passed. Each item shows the decision the
  user recorded (with their words), or what is pending and the command
  that records it. A decision is tied to the hash of what was reviewed,
  so it lapses when that changes.
"""
from __future__ import annotations

import csv
import io
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import deliverables as dl
from .. import jsonio
from .. import lesson as ls
from ..manifest import Workspace

RECORDABLE = ("time-sensitive", "brand")      # human checks with no other recording command


def _r(check: str, subject: str, status: str, detail: Optional[List[str]] = None) -> Dict[str, Any]:
    return {"check": check, "subject": subject, "status": status, "detail": list(detail or [])}


def scope_lessons(ws: Workspace, lessons: Optional[List[str]], module: Optional[str]) -> List[str]:
    m = ws.load()
    if lessons:
        unknown = [l for l in lessons if l not in m["lessons"]]
        if unknown:
            raise ValueError(f"unknown lesson(s): {', '.join(unknown)}")
        return list(lessons)
    if module:
        from ..curriculum import index, load_current

        cur = load_current(ws)
        if not cur:
            raise ValueError("no approved curriculum yet")
        lids = [lid for lid, x in sorted(index(cur)["lessons"].items(), key=lambda kv: kv[1]["order"])
                if x["module"] == module]
        if not lids:
            raise ValueError(f"module {module} has no lessons")
        return [l for l in lids if l in m["lessons"]]
    return sorted(m["lessons"])


def _approved(m, lid) -> Optional[int]:
    r = m["lessons"].get(lid) or {}
    v = [int(k) for k, x in r.get("versions", {}).items() if x["status"] == "approved"]
    return max(v) if v else None


# ---------------------------------------------------------------- file checks

def reopen(path: Path, rec: Dict[str, Any]) -> List[str]:
    """Problems found by opening the file again with its own reader. A
    message starting "warn: " is a warning; the rest are failures."""
    fmt = rec["format"]
    try:
        if fmt == "docx":
            from docx import Document

            d = Document(str(path))
            if not any(p.text.strip() for p in d.paragraphs):
                return ["the document has no text"]
        elif fmt == "pptx":
            from pptx import Presentation

            n = len(Presentation(str(path)).slides)
            if rec.get("pages") and n != rec["pages"]:
                return [f"{n} slides, but {rec['pages']} were recorded"]
            if n == 0:
                return ["the deck has no slides"]
        elif fmt == "pdf":
            return _pdf(path, rec)
        elif fmt == "csv":
            rows = list(csv.reader(io.StringIO(path.read_text(encoding="utf-8-sig"))))
            if len(rows) < 2:
                return ["the CSV has no data rows"]
            if len({len(r) for r in rows}) != 1:
                return ["the CSV rows have different numbers of columns"]
        elif fmt == "srt":
            from .. import timing

            cues = timing.parse_srt(path.read_text(encoding="utf-8-sig"))
            if not cues:
                return ["no captions in the file"]
            if any(c.end <= c.start for c in cues) or any(b.start < a.start for a, b in zip(cues, cues[1:])):
                return ["caption times overlap or run backwards"]
        elif fmt == "mp4":
            return _mp4(path, rec)
    except Exception as e:  # any reader failure is a finding, not a crash
        return [f"could not be opened: {type(e).__name__}: {e}"]
    return []


def _pdf(path: Path, rec: Dict[str, Any]) -> List[str]:
    from pypdf import PdfReader

    r = PdfReader(str(path))
    out = []
    if rec.get("pages") and len(r.pages) != rec["pages"]:
        out.append(f"{len(r.pages)} pages, but {rec['pages']} were recorded")
    loose = set()
    for page in r.pages:
        fonts = ((page.get("/Resources") or {}).get_object().get("/Font") or {})
        for f in fonts.get_object().values():
            f = f.get_object()
            desc = f.get("/FontDescriptor")
            if desc is None and f.get("/DescendantFonts"):
                desc = f["/DescendantFonts"][0].get_object().get("/FontDescriptor")
            if desc is None:
                loose.add(str(f.get("/BaseFont")))
                continue
            desc = desc.get_object()
            if not any(k in desc for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                loose.add(str(f.get("/BaseFont")))
    if loose:
        out.append(f"warn: font(s) not embedded: {', '.join(sorted(loose))} (other computers may substitute them)")
    return out


def _mp4(path: Path, rec: Dict[str, Any]) -> List[str]:
    if not shutil.which("ffprobe"):
        return []
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                        "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        return ["ffprobe could not read it"]
    info = json.loads(p.stdout or "{}")
    kinds = {s.get("codec_type") for s in info.get("streams", [])}
    out = [f"no {k} stream" for k in ("video", "audio") if k not in kinds]
    dur = float((info.get("format") or {}).get("duration") or 0)
    if rec.get("seconds") and abs(dur - float(rec["seconds"])) > 0.5:
        out.append(f"runs {dur:.1f} s, but {rec['seconds']} s were recorded")
    return out


# ---------------------------------------------------------------- automated

def automated(ws: Workspace, cfg: Dict[str, Any], lids: List[str]) -> List[Dict[str, Any]]:
    from .. import assess, glossary, storyboard
    from .. import translation as tr
    from ..curriculum import check as ccheck, load_current
    from ..manifest import invariants

    m = ws.load()
    out: List[Dict[str, Any]] = []
    inv = invariants(m)
    out.append(_r("manifest", "workspace", "fail" if inv else "pass", inv))
    cur = load_current(ws)
    if cur:
        e, w = ccheck(cur)
        cv = (m.get("curriculum") or {}).get("version")
        out.append(_r("curriculum", f"curriculum v{cv}", "fail" if e else ("warn" if w else "pass"), e + w))
    if (ws.layout.glossary / "terminology.json").exists():
        e, w = glossary.validate_file(ws, cfg)
        out.append(_r("glossary", "glossary/terminology.json", "fail" if e else ("warn" if w else "pass"), e + w))
    for lid in lids:
        v = _approved(m, lid)
        if v is None:
            out.append(_r("lesson approved", lid, "warn", ["no approved version yet; nothing is built from it"]))
            continue
        data, _ = ls.load_version(ws, lid, v)
        e, w, _ = ls.check(ws, {k: x for k, x in data.items() if k not in ls.SET_BY_TOOL})
        w = [x for x in w if "confirm it is still current" not in x]   # listed for a person instead
        out.append(_r("lesson sources and structure", f"{lid} v{v}", "fail" if e else ("warn" if w else "pass"),
                      e + w))
        st = ls.staleness(ws, lid, v)
        out.append(_r("lesson current", f"{lid} v{v}", "fail" if st else "pass", st))
        unv = data.get("unverified_claims", [])
        out.append(_r("unverified claims kept out", f"{lid} v{v}", "pass",
                      [f"{len(unv)} unverified claim(s) recorded and kept out of teaching text"] if unv else []))
        for store, chk in ((assess.STORE, assess.check), (storyboard.STORE, storyboard.check)):
            av = store.approved_version(m, lid)
            if av is None:
                continue
            a, _ = store.load(ws, lid, av)
            a = {k: x for k, x in a.items() if k not in ("version", "status")}
            if store is storyboard.STORE:
                a.setdefault("presenter", storyboard.presenter(a))   # an older one does not say, and was approved so
            e, w = chk(ws, a, cfg)
            out.append(_r(f"{store.noun} checks and alignment", f"{lid} {store.noun} v{av}",
                          "fail" if e else ("warn" if w else "pass"), e + w))
            st = store.staleness(ws, lid, av)
            out.append(_r(f"{store.noun} current", f"{lid} {store.noun} v{av}", "fail" if st else "pass", st))
        for row in tr.rows(ws, cfg, lid):
            status = "fail" if row["outdated"] else ("warn" if not row["approved"] else "pass")
            detail = row["outdated"] or ([f"{row['status']}"] if not row["approved"] else [])
            out.append(_r("translation current", f"{lid} {row['kind']} {row['language']}", status, detail))
        for k, rec in sorted((m.get("videos", {}).get(lid) or {}).items()):
            if not rec.get("run") or not ws.layout.abs(rec["run"]).exists():
                continue
            from ..video import LEDGER

            p = subprocess.run([__import__("sys").executable, str(LEDGER), "verify", str(ws.layout.abs(rec["run"]))],
                               capture_output=True, text=True)
            msg = (p.stdout + p.stderr).strip().splitlines()
            out.append(_r("render ledger", f"{lid} video {k} ({rec.get('key')})", "pass" if p.returncode == 0 else
                          "fail", [] if p.returncode == 0 else msg[-5:]))
    for did, rec in sorted(m["deliverables"].items()):
        if not _in_scope(rec, lids):
            continue
        st, reasons = dl.state(ws, rec, m, cfg)
        out.append(_r("file current", did, "pass" if st == "current" else "fail", reasons))
        if st in ("missing", "modified"):
            continue
        qa = rec.get("qa") or {}
        probs = qa.get("problems") or []
        out.append(_r("checks when built", did, "fail" if qa.get("automated") == "fail" else
                      ("warn" if qa.get("warnings") else "pass"), probs + (qa.get("warnings") or [])))
        again = reopen(ws.layout.abs(rec["path"]), rec)
        fails = [x for x in again if not x.startswith("warn: ")]
        out.append(_r("opens and matches its record", did, "fail" if fails else ("warn" if again else "pass"),
                      [x[6:] if x.startswith("warn: ") else x for x in again]))
    return out + (_visibility(ws, cfg, m, lids) if cfg["visibility"]["automatic"] else [])


def _visibility(ws: Workspace, cfg: Dict[str, Any], m: Dict[str, Any], lids: List[str]) -> List[Dict[str, Any]]:
    """Has everything finished its title, picture and posts, and are they
    still right? What belongs to no lesson is looked at with all lessons."""
    from .. import visibility as vis
    from .. import visibility_rules as rules

    try:
        found = vis.items(ws, cfg)
    except Exception as e:  # noqa: BLE001  the results of all other checks must not be lost with it
        return [_r("visibility pack", "everything finished", "fail", [f"the list of finished items could not be read ({type(e).__name__}: {e})"])]
    out = []
    for it in found:
        mine = (it.lesson and it.lesson[0] in lids) or any(_in_scope(m["deliverables"][d], lids) for d in it.records)
        if not mine and (it.lesson or it.records or set(lids) != set(m["lessons"])):
            continue
        if it.state in ("due", "outdated"):
            out.append(_r("visibility pack", it.name, "warn", [it.why or f"no {vis.missing([it.kind])} yet", f"next: {vis.step(ws, it)}"]))
        elif it.state == "ready":
            errors, _ = rules.check(jsonio.read_json(vis.pack_path(ws, it), {}), cfg, vis.facts(ws, cfg, it))
            out.append(_r("visibility pack", it.name, "fail" if errors else "pass", errors))
    return out


def _in_scope(rec: Dict[str, Any], lids: List[str]) -> bool:
    ids = {rec.get("lesson_id")} | {l["id"] for l in rec.get("lessons", [])}
    return bool(ids & set(lids))


# ---------------------------------------------------------------- human

WHAT = {
    "documents": "layout, readability, brand feel and accuracy of every page (preview sheet)",
    "slides": "readable slides, nothing cut off, brand feel, speaker notes (preview sheet)",
    "assessments": "questions fair and clear, distractors plausible, difficulty right, answers correct",
    "video": "pronunciation, delivery, lip-sync, captions, slide timing and brand feel (frames sheet, then the "
             "whole video)",
    "captions": "translated captions read naturally and match what is said",
}


def human(ws: Workspace, cfg: Dict[str, Any], lids: List[str]) -> List[Dict[str, Any]]:
    from .. import assess, storyboard
    from .. import translation as tr

    m = ws.load()
    rec_qa = (m.get("qa") or {}).get("human") or {}
    out: List[Dict[str, Any]] = []

    def item(cid, area, subject, question, state, how, record=None, decided=None):
        out.append({"id": cid, "area": area, "subject": subject, "question": question, "state": state,
                    "how": how, "record": record, "decided": decided})

    for lid in lids:
        v = _approved(m, lid)
        cur_v = (m["lessons"].get(lid) or {}).get("current_version")
        if v is None:
            item(f"accuracy:{lid}:v{cur_v}", "accuracy", f"{lid} v{cur_v}",
                 "Is the lesson accurate, sourced and in your stance and voice?", "pending",
                 f"gv.py lesson show {lid} (review view); reviewer sub-agents check claims first",
                 f"gv.py lesson approve {lid} --version {cur_v} --note \"<your words>\"")
            continue
        vrec = m["lessons"][lid]["versions"][str(v)]
        ap = vrec.get("approval") or {}
        item(f"accuracy:{lid}:v{v}", "accuracy", f"{lid} v{v}",
             "Is the lesson accurate, sourced and in your stance and voice?", "done",
             "recorded by your lesson approval", decided={"note": ap.get("note"), "at": ap.get("at")})
        data, _ = ls.load_version(ws, lid, v)
        _, warns, _ = ls.check(ws, {k: x for k, x in data.items() if k not in ls.SET_BY_TOOL})
        timely = [w for w in warns if "confirm it is still current" in w]
        if timely:
            cid = f"time-sensitive:{lid}:v{v}"
            state, decided = _recorded(rec_qa, cid, vrec["sha256"])
            item(cid, "time-sensitive facts", f"{lid} v{v}",
                 "Are the dated or time-sensitive facts this lesson cites still true (deadlines, fees, rules)?",
                 state, "; ".join(timely[:4]),
                 None if state == "done" else f"gv.py qa record {cid} --decision pass|fail --note \"<your words>\"",
                 decided)
        issues = [i for i in m["issues"].values() if i["status"] == "open" and
                  (lid in i.get("lessons", []) or set(r.split(":")[0] for r in i.get("refs", [])) &
                   set(vrec.get("source_versions", {})))]
        for i in issues:
            item(f"issue:{i['id']}", "contradictions and questions", f"{lid}: {i['id']}",
                 f"{i['kind']}: {i['summary']}", "pending", "decide which source is right, or ask",
                 f"gv.py issues resolve {i['id']} --note \"<your decision>\"")
        for store, area in ((assess.STORE, "assessment quality"), (storyboard.STORE, "storyboard")):
            r = store.record(m, lid)
            if not r:
                continue
            av = store.approved_version(m, lid)
            latest = max(int(k) for k in r["versions"])
            if av is not None:
                ap = r["versions"][str(av)].get("approval") or {}
                item(f"{store.key}:{lid}:v{av}", area, f"{lid} {store.noun} v{av}",
                     f"Is the {store.noun} right for students?", "done", f"recorded by your {store.noun} approval",
                     decided={"note": ap.get("note"), "at": ap.get("at")})
            if av is None or latest > av:
                cmd = {"assessments": "assess", "storyboards": "storyboard"}[store.key]
                item(f"{store.key}:{lid}:v{latest}", area, f"{lid} {store.noun} v{latest}",
                     f"Is the {store.noun} right for students?", "pending", f"gv.py {cmd} show {lid}",
                     f"gv.py {cmd} approve {lid} --version {latest} --note \"<your words>\"")
        for row in tr.rows(ws, cfg, lid):
            if row["kind"] == "labels":
                continue
            done = row["approved"] and not row["outdated"]
            ap = ((tr.approved_record(m, row["kind"], lid, row["language"]) or {}).get("approval") or {})
            item(f"translation:{lid}:{row['kind']}:{row['language']}", "translation fluency and cultural fit",
                 f"{lid} {row['kind']} {row['language']} ({row['current']})",
                 "Does a fluent reader find it accurate, natural and culturally right?",
                 "done" if done else ("outdated" if row["outdated"] else "pending"),
                 f"reviewer: {row['reviewer']}" if done else "the bilingual review sheet (rR.review.md)",
                 None if done else f"gv.py translate approve {row['kind']} {lid} --lang {row['language']} "
                                   "--reviewer \"<fluent person>\" --note \"<your words>\"",
                 {"note": ap.get("note"), "at": ap.get("at"), "reviewer": ap.get("reviewer")} if done else None)
    for did, rec in sorted(m["deliverables"].items()):
        if not _in_scope(rec, lids):
            continue
        hr = rec.get("human_review") or {}
        earlier = next((h["human_review"] for h in reversed(rec.get("history", [])) if h.get("human_review")), None)
        if not hr and earlier:
            state, hr = "outdated", {}       # signed off on an earlier build: look again
        elif not hr:
            state = "pending"
        elif hr.get("sha256") != rec["sha256"]:
            state = "outdated"
        else:
            state = "done" if hr["decision"] == "approved" else "failed"
        fam = rec["family"]
        what = WHAT.get(fam, "the file as a whole")
        if rec.get("language") and rec.get("language") != cfg["languages"]["default"]:
            what += f"; read by a fluent {rec['language']} reader"
        item(f"signoff:{did}", "visual quality and final sign-off", did,
             f"Before any use or posting: {what}.", state, _preview_hint(ws, rec),
             None if state == "done" else f"gv.py deliverables review {did} --decision approved|changes-requested "
                                         "--note \"<your words>\"",
             decided={"note": hr.get("note"), "at": hr.get("at"), "decision": hr.get("decision")} if hr else None)
    brand = "brand:workspace"
    seen = (rec_qa.get(brand) or {}).get("subject_sha256")
    state, decided = _recorded(rec_qa, brand, seen if dl.same_config(cfg, seen, "brand") else dl.config_sha(cfg, "brand"))
    item(brand, "brand feel", "brand settings in gradvault.toml",
         "Do colours, fonts, logo and tone feel like TheGradVault across the files?", state,
         "look across the preview sheets",
         None if state == "done" else f"gv.py qa record {brand} --decision pass|fail --note \"<your words>\"",
         decided)
    return out


def _recorded(rec_qa: Dict[str, Any], cid: str, sha: str):
    r = rec_qa.get(cid)
    if not r:
        return "pending", None
    if r.get("subject_sha256") != sha:
        return "outdated", None
    return ("done" if r["decision"] == "pass" else "failed"), {"note": r["note"], "at": r["at"],
                                                                "decision": r["decision"]}


def _preview_hint(ws: Workspace, rec: Dict[str, Any]) -> str:
    p = Path(rec["path"])
    if rec["format"] == "mp4":
        lid = rec.get("lesson_id")
        cand = ws.layout.reports / "video" / str(lid) / f"{p.stem}-{rec.get('language')}-frames" / "sheet.png"
        return f"{ws.layout.rel(cand)}, then watch {rec['path']}" if cand.exists() else f"watch {rec['path']}"
    if rec["format"] in ("docx", "pdf", "pptx"):
        lang = p.parent.name
        cand = ws.layout.reports / "previews" / f"{p.stem}-{lang}-{rec['format']}" / "sheet.png"
        return ws.layout.rel(cand) if cand.exists() else f"gv.py preview {rec['id']}"
    return f"open {rec['path']}"


def record(ws: Workspace, cfg: Dict[str, Any], cid: str, decision: str, note: str, session: Optional[str]
           ) -> Dict[str, Any]:
    """Record the user's decision on a human check that has no other
    command (time-sensitive facts, brand feel), tied to what was reviewed."""
    if decision not in ("pass", "fail"):
        raise ValueError("--decision must be pass or fail")
    if not note or not note.strip():
        raise ValueError("a human check needs --note with the user's own words")
    kind = cid.split(":")[0]
    if kind not in RECORDABLE:
        raise ValueError(f"{cid} is recorded with its own command (see `gv.py qa run`): "
                         "lesson, assessment and storyboard approvals, `translate approve`, `deliverables review`, "
                         "`issues resolve`")
    m = ws.load()
    if kind == "brand":
        sha = dl.config_sha(cfg, "brand")
    else:
        try:
            _, lid, v = cid.split(":")
            sha = m["lessons"][lid]["versions"][v.lstrip("v")]["sha256"]
        except (ValueError, KeyError):
            raise ValueError(f"unknown check {cid}; copy the id from `gv.py qa run`") from None
    rec = {"decision": decision, "note": note.strip(), "at": jsonio.now(), "session": session,
           "subject_sha256": sha}
    with ws.transaction() as mm:
        mm.setdefault("qa", {}).setdefault("human", {})[cid] = rec
    ws.event("qa-record", check=cid, decision=decision)
    return {"id": cid, **rec}


# ---------------------------------------------------------------- run and report

def run(ws: Workspace, cfg: Dict[str, Any], lessons: Optional[List[str]] = None, module: Optional[str] = None,
        write: bool = False) -> Dict[str, Any]:
    lids = scope_lessons(ws, lessons, module)
    auto = automated(ws, cfg, lids)
    hum = human(ws, cfg, lids)
    count = lambda xs, key, vals: {v: sum(1 for x in xs if x[key] == v) for v in vals}
    res = {"schema_version": 1, "scope": {"lessons": lids, "module": module}, "at": jsonio.now(),
           "automated": {"summary": count(auto, "status", ("pass", "warn", "fail")), "results": auto},
           "human": {"summary": count(hum, "state", ("done", "pending", "outdated", "failed")), "items": hum}}
    if write:
        from ..schemas import problems
        bad = problems("qa-report", res)
        if bad:   # a bug in this module, not in the workspace
            raise RuntimeError("the QA report does not match schemas/qa-report.schema.json: " + "; ".join(bad[:5]))
        name = module or (lids[0] if len(lids) == 1 else "all")
        stamp = res["at"].replace(":", "").replace("-", "")[:15]
        base = ws.layout.reports / "qa" / f"qa-{name}-{stamp}"
        jsonio.write_json(base.with_suffix(".json"), res)
        jsonio.write_text(base.with_suffix(".md"), markdown(res))
        res["report"] = ws.layout.rel(base.with_suffix(".md"))
        with ws.transaction() as mm:
            mm.setdefault("qa", {}).setdefault("runs", []).append(
                {"at": res["at"], "scope": name, "automated": res["automated"]["summary"],
                 "human": res["human"]["summary"], "report": res["report"]})
            mm["qa"]["runs"] = mm["qa"]["runs"][-50:]
    ws.event("qa-run", lessons=len(lids), **{f"auto_{k}": v for k, v in res["automated"]["summary"].items()})
    return res


def _cell(s: Any) -> str:
    return str(s if s is not None else "").replace("|", "\\|").replace("\n", " ")


def markdown(res: Dict[str, Any]) -> str:
    a, h = res["automated"], res["human"]
    sa = ", ".join(f"{v} {k}" for k, v in a["summary"].items())
    sh = ", ".join(f"{v} {k}" for k, v in h["summary"].items())
    out = [f"# QA report ({res['at']})", "",
           f"Scope: {', '.join(res['scope']['lessons']) or 'none'}"
           + (f" (module {res['scope']['module']})" if res["scope"]["module"] else ""), "",
           f"- **Automated checks**: {sa}. Decided by scripts.",
           f"- **Human review**: {sh}. Only a person can decide these; scripts never mark them done.", "",
           "## Automated checks", "", "| Result | Check | Subject | Detail |", "|---|---|---|---|"]
    order = {"fail": 0, "warn": 1, "pass": 2}
    for r in sorted(a["results"], key=lambda r: order[r["status"]]):
        out.append(f"| {r['status'].upper()} | {_cell(r['check'])} | {_cell(r['subject'])} | "
                   f"{_cell('; '.join(r['detail'][:4]))} |")
    out += ["", "## Human review checklist", "",
            "| State | Area | Subject | Question | How to review | Record with |", "|---|---|---|---|---|---|"]
    order = {"failed": 0, "outdated": 1, "pending": 2, "done": 3}
    for i in sorted(h["items"], key=lambda i: order[i["state"]]):
        rec = i["record"] or (f"done: \"{(i['decided'] or {}).get('note')}\"" if i["decided"] else "")
        out.append(f"| {i['state']} | {_cell(i['area'])} | {_cell(i['subject'])} | {_cell(i['question'])} | "
                   f"{_cell(i['how'])} | {_cell(rec)} |")
    return "\n".join(out) + "\n"
