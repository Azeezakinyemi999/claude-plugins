"""Master lessons: versioned, source-checked, approved by the user.

A master lesson is the one place teaching content is written. Every
document, deck, quiz, storyboard and translation is built from an approved
version of it, so a fact is checked once and reused everywhere.

Rules the checker enforces:
- every claim carries at least one reference S-id:Lx-Ly with a verbatim
  quote of at least 4 words or 20 characters, found inside those lines (not
  next to them) of the source's current text, whose stored hash still
  matches;
- every content item (concept, section, example, mistake, recommendation,
  diagram, FAQ answer) cites at least one claim; unverified statements live
  in `unverified_claims` and never appear in content, limitations, diagram
  text or video lines;
- a comparison table has as many cells in each row as it has columns;
- every objective is taught by a section;
- a saved version is immutable; a change is a new version, and only the
  user's words approve one. Version numbers are chosen under the workspace
  lock; a version file left by a save that stopped before it was recorded
  is adopted when it holds the same content and skipped otherwise.
"""
from __future__ import annotations

import copy
import datetime as _dt
import difflib
import re
from typing import Any, Dict, List, Optional, Tuple

from . import jsonio, schemas, textscan
from .curriculum import index as cur_index, load_current
from .manifest import StateError, Workspace
from .policy import require_content_phase
from .registry import text_of, text_problem, usable

CONTENT_LISTS = ("key_concepts", "sections", "examples", "common_mistakes", "recommendations", "diagrams")
SET_BY_TOOL = ("version", "status")
PLACEHOLDER = re.compile(r"(\bTODO\b|\bTBD\b|lorem ipsum|\{\{|\}\}|\[citation needed\]|XXX)", re.I)
# In other languages "todo" and "tbd" can be ordinary words (Spanish "todo" is "all"),
# so only the marked forms count there.
PLACEHOLDER_MARKED = re.compile(r"(\[(?:TODO|TBD|FIXME)\]|\b(?:TODO|TBD|FIXME)\s*:|XXX|\{\{|\}\}|(?i:lorem ipsum)"
                                r"|(?i:\[citation needed\]))")


def placeholder(text: str, lang: Optional[str] = None):
    """The first placeholder in `text` (a match), judged for its language."""
    english = not lang or lang.split("-")[0].lower() == "en"
    return (PLACEHOLDER if english else PLACEHOLDER_MARKED).search(text)
BLOCKING = {"contradiction", "outdated", "rights"}


class LessonError(ValueError):
    pass


def _phase(ws: Workspace, what: str, synthetic) -> None:
    try:
        require_content_phase(ws, what, synthetic)
    except StateError as e:
        raise LessonError(str(e)) from None


def lesson_dir(ws: Workspace, lid: str):
    return ws.layout.lessons / lid


def version_path(ws: Workspace, lid: str, version: int, language: Optional[str] = None):
    name = "lesson.json" if not language else f"lesson.{language}.json"
    return lesson_dir(ws, lid) / f"v{version}" / name


def content_sha(lesson: Dict[str, Any]) -> str:
    return jsonio.sha256_json({k: v for k, v in lesson.items() if k not in SET_BY_TOOL})


# ---------------------------------------------------------------- skeleton

def skeleton(ws: Workspace, lid: str, cfg: Dict[str, Any]) -> Dict[str, Any]:
    cur = load_current(ws)
    if not cur:
        raise LessonError("no curriculum: onboard one first")
    _phase(ws, "drafting a master lesson", cur.get("synthetic"))
    ix = cur_index(cur)
    if lid not in ix["lessons"]:
        raise LessonError(f"{lid} is not a lesson in the curriculum")
    l = ix["lessons"][lid]
    meta = ws.load()["curriculum"]
    return {
        "schema_version": 1, "id": lid, "title": l["title"], "language": cfg["languages"]["default"],
        **({"synthetic": True} if cur.get("synthetic") else {}),
        "curriculum": {"version": meta["version"], "module": l["module"],
                       "category": ix["topics"][l["topics"][0]]["category"] if l["topics"][0] in ix["topics"] else "",
                       "topics": l["topics"]},
        "audience": l.get("audience") or cur.get("audience") or cfg["audience"]["default"],
        "summary": "", "objectives": [{"id": o["id"], "text": o["text"], **({"bloom": o["bloom"]} if o.get("bloom") else {})}
                                      for o in l["objectives"]],
        "prerequisites": l.get("prerequisites", []), "key_concepts": [], "sections": [], "examples": [],
        "common_mistakes": [], "recommendations": [], "claims": [], "unverified_claims": [], "limitations": [],
        "glossary_terms": [], "diagrams": [], "faq": [],
    }


# ---------------------------------------------------------------- checking

def _claim_uses(lesson: Dict[str, Any]) -> List[Tuple[str, str]]:
    uses = []
    for key in CONTENT_LISTS:
        for item in lesson.get(key, []):
            for c in item.get("claims", []):
                uses.append((f"{key}/{item.get('id', '?')}", c))
    for i, f in enumerate(lesson.get("faq", [])):
        for c in f.get("claims", []):
            uses.append((f"faq/{i + 1}", c))
    return uses


def _content_text(lesson: Dict[str, Any]) -> str:
    parts = [lesson["title"], lesson.get("summary", ""), *(c["text"] for c in lesson["claims"])]
    for k in lesson.get("key_concepts", []):
        parts += [k["term"], k["definition"]]
    for s in lesson.get("sections", []):
        parts += [s["heading"], *s["body"], *s.get("slide_points", [])]
    for e in lesson.get("examples", []):
        parts += [e["title"], *e["body"]]
    for x in lesson.get("common_mistakes", []):
        parts += [x["mistake"], x["fix"]]
    for r in lesson.get("recommendations", []):
        parts.append(r["text"])
    for f in lesson.get("faq", []):
        parts += [f["q"], f["a"]]
    for d in lesson.get("diagrams", []):
        parts.append(d["title"])
        for n in d["nodes"]:
            parts += [n["label"], n.get("detail", "")]
        parts += list(d.get("columns") or []) + [c for r in d.get("rows") or [] for c in r]
    parts += list(lesson.get("limitations", []))
    parts += [v for v in (lesson.get("video") or {}).values() if isinstance(v, str)]
    return "\n".join(p for p in parts if p)


def _uncited(lesson: Dict[str, Any]) -> List[str]:
    """Content items that cite no claim: each states something a learner will
    read or hear, so each needs a source."""
    out = []
    for key in CONTENT_LISTS:
        for item in lesson.get(key, []):
            if not item.get("claims"):
                out.append(f"{key}/{item.get('id', '?')}")
    out += [f"faq/{i}" for i, f in enumerate(lesson.get("faq", []), 1) if not f.get("claims")]
    return out


def _span(a: int, b: int) -> str:
    return f"L{a}" if a == b else f"L{a}-L{b}"


def check(ws: Workspace, lesson: Dict[str, Any], localized: bool = False
          ) -> Tuple[List[str], List[str], Dict[str, str]]:
    """(errors, warnings, source_versions). Errors block saving."""
    errors = schemas.problems("lesson", lesson)
    if errors:
        return errors, [], {}
    warnings: List[str] = []
    m = ws.load()
    cur = load_current(ws)
    if cur is None:
        errors.append("no curriculum imported")
        return errors, warnings, {}
    ix = cur_index(cur)
    lid = lesson["id"]
    entry = ix["lessons"].get(lid)
    if entry is None:
        errors.append(f"{lid} is not a lesson in curriculum v{m['curriculum']['version']}")
        return errors, warnings, {}
    want = {o["id"]: o["text"] for o in entry["objectives"]}
    have = {o["id"]: o["text"] for o in lesson["objectives"]}
    for oid in want:
        if oid not in have:
            errors.append(f"objective {oid} from the curriculum is missing")
    for oid in have:
        if oid not in want:
            errors.append(f"objective {oid} is not in the curriculum for {lid}")
        elif not localized and textscan.norm(have[oid]) != textscan.norm(want[oid]):
            warnings.append(f"objective {oid} is worded differently from the curriculum")
    if sorted(lesson["prerequisites"]) != sorted(entry.get("prerequisites", [])):
        warnings.append("prerequisites differ from the curriculum")

    for key in (*CONTENT_LISTS, "claims"):
        ids = [x["id"] for x in lesson.get(key, [])]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup:
            errors.append(f"{key}: duplicate id(s) {', '.join(sorted(dup))}")
    claims = {c["id"]: c for c in lesson["claims"]}
    used = set()
    for where, cid in _claim_uses(lesson):
        if cid not in claims:
            errors.append(f"{where} cites claim {cid}, which does not exist")
        used.add(cid)
    for cid in claims:
        if cid not in used:
            warnings.append(f"claim {cid} is not used by any content")
    for where in _uncited(lesson):
        errors.append(f"{where} cites no claim: everything a learner reads needs a source "
                      "(an unsourced statement belongs in unverified_claims)")
    for d in lesson.get("diagrams", []):
        cols, rows = d.get("columns") or [], d.get("rows") or []
        if rows and not cols:
            errors.append(f"diagram {d['id']} has rows but no columns")
        for i, row in enumerate(rows if cols else [], 1):
            if len(row) != len(cols):
                errors.append(f"diagram {d['id']} row {i} has {len(row)} cell(s) for {len(cols)} column(s)")

    # every reference must resolve and its quote must be in the cited lines
    source_versions: Dict[str, str] = {}
    texts: Dict[str, str] = {}
    unreadable: Dict[str, str] = {}
    year = _dt.date.today().year
    for c in lesson["claims"]:
        for r in c["refs"]:
            try:
                sid, a, b = textscan.parse_ref(r["ref"])
            except ValueError as e:
                errors.append(f"claim {c['id']}: {e}")
                continue
            short = textscan.quote_problem(r["quote"])
            if short:
                errors.append(f"claim {c['id']} ({r['ref']}): {short}")
                continue
            rec = m["sources"].get(sid)
            if rec is None:
                errors.append(f"claim {c['id']}: unknown source {sid}")
                continue
            if rec["status"] == "superseded":
                errors.append(f"claim {c['id']}: {sid} is superseded by {rec.get('superseded_by')}; cite the newer source")
                continue
            if not usable(rec):
                errors.append(f"claim {c['id']}: {sid} is {rec['status']}/{rec.get('extraction')} and cannot be cited")
                continue
            if sid not in texts and sid not in unreadable:
                try:
                    texts[sid] = text_of(ws, rec)
                except ValueError as e:     # no text, or the stored text was changed by hand
                    unreadable[sid] = str(e)
            if sid in unreadable:
                errors.append(f"claim {c['id']}: {unreadable[sid]}")
                continue
            lines = texts[sid].splitlines()
            if b > len(lines):
                errors.append(f"claim {c['id']}: {r['ref']} is past the end of {sid} ({len(lines)} lines)")
                continue
            at = textscan.quote_at(texts[sid], a, b, r["quote"])
            if at is None:
                where = textscan.find_quote(texts[sid], r["quote"])
                hint = (f"; it is at {sid}:{_span(*where)}, so cite those lines" if where else
                        "; it is nowhere in the source (quote it exactly, as `gv.py sources text` shows it)")
                errors.append(f"claim {c['id']}: the quote is not in {r['ref']}: \"{r['quote'][:60]}\"{hint}")
                continue
            source_versions[sid] = rec["sha256"]
            # dated or time-sensitive wording on the lines the quote is on, judged today
            flags = textscan.scan_flags("\n".join(lines[at[0] - 1:at[1]]), year)
            hits = [("dated", f) for f in flags["dated"]] + [("time-sensitive", f) for f in flags["time_sensitive"]]
            if hits:
                kind, f = hits[0]
                warnings.append(f"claim {c['id']} cites a {kind} line ({sid}:L{at[0] + f['line'] - 1}); "
                                "confirm it is still current")

    taught = {o for s in lesson["sections"] for o in s.get("objectives", [])}
    for oid in have:
        if oid not in taught:
            errors.append(f"objective {oid} is not taught by any section (sections[].objectives)")
    for s in lesson["sections"]:
        for oid in s.get("objectives", []):
            if oid not in have:
                errors.append(f"section {s['id']} names unknown objective {oid}")
        if s.get("diagram") and s["diagram"] not in {d["id"] for d in lesson.get("diagrams", [])}:
            errors.append(f"section {s['id']} names unknown diagram {s['diagram']}")

    body = _content_text(lesson)
    hit = placeholder(body, lesson.get("language"))
    if hit:
        errors.append(f"placeholder text in the content: {hit.group(0)!r}")
    for u in lesson["unverified_claims"]:
        if textscan.contains_claim(body, u["text"]):
            errors.append(f"an unverified claim appears in the content: \"{u['text'][:60]}\"")
    for issue in m.get("issues", {}).values():
        if issue["status"] == "open" and issue["kind"] in BLOCKING:
            hit = lid in issue.get("lessons", []) or set(issue.get("topics", [])) & set(entry["topics"]) or \
                {r.split(":")[0] for r in issue.get("refs", [])} & set(source_versions)
            if hit:
                warnings.append(f"open {issue['kind']} {issue['id']} touches this lesson: {issue['summary'][:70]} "
                                "(it must be resolved before approval)")
    if not lesson["limitations"]:
        warnings.append("no limitations listed (what this lesson does not cover or cannot promise)")
    return errors, warnings, source_versions


# ---------------------------------------------------------------- versions

def free_version(versions: Dict[str, Any], path_for, sha: str, sha_of) -> Tuple[int, bool]:
    """(version number, adopted) for a new version; call it under the
    workspace lock. A version file with no record is what a save that
    stopped before recording leaves behind: it is adopted when it holds the
    same content and skipped (left on disk for `gv.py recover`) otherwise,
    so a crash never blocks the next save."""
    version = max([int(v) for v in versions] or [0]) + 1
    while True:
        path = path_for(version)
        if not path.exists():
            return version, False
        try:
            data = jsonio.read_json(path)
        except ValueError:
            data = None
        if isinstance(data, dict) and sha_of(data) == sha:
            return version, True
        version += 1


def save(ws: Workspace, lesson: Dict[str, Any], note: str = "") -> Dict[str, Any]:
    lesson = copy.deepcopy(lesson)
    for k in SET_BY_TOOL:
        lesson.pop(k, None)
    _phase(ws, "saving a master lesson", lesson.get("synthetic"))
    errors, warnings, src = check(ws, lesson)
    if errors:
        raise LessonError("the lesson has errors:\n  - " + "\n  - ".join(errors))
    lid = lesson["id"]
    sha = content_sha(lesson)
    rec = ws.load()["lessons"].get(lid) or {"versions": {}}
    if rec.get("current_version") and rec["versions"][str(rec["current_version"])]["sha256"] == sha:
        return {"changed": False, "version": rec["current_version"], "warnings": warnings}
    with ws.transaction() as mm:
        r = mm["lessons"].setdefault(lid, {"id": lid, "current_version": None, "versions": {}, "localized": {}})
        cur_v = r.get("current_version")
        if cur_v and r["versions"][str(cur_v)]["sha256"] == sha:
            return {"changed": False, "version": cur_v, "warnings": warnings}
        version, adopted = free_version(r["versions"], lambda v: version_path(ws, lid, v), sha, content_sha)
        lesson["version"] = version
        lesson["status"] = "draft"
        path = version_path(ws, lid, version)
        if not adopted:
            jsonio.write_json(path, lesson)
        jsonio.write_text(path.with_name("lesson.md"), render_md(lesson))
        cur_meta = mm["curriculum"]
        r["versions"][str(version)] = {
            "version": version, "sha256": sha, "status": "draft", "path": ws.layout.rel(path),
            "created": jsonio.now(), "note": note, "source_versions": src,
            "source_texts": {sid: mm["sources"][sid]["text_sha256"] for sid in src
                             if mm["sources"].get(sid, {}).get("text_sha256")},
            "curriculum_version": cur_meta["version"],
            "curriculum_entry_sha256": cur_meta.get("lesson_sha256", {}).get(lid),
            "warnings": warnings, "approval": None,
            **({"adopted": "found on disk from a save that was not recorded"} if adopted else {}),
        }
        r["current_version"] = version
        r["title"] = lesson["title"]
        r["language"] = lesson["language"]
    ws.event("lesson-save", lesson=lid, version=version, **({"adopted": True} if adopted else {}))
    return {"changed": True, "version": version, "warnings": warnings, "path": ws.layout.rel(path),
            **({"adopted": True} if adopted else {})}


def load_version(ws: Workspace, lid: str, version: Optional[int] = None, approved_only: bool = False
                 ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    m = ws.load()
    rec = m["lessons"].get(lid)
    if not rec:
        raise LessonError(f"no master lesson {lid} yet")
    if version is None:
        if approved_only:
            approved = [int(v) for v, r in rec["versions"].items() if r["status"] == "approved"]
            if not approved:
                raise LessonError(f"{lid} has no approved version; deliverables are built only from approved lessons")
            version = max(approved)
        else:
            version = rec["current_version"]
    vrec = rec["versions"].get(str(version))
    if vrec is None:
        raise LessonError(f"{lid} has no version {version}")
    if approved_only and vrec["status"] != "approved":
        raise LessonError(f"{lid} v{version} is {vrec['status']}, not approved")
    data = jsonio.read_json(ws.layout.abs(vrec["path"]))
    if content_sha(data) != vrec["sha256"]:
        raise LessonError(f"{vrec['path']} was edited after it was saved (hash mismatch); save a new version instead")
    return data, vrec


def decide(ws: Workspace, lid: str, version: int, decision: str, note: str, session: Optional[str]) -> Dict[str, Any]:
    """approve or request changes. Approval re-checks the lesson first."""
    if not note or not note.strip():
        raise LessonError("a decision needs --note with the user's own words")
    data, vrec = load_version(ws, lid, version)
    _phase(ws, "deciding on a master lesson", data.get("synthetic"))
    if vrec["status"] != "draft":
        raise LessonError(f"{lid} v{version} is {vrec['status']}; only drafts can be decided")
    if decision == "approve":
        errors, warnings, _ = check(ws, data)
        if errors:
            raise LessonError("cannot approve, the lesson no longer checks out:\n  - " + "\n  - ".join(errors))
        blocking = [w for w in warnings if w.startswith("open ")]
        if blocking:
            raise LessonError("cannot approve while issues are open:\n  - " + "\n  - ".join(blocking))
        reasons = staleness(ws, lid, version)
        if reasons:
            raise LessonError("cannot approve an outdated version:\n  - " + "\n  - ".join(reasons))
    with ws.transaction() as m:
        r = m["lessons"][lid]
        v = r["versions"][str(version)]
        if decision == "approve":
            for other in r["versions"].values():
                if other["status"] == "approved":
                    other["status"] = "superseded"
            v["status"] = "approved"
        else:
            v["status"] = "changes-requested"
        v["approval" if decision == "approve" else "decision"] = {"note": note.strip(), "at": jsonio.now(),
                                                                   "session": session}
    ws.event("lesson-" + decision, lesson=lid, version=version)
    # lesson.json is immutable; the derived lesson.md shows the decision
    jsonio.write_text(ws.layout.abs(vrec["path"]).with_name("lesson.md"), render_md({**data, "status": v["status"]}))
    return v


def staleness(ws: Workspace, lid: str, version: Optional[int] = None) -> List[str]:
    """Why a lesson version no longer matches its sources or curriculum."""
    m = ws.load()
    rec = m["lessons"].get(lid)
    if not rec:
        return []
    vrec = rec["versions"][str(version or rec["current_version"])]
    out = []
    texts = vrec.get("source_texts", {})
    for sid, sha in vrec.get("source_versions", {}).items():
        s = m["sources"].get(sid)
        if s is None:
            out.append(f"source {sid} is no longer registered")
        elif s["status"] in ("missing", "superseded"):
            out.append(f"source {sid} is {s['status']}")
        elif s["sha256"] != sha:
            out.append(f"source {sid} changed since v{vrec['version']} was written")
        elif texts.get(sid) and s.get("text_sha256") != texts[sid]:
            out.append(f"the text of source {sid} changed since v{vrec['version']} was written "
                       "(attached or extracted again)")
        else:
            why = text_problem(ws, s)
            if why:
                out.append(why)
    cur = m.get("curriculum") or {}
    now_sha = cur.get("lesson_sha256", {}).get(lid)
    if now_sha is None:
        out.append(f"{lid} is no longer in the curriculum")
    elif vrec.get("curriculum_entry_sha256") and now_sha != vrec["curriculum_entry_sha256"]:
        out.append(f"the curriculum entry for {lid} changed (curriculum v{cur.get('version')})")
    return out


def diff(ws: Workspace, lid: str, a: int, b: int) -> str:
    da, _ = load_version(ws, lid, a)
    db, _ = load_version(ws, lid, b)
    return "".join(difflib.unified_diff(render_md(da).splitlines(True), render_md(db).splitlines(True),
                                        fromfile=f"{lid} v{a}", tofile=f"{lid} v{b}"))


# ---------------------------------------------------------------- rendering

def paragraphs(body: List[str]) -> List[str]:
    """Body items as Markdown: blank lines between paragraphs, bullets kept together."""
    out: List[str] = []
    for i, p in enumerate(body):
        if i and not (p.startswith("- ") and body[i - 1].startswith("- ")):
            out.append("")
        out.append(p)
    return out


def render_md(lesson: Dict[str, Any]) -> str:
    claims = {c["id"]: c for c in lesson["claims"]}
    order: List[str] = []

    def cite(ids: List[str]) -> str:
        for c in ids:
            if c not in order:
                order.append(c)
        return "".join(f"[^{order.index(c) + 1}]" for c in ids if c in claims)

    head = f"# {lesson['id']} {lesson['title']}"
    status = f"v{lesson.get('version', '?')} · {lesson.get('status', 'unsaved')} · {lesson['language']}"
    out = [head, "", f"*{status}*" + (" · **SYNTHETIC test material**" if lesson.get("synthetic") else ""), "",
           f"**Audience:** {lesson['audience']}", "", lesson["summary"], "", "## Objectives", ""]
    out += [f"- **{o['id']}** {o['text']}" for o in lesson["objectives"]]
    if lesson["prerequisites"]:
        out += ["", "**Before this lesson:** " + ", ".join(lesson["prerequisites"])]
    if lesson["key_concepts"]:
        out += ["", "## Key concepts", ""]
        out += [f"- **{k['term']}**: {k['definition']}{cite(k['claims'])}" for k in lesson["key_concepts"]]
    for s in lesson["sections"]:
        out += ["", f"## {s['heading']}", ""]
        out += paragraphs(s["body"])
        if s.get("slide_points"):
            out += ["", "*Slide points:* " + " · ".join(s["slide_points"])]
        if s["claims"]:
            out += ["", f"Sources: {cite(s['claims'])}"]
        if s.get("diagram"):
            d = next((d for d in lesson.get("diagrams", []) if d["id"] == s["diagram"]), None)
            if d:
                out += ["", f"*Diagram {d['id']} ({d['type']}): {d['title']}: " +
                        " → ".join(n["label"] for n in d["nodes"]) + "*"]
        out.append("")
    if lesson["examples"]:
        out += ["## Examples", ""]
        for e in lesson["examples"]:
            out += [f"**{e['title']}**{cite(e['claims'])}", ""] + paragraphs(e["body"]) + [""]
    if lesson["common_mistakes"]:
        out += ["## Common mistakes", ""]
        out += [f"- **{x['mistake']}** {x['fix']}{cite(x['claims'])}" for x in lesson["common_mistakes"]]
        out.append("")
    if lesson["recommendations"]:
        out += ["## Recommendations", ""] + [f"- {r['text']}{cite(r['claims'])}" for r in lesson["recommendations"]] + [""]
    if lesson.get("faq"):
        out += ["## FAQ", ""]
        for f in lesson["faq"]:
            out += [f"**{f['q']}**", "", f"{f['a']}{cite(f['claims'])}", ""]
    if lesson["limitations"]:
        out += ["## Limitations", ""] + [f"- {x}" for x in lesson["limitations"]] + [""]
    if lesson["unverified_claims"]:
        out += ["## Unverified (not used in any deliverable)", ""]
        out += [f"- {u['text']} -- *{u['why']}*" + (f" Needed: {u['needed']}" if u.get("needed") else "")
                for u in lesson["unverified_claims"]] + [""]
    out += ["## Sources", ""]
    for i, cid in enumerate(order, 1):
        c = claims[cid]
        refs = "; ".join(f"{r['ref']} \"{r['quote']}\"" for r in c["refs"])
        out.append(f"[^{i}]: {c['text']} -- {refs}")
    unused = [c for c in lesson["claims"] if c["id"] not in order]
    for c in unused:
        out.append(f"- (unused) {c['id']}: {c['text']}")
    return "\n".join(out) + "\n"
